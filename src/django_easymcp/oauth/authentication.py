"""OAuth access to the MCP resource and optional initial client registration."""

import secrets
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import SuspiciousOperation
from django.http import JsonResponse
from oauth2_provider.oauth2_backends import get_oauthlib_core
from oauth2_provider.utils import parse_bearer_token
from oauth2_provider.www_authenticate import build_bearer_challenge

from . import SCOPES, public_url


def authenticate(request):
    """Validate the bearer token against this resource, independent of browser sessions."""
    if not parse_bearer_token(request.META.get("HTTP_AUTHORIZATION", "")):
        return None
    try:
        valid, credentials = get_oauthlib_core().verify_request(request, scopes=[])
    except ValueError as exc:
        if str(exc) == "Invalid hex encoding in query string.":
            raise SuspiciousOperation(str(exc)) from exc
        raise
    if not valid:
        request.oauth2_error = getattr(credentials, "oauth2_error", None) or {
            "error": "invalid_token"
        }
        return None
    user, token = credentials.user, credentials.access_token
    # Toolkit permits unrestricted tokens. Only accept this resource's own grants.
    if (
        not user
        or not user.is_authenticated
        or not user.is_active
        or token.resource != [public_url()]
        or not set(token.scope.split()).intersection(SCOPES)
    ):
        request.oauth2_error = {"error": "invalid_token"}
        return None
    return user, token


def challenge(request):
    resource = urlsplit(public_url())
    # A scope hint prevents clients from requesting every advertised permission.
    return build_bearer_challenge(
        request,
        realm="mcp",
        oauth2_error={"scope": "mcp:read", **getattr(request, "oauth2_error", {})},
        resource_metadata_url=f"{resource.scheme}://{resource.netloc}/.well-known/oauth-protected-resource{resource.path}",
    )


def gateway(mcp):
    def view(request):
        credentials = authenticate(request)
        if credentials is None:
            return JsonResponse(
                {"detail": "A valid bearer token is required."},
                status=401,
                headers={"WWW-Authenticate": challenge(request)},
            )
        request.user, request.auth = credentials
        return mcp._server(request)

    return view


class RegistrationPermission:
    """Opt-in RFC 7591 registration requires a separately configured initial token."""

    def has_permission(self, request):
        expected = settings.EASYMCP.get("DCR_TOKEN")
        supplied = parse_bearer_token(request.META.get("HTTP_AUTHORIZATION", ""))
        return bool(
            expected and supplied and secrets.compare_digest(expected.encode(), supplied.encode())
        )
