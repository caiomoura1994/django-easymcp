"""DRF adapter for the same bearer verification used by the Django endpoint."""

from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .authentication import authenticate, challenge


class MCPAuthentication(BaseAuthentication):
    def authenticate(self, request):
        # Use HttpRequest so Toolkit does not trigger DRF parsing of the MCP JSON body.
        result = authenticate(request._request)
        if result is None and getattr(request._request, "oauth2_error", None):
            raise AuthenticationFailed("The token is not valid for this server.")
        return result

    def authenticate_header(self, request):
        return challenge(request._request)
