"""Mount a single MCP resource and its dedicated authorization server."""

from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.urls import include, path
from oauth2_provider.views import (
    DynamicClientRegistrationManagementView,
    DynamicClientRegistrationView,
    OAuthProtectedResourceMetadataView,
    OAuthServerMetadataView,
    RevokeTokenView,
)

from . import public_url
from .views import ConnectedApps, Consent, Login, Token


def routes(view):
    resource = urlsplit(public_url()).path
    # Protocol endpoints authenticate with OAuth, even if the project installs
    # LoginRequiredMiddleware to redirect anonymous browser requests to sign-in.
    issuer_metadata = login_not_required(OAuthServerMetadataView.as_view())
    resource_metadata = login_not_required(OAuthProtectedResourceMetadataView.as_view())
    oauth = [
        path("authorize/", Consent.as_view(), name="authorize"),
        path("token/", login_not_required(Token.as_view()), name="token"),
        path("revoke_token/", login_not_required(RevokeTokenView.as_view()), name="revoke-token"),
        path("connections/", ConnectedApps.as_view(), name="connections"),
        path(
            ".well-known/oauth-authorization-server", issuer_metadata, name="oauth-server-metadata"
        ),
    ]
    if settings.EASYMCP.get("LOGIN") == "builtin":
        oauth.append(path("login/", Login.as_view(), name="login"))
    if settings.OAUTH2_PROVIDER.get("DCR_ENABLED"):
        oauth.extend(
            [
                path(
                    "register/",
                    login_not_required(DynamicClientRegistrationView.as_view()),
                    name="dcr-register",
                ),
                path(
                    "register/<str:client_id>/",
                    login_not_required(DynamicClientRegistrationManagementView.as_view()),
                    name="dcr-register-management",
                ),
            ]
        )

    # Serve only the configured resource and issuer. Do not claim a site's other metadata.
    return [
        path(resource.lstrip("/"), view, name="easymcp-resource"),
        path(
            ".well-known/oauth-protected-resource" + resource,
            resource_metadata,
            name="easymcp-metadata",
        ),
        path(
            ".well-known/oauth-authorization-server/oauth", issuer_metadata, name="easymcp-issuer"
        ),
        path("oauth/", include((oauth, "oauth2_provider"))),
    ]
