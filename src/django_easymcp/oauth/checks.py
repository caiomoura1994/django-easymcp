"""Checks for the bundled provider, only when a project opts into OAuth."""

from urllib.parse import urlsplit

from django.conf import settings
from django.core import checks
from django.core.exceptions import ImproperlyConfigured
from django.http.request import split_domain_port, validate_host
from django.shortcuts import resolve_url
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.urls import NoReverseMatch, Resolver404, resolve

from . import LOOPBACK, public_url


@checks.register(checks.Tags.security)
def check_oauth(app_configs, **kwargs):
    config = getattr(settings, "EASYMCP", {})
    if "PUBLIC_URL" not in config:
        return []
    errors = []

    def error(message, code):
        errors.append(checks.Error(message, id=f"django_easymcp.E{code}"))

    try:
        url = public_url()
    except ImproperlyConfigured as exc:
        error(str(exc), 101)
        return errors
    resource = urlsplit(url)
    host, _ = split_domain_port(resource.netloc)
    if not validate_host(host, settings.ALLOWED_HOSTS) and not (
        settings.DEBUG and not settings.ALLOWED_HOSTS and resource.hostname in LOOPBACK
    ):
        error("Add the MCP public hostname to ALLOWED_HOSTS.", 102)

    middlewares = list(getattr(settings, "MIDDLEWARE", ()))
    required = [
        "django.contrib.sessions.middleware.SessionMiddleware",
        "django.contrib.auth.middleware.AuthenticationMiddleware",
    ]
    if not all(name in middlewares for name in required) or (
        middlewares.index(required[0]) > middlewares.index(required[1])
    ):
        error("Enable SessionMiddleware followed by AuthenticationMiddleware for OAuth.", 103)
    login = config.get("LOGIN", "project")
    if login not in {"builtin", "project"}:
        error("EASYMCP['LOGIN'] must be 'project' or 'builtin'.", 104)
    if login == "project":
        try:
            login_url = urlsplit(resolve_url(settings.LOGIN_URL))
            if not login_url.netloc:
                resolve(login_url.path)
        except (NoReverseMatch, Resolver404, ValueError):
            error("Configure LOGIN_URL or opt in to the builtin login page.", 105)

    for name in ["authorize", "connected_apps"] + (["login"] if login == "builtin" else []):
        try:
            get_template(f"django_easymcp/oauth/{name}.html")
        except TemplateDoesNotExist:
            error(f"Enable Django app template loading for the OAuth {name} page.", 106)
    provider = getattr(settings, "OAUTH2_PROVIDER", {})
    if (
        provider.get("OAUTH2_PROTECTED_RESOURCE_IDENTIFIER") != url
        or not provider.get("PKCE_REQUIRED")
        or not provider.get("COMPLIANT_BCP_RFC9700_PKCE_METHOD")
        or provider.get("ALLOW_URI_WILDCARDS")
        or not provider.get("ROTATE_REFRESH_TOKEN")
        or not provider.get("REFRESH_TOKEN_REUSE_PROTECTION")
    ):
        error("Configure OAUTH2_PROVIDER with oauth_settings(EASYMCP['PUBLIC_URL']).", 107)
    if provider.get("CIMD_ENABLED") and (
        not provider.get("CIMD_ALLOWED_HOSTS")
        or "*" in provider["CIMD_ALLOWED_HOSTS"]
        or "oauth2_provider.cimd.HostAllowlistCIMDPermission"
        not in provider.get("CIMD_REGISTRATION_PERMISSION_CLASSES", ())
    ):
        error("CIMD requires a list of trusted client hosts.", 108)
    if provider.get("DCR_ENABLED") and (
        not config.get("DCR_TOKEN")
        or "django_easymcp.oauth.authentication.RegistrationPermission"
        not in provider.get("DCR_REGISTRATION_PERMISSION_CLASSES", ())
    ):
        error("DCR requires restricted registration and an initial EASYMCP['DCR_TOKEN'].", 109)

    expected = {
        resource.path: "easymcp-resource",
        "/.well-known/oauth-protected-resource" + resource.path: "easymcp-metadata",
        "/.well-known/oauth-authorization-server/oauth": "easymcp-issuer",
        "/oauth/authorize/": "oauth2_provider:authorize",
        "/oauth/token/": "oauth2_provider:token",
        "/oauth/revoke_token/": "oauth2_provider:revoke-token",
        "/oauth/connections/": "oauth2_provider:connections",
    }
    if login == "builtin":
        expected["/oauth/login/"] = "oauth2_provider:login"
    for route, name in expected.items():
        try:
            if resolve(route).view_name == name:
                continue
        except Resolver404:
            pass
        error(f"Missing or shadowed OAuth route {route}. Mount mcp.urlpatterns() at the root.", 110)
    return errors
