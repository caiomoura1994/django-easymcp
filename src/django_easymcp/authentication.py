from rest_framework.authentication import BaseAuthentication


class DelegatedAuthentication(BaseAuthentication):
    """Accept an OAuth identity only on an internal request from this library.

    No client-supplied header can set this attribute. Place this authenticator
    on routes that explicitly allow delegated MCP access.
    """

    def authenticate(self, request):
        from .drf import _InternalRequest

        raw = request._request
        if isinstance(raw, _InternalRequest) and raw.delegated:
            return raw.actor, raw.access
        return None
