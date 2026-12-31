"""Django views for user consent, client credentials and connection management."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.csrf import csrf_protect
from django.views.generic import TemplateView
from oauth2_provider.models import (
    get_access_token_model,
    get_application_model,
    get_grant_model,
    get_refresh_token_model,
)
from oauth2_provider.views import AuthorizationView, TokenView

from . import public_url, safe_web_url


def client_origin(client_id, redirect_uri):
    """Display a verified document host or a registered callback origin, never its query."""
    parsed = urlsplit(client_id if client_id.startswith("https://") else redirect_uri)
    return f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else ""


@method_decorator(
    [login_not_required, never_cache, xframe_options_deny, csrf_protect], name="dispatch"
)
class BrandedPage:
    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        response["Referrer-Policy"] = "same-origin"
        return response

    def get_login_url(self):
        if settings.EASYMCP.get("LOGIN") == "builtin":
            return reverse("oauth2_provider:login")
        return settings.LOGIN_URL

    def get_context_data(self, **kwargs):
        config = settings.EASYMCP
        color = config.get("PRIMARY_COLOR", "")
        return super().get_context_data(
            **kwargs,
            account=self.request.user,
            tenant=getattr(self.request, "tenant", None),
            brand_name=config.get("NAME", "MCP"),
            brand_logo=config.get("LOGO"),
            brand_color=color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "",
        )


class Login(BrandedPage, LoginView):
    template_name = "django_easymcp/oauth/login.html"

    def get_default_redirect_url(self):
        return reverse("oauth2_provider:connections")


class Consent(BrandedPage, AuthorizationView):
    template_name = "django_easymcp/oauth/authorize.html"
    signature_salt = "django_easymcp.oauth.consent"

    def get(self, request, *args, **kwargs):
        query = request.GET
        if (
            query.getlist("resource") != [public_url()]
            or query.getlist("response_type") != ["code"]
            or query.getlist("code_challenge_method") != ["S256"]
            or not query.get("code_challenge")
            or not safe_web_url(query.get("redirect_uri", ""))
            or any(len(values) != 1 for _, values in query.lists())
        ):
            return HttpResponseBadRequest("Invalid MCP authorization request.")
        # Only an explicit decision on our page can grant a connection.
        request.GET = query.copy()
        request.GET["approval_prompt"] = "force"
        return super().get(request, *args, **kwargs)

    def validate_authorization_request(self, request):
        scopes, credentials = super().validate_authorization_request(request)
        app = get_application_model().objects.get(client_id=credentials["client_id"])
        if app.skip_authorization or credentials["redirect_uri"] not in app.redirect_uris.split():
            raise PermissionDenied("This client cannot request MCP access.")
        return scopes, credentials

    def get_context_data(self, **kwargs):
        if "application" in kwargs:
            kwargs["client_origin"] = client_origin(kwargs["client_id"], kwargs["redirect_uri"])
            form = kwargs["form"]
            # Bind the actual scope, callback, requesting application and user to the
            # decision. CSRF protection alone does not bind these hidden form fields.
            fields = {field.name: str(field.value() or "") for field in form.hidden_fields()}
            kwargs["consent"] = signing.dumps(
                (str(self.request.user.pk), fields), salt=self.signature_salt, compress=True
            )
        return super().get_context_data(**kwargs)

    def form_valid(self, form):
        try:
            user_pk, fields = signing.loads(
                self.request.POST.get("consent", ""), salt=self.signature_salt, max_age=600
            )
        except signing.BadSignature:
            return HttpResponseBadRequest("Consent expired. Reconnect the app to continue.")
        if (
            user_pk != str(self.request.user.pk)
            or fields.get("resource") != public_url()
            or any(self.request.POST.getlist(key) != [value] for key, value in fields.items())
        ):
            return HttpResponseBadRequest("Authorization details changed. Reconnect the app.")
        return super().form_valid(form)

    def form_invalid(self, form):
        return HttpResponseBadRequest("Invalid consent request.")


class Token(TokenView):
    def post(self, request, *args, **kwargs):
        if request.POST.get("grant_type") not in {"authorization_code", "refresh_token"}:
            return JsonResponse({"error": "unsupported_grant_type"}, status=400)
        if request.POST.getlist("resource") != [public_url()]:
            return JsonResponse({"error": "invalid_target"}, status=400)
        return super().post(request, *args, **kwargs)


class ConnectedApps(BrandedPage, LoginRequiredMixin, TemplateView):
    """Manage all sessions for one user, application and MCP resource."""

    template_name = "django_easymcp/oauth/connected_apps.html"

    def connections(self, model):
        return model.objects.filter(user=self.request.user, resource=[public_url()])

    def get_context_data(self, **kwargs):
        # A live refresh token keeps a connection active beyond access token expiry.
        access = self.connections(get_access_token_model()).filter(expires__gt=timezone.now())
        refresh = self.connections(get_refresh_token_model()).filter(
            revoked__isnull=True, access_token__isnull=False
        )
        clients = (
            get_application_model()
            .objects.filter(
                pk__in=access.values("application_id").union(refresh.values("application_id"))
            )
            .order_by("name", "pk")
        )
        connections = [
            {
                "pk": app.pk,
                "name": app.name or app.client_id,
                "origin": client_origin(app.client_id, app.redirect_uris.partition(" ")[0]),
            }
            for app in clients
        ]
        return super().get_context_data(**kwargs, connections=connections)

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        application_id = request.POST.get("application_id", "")
        if not re.fullmatch(r"[0-9]{1,18}", application_id):
            return HttpResponseBadRequest("Invalid application.")
        # Invalidate outstanding codes too. Leave other users and resources intact.
        self.connections(get_grant_model()).filter(application_id=application_id).delete()
        self.connections(get_refresh_token_model()).filter(
            application_id=application_id, revoked__isnull=True
        ).update(revoked=timezone.now())
        self.connections(get_access_token_model()).filter(application_id=application_id).delete()
        return redirect("oauth2_provider:connections")
