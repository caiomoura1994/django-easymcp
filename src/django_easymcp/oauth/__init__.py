"""Optional OAuth provider. Safe to import while Django is reading settings."""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.http.request import split_domain_port

LOOPBACK = {"localhost", "127.0.0.1", "::1"}
SCOPES = {
    "mcp:read": "Read data through your available tools",
    "mcp:write": "Make changes through your available tools",
}


def safe_web_url(url: str) -> bool:
    """Only HTTPS and local development loopback HTTP URLs without credentials."""
    if not isinstance(url, str):
        return False
    try:
        parsed = urlsplit(url)
        return bool(
            parsed.hostname
            and split_domain_port(parsed.netloc)[0]
            and parsed.port != 0
            and parsed.username is None
            and not re.search(r"[\s\\#*\x00-\x1f]", url)
            and (
                parsed.scheme == "https"
                or (parsed.scheme == "http" and parsed.hostname in LOOPBACK)
            )
        )
    except ValueError:
        return False


def validate_resource(url: str) -> None:
    if not safe_web_url(url):
        raise ImproperlyConfigured("Use an HTTPS MCP URL, or HTTP on localhost for development.")
    parsed = urlsplit(url)
    if (
        "?" in url
        or not re.fullmatch(r"/[A-Za-z0-9_./~-]+", parsed.path)
        or "//" in parsed.path
        or set(parsed.path.split("/")).intersection({".", ".."})
        or parsed.path.split("/")[1] in {"oauth", ".well-known"}
    ):
        raise ImproperlyConfigured(
            "Set an MCP URL with its own path, such as https://shop.example/mcp."
        )


def public_url() -> str:
    url = getattr(settings, "EASYMCP", {}).get("PUBLIC_URL", "")
    validate_resource(url)
    return url


def oauth_settings(url: str, *, client_hosts: Iterable[str] = (), dcr: bool = False) -> dict:
    """Build OAUTH2_PROVIDER settings for a dedicated, local authorization server."""
    validate_resource(url)
    parsed = urlsplit(url)
    issuer = f"{parsed.scheme}://{parsed.netloc}/oauth"
    if isinstance(client_hosts, str):
        raise ImproperlyConfigured("Pass a list of trusted client hostnames.")
    hosts = list(client_hosts)
    if any(not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*", h) for h in hosts):
        raise ImproperlyConfigured(
            "Use exact hostnames for CIMD clients, without wildcards or URLs."
        )

    local = parsed.hostname in LOOPBACK
    return {
        "OAUTH2_PROTECTED_RESOURCE_IDENTIFIER": url,
        "OAUTH2_PROTECTED_RESOURCE_AUTHORIZATION_SERVERS": [issuer],
        "OIDC_ISS_ENDPOINT": issuer,
        "OAUTH2_RESPONSE_TYPES_SUPPORTED": ["code"],
        "OAUTH2_GRANT_TYPES_SUPPORTED": ["authorization_code", "refresh_token"],
        "OAUTH2_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED": [
            "none",
            "client_secret_basic",
            "client_secret_post",
        ],
        "SCOPES": SCOPES.copy(),
        "DEFAULT_SCOPES": ["mcp:read"],
        "READ_SCOPE": "mcp:read",
        "WRITE_SCOPE": "mcp:write",
        "PKCE_REQUIRED": True,
        "ACCESS_TOKEN_EXPIRE_SECONDS": 900,
        "ROTATE_REFRESH_TOKEN": True,
        "REFRESH_TOKEN_REUSE_PROTECTION": True,
        "REFRESH_TOKEN_GRACE_PERIOD_SECONDS": 0,
        "ALLOWED_REDIRECT_URI_SCHEMES": ["https", "http"] if local else ["https"],
        "ALLOW_URI_WILDCARDS": False,
        "COMPLIANT_BCP_RFC9700_IMPLICIT_GRANT": True,
        "COMPLIANT_BCP_RFC9700_PASSWORD_GRANT": True,
        "COMPLIANT_BCP_RFC9700_PKCE_METHOD": True,
        "COMPLIANT_BCP_RFC9700_ACCESS_TOKEN_TRANSPORT": True,
        "COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS": True,
        "COMPLIANT_BCP_RFC9700_TOKEN_STORAGE": True,
        "COMPLIANT_BCP_RFC9700_REDIRECT_URI_SCHEME": not local,
        "COMPLIANT_BCP_RFC9700_REDIRECT_URI_MATCHING": True,
        "COMPLIANT_BCP_RFC9700_REFRESH_TOKEN": True,
        "COMPLIANT_BCP_RFC9700_PKCE_REQUIRED": True,
        "CIMD_ENABLED": bool(hosts),
        "CIMD_METADATA_FETCHER": "django_easymcp.oauth.cimd.PublicClientMetadataFetcher",
        "CIMD_ALLOWED_HOSTS": hosts,
        "CIMD_REGISTRATION_PERMISSION_CLASSES": [
            "oauth2_provider.cimd.HostAllowlistCIMDPermission"
        ],
        "DCR_ENABLED": dcr,
        "DCR_REGISTRATION_PERMISSION_CLASSES": [
            "django_easymcp.oauth.authentication.RegistrationPermission"
        ],
        "DCR_REGISTRATION_TOKEN_EXPIRE_SECONDS": 86400,
    }


def authentication_class():
    from .drf import MCPAuthentication

    return MCPAuthentication


def urlpatterns(view):
    from .urls import routes

    return routes(view)
