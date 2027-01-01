"""Match CIMD capabilities to the public authorization-code flow served by EasyMCP."""

from oauth2_provider.cimd import CIMDError, SafeMetadataFetcher
from oauth2_provider.settings import oauth2_settings

_JWT_BEARER = "urn:ietf:params:oauth:grant-type:jwt-bearer"


def _strings(value):
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise CIMDError("Expected a non-empty list of client capabilities.")
    return value


class PublicClientMetadataFetcher(SafeMetadataFetcher):
    """Keep DOT's protected fetch and validation. Never add an unadvertised method."""

    def fetch(self, client_id):
        metadata, max_age = super().fetch(client_id)
        # SEP-3149 clients can advertise multiple methods alongside a legacy preference.
        # DOT currently models one method and one primary grant per Application.
        legacy = metadata.get("token_endpoint_auth_method", "none")
        methods = _strings(metadata.get("token_endpoint_auth_methods_supported", [legacy]))
        if (
            "none" not in oauth2_settings.OAUTH2_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED
            or "none" not in methods
            or legacy not in ("none", "private_key_jwt")
        ):
            raise CIMDError("EasyMCP requires a public client with PKCE.")
        grants = _strings(metadata.get("grant_types", ["authorization_code"]))
        if "authorization_code" not in grants or "code" not in _strings(
            metadata.get("response_types", ["code"])
        ):
            raise CIMDError("Client must support the authorization code flow.")
        # JWT-bearer is an additional capability, never an enabled grant on this server.
        # Leave other values untouched for DOT to reject, including conflicting grants.
        return {
            **metadata,
            "token_endpoint_auth_method": "none",
            "grant_types": [grant for grant in grants if grant != _JWT_BEARER],
        }, max_age
