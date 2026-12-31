"""OAuth access to the MCP resource and optional initial client registration."""

import secrets
from urllib.parse import urlsplit

from django.conf import settings
from oauth2_provider.contrib.rest_framework import OAuth2ProtectedResourceAuthentication
from oauth2_provider.utils import parse_bearer_token
from rest_framework.exceptions import AuthenticationFailed

from . import SCOPES, public_url


class MCPAuthentication(OAuth2ProtectedResourceAuthentication):
    www_authenticate_realm = "mcp"

    def get_resource_metadata_url(self, request):
        resource = urlsplit(public_url())
        return f"{resource.scheme}://{resource.netloc}/.well-known/oauth-protected-resource{resource.path}"

    def authenticate_header(self, request):
        # Without a scope hint, clients may request every advertised permission.
        challenge = super().authenticate_header(request)
        if "scope" in getattr(request, "oauth2_error", {}):
            return challenge
        return f'{challenge},scope="mcp:read"'

    def authenticate(self, request):
        if not parse_bearer_token(request.META.get("HTTP_AUTHORIZATION", "")):
            return None
        # Use HttpRequest so Toolkit does not trigger DRF parsing of the MCP JSON body.
        result = super().authenticate(request._request)
        if result is None:
            return None
        user, token = result
        # Toolkit allows unrestricted tokens by default. This resource never does.
        if (
            not user
            or not user.is_active
            or token.resource != [public_url()]
            or not set(token.scope.split()).intersection(SCOPES)
        ):
            request.oauth2_error = {"error": "invalid_token"}
            raise AuthenticationFailed("The token is not valid for this server.")
        return user, token


class RegistrationPermission:
    """Opt-in RFC 7591 registration requires a separately configured initial token."""

    def has_permission(self, request):
        expected = settings.EASYMCP.get("DCR_TOKEN")
        supplied = parse_bearer_token(request.META.get("HTTP_AUTHORIZATION", ""))
        return bool(
            expected and supplied and secrets.compare_digest(expected.encode(), supplied.encode())
        )
