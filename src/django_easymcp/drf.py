"""DRF gateway and in-process dispatch through the project's middleware stack."""

from __future__ import annotations

import io
import json
import re
from functools import lru_cache
from urllib.parse import unquote, urlencode

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.core.handlers.wsgi import WSGIHandler, WSGIRequest
from django.urls import NoReverseMatch, get_script_prefix, get_urlconf, reverse, set_urlconf
from django_mcpz.server import ToolError
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.views import APIView

from .authentication import DelegatedAuthentication


def gateway(mcp):
    if mcp.auth == "oauth":
        from .oauth import authentication_class

        authenticators = (authentication_class(),)
    else:
        authenticators = mcp.authentication_classes
        if authenticators is None:
            from rest_framework.settings import api_settings

            # Cookie authentication is opt-in. Prefer explicit client credentials.
            authenticators = tuple(
                backend
                for backend in api_settings.DEFAULT_AUTHENTICATION_CLASSES
                if not issubclass(backend, SessionAuthentication)
            )
    for key in mcp.forward_headers:
        if not re.fullmatch(r"X-[a-zA-Z0-9-]+", key) or key.lower().startswith(
            ("x-forwarded-", "x-original-", "x-rewrite-")
        ):
            raise ImproperlyConfigured(f"Unsafe forwarded header {key!r}.")
    if not authenticators:
        raise ImproperlyConfigured(
            "Configure an MCP authenticator. For sessions, pass authentication_classes=[SessionAuthentication] explicitly."
        )

    class Endpoint(APIView):
        authentication_classes = tuple(authenticators)
        permission_classes = (IsAuthenticated, *mcp.permission_classes)
        renderer_classes = (JSONRenderer,)
        http_method_names = ["post", "options"]

        def post(self, request):
            raw = request._request
            raw.easymcp_request = request
            return mcp._server(raw)

    endpoint = Endpoint.as_view()

    def view(request):
        # Cache the body before any DRF authentication backend accesses it.
        _ = request.body
        return endpoint(request)

    # DRF's SessionAuthentication checks CSRF on the outer POST, even for GET tools.
    view.authenticators = Endpoint.authentication_classes
    return view


class _InternalRequest(WSGIRequest):
    """Bind the authenticated actor before the target DRF handler may run."""

    confirmed = False

    @property
    def auth(self):
        return self._auth

    @auth.setter
    def auth(self, value):
        # DRF sets the underlying HttpRequest.user and then HttpRequest.auth in
        # Request._authenticate, before permissions, throttles or the action.
        if self.user != self.actor or not self.user.is_authenticated:
            raise PermissionDenied
        if self.delegated and value is not self.access:
            raise PermissionDenied
        self._auth = value
        self.confirmed = True


class _InternalHandler(WSGIHandler):
    def resolve_request(self, request):
        match = super().resolve_request(request)
        route = request.expected
        if (
            match.func is not route.callback
            or match.view_name != route.name
            or request.method != route.method
        ):
            raise PermissionDenied
        # Internal, authenticated GETs must not populate a shared Django page cache.
        request._cache_update_cache = False
        return match


@lru_cache(maxsize=4)
def _handler(middleware):
    return _InternalHandler()


def _environ(parent, route, path, query, body, mcp):
    payload = json.dumps(body, allow_nan=False).encode() if body else b""
    script = get_script_prefix().rstrip("/")
    env = {
        "REQUEST_METHOD": route.method,
        "SCRIPT_NAME": script.encode().decode("latin-1"),
        "PATH_INFO": unquote(path[len(script) :]).encode().decode("latin-1"),
        "QUERY_STRING": urlencode(query, doseq=True),
        "SERVER_NAME": parent.META["SERVER_NAME"],
        "SERVER_PORT": parent.META["SERVER_PORT"],
        "HTTP_HOST": parent.get_host(),
        "REMOTE_ADDR": parent.META.get("REMOTE_ADDR", ""),
        "wsgi.url_scheme": parent.scheme,
        "wsgi.input": io.BytesIO(payload),
        "CONTENT_TYPE": "application/json",
        "CONTENT_LENGTH": str(len(payload)),
        "HTTP_ACCEPT": "application/json",
    }
    # Limit propagation to this project's selected private DRF route. OAuth
    # requests carry the validated local identity instead of an Authorization header.
    keys = [
        "HTTP_ACCEPT_LANGUAGE",
        *("HTTP_" + h.upper().replace("-", "_") for h in mcp.forward_headers),
    ]
    if mcp.auth == "drf":
        if isinstance(parent.easymcp_request.successful_authenticator, SessionAuthentication):
            keys.extend(("HTTP_COOKIE", settings.CSRF_HEADER_NAME, "HTTP_REFERER", "HTTP_ORIGIN"))
        else:
            keys.append("HTTP_AUTHORIZATION")
    env.update({key: parent.META[key] for key in keys if key in parent.META})
    return env


def dispatch(parent, route, path_args, query, body, mcp):
    """Send one request to an allowlisted local route. Never follow redirects."""
    delegated = mcp.auth == "oauth"
    expected_auth = (
        DelegatedAuthentication
        if delegated
        else type(parent.easymcp_request.successful_authenticator)
    )
    if expected_auth not in route.authentication_classes:
        raise ToolError("The operation requires different authentication (403).")
    try:
        path = reverse(route.name, kwargs=path_args)
    except NoReverseMatch:
        raise ToolError("Invalid path arguments.") from None
    req = _InternalRequest(_environ(parent, route, path, query, body, mcp))
    req.actor, req.access = parent.user, parent.auth
    req.delegated, req.expected = delegated, route
    original = get_urlconf()
    try:
        response = _handler(tuple(settings.MIDDLEWARE)).get_response(req)
        status = response.status_code
        if not 200 <= status < 300:
            reason = {
                400: "Invalid request",
                401: "Authentication required",
                403: "Permission denied",
                404: "Not found",
                409: "Conflict",
                429: "Request limit reached",
            }.get(status, "Operation failed")
            raise ToolError(f"{reason} ({status}).")
        if not req.confirmed:
            raise ToolError("Could not verify the identity of this operation.")
        if status == 204:
            return {"status": 204}
        if response.streaming or "json" not in response.get("Content-Type", ""):
            raise ToolError("Expected a JSON response.")
        return json.loads(response.content)
    finally:
        req.close()
        set_urlconf(original)
