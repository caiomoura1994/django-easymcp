from django.apps import AppConfig, apps
from django.conf import settings
from django.core import checks
from django.core.exceptions import ImproperlyConfigured
from django.urls import URLResolver, get_resolver


class EasyMCPConfig(AppConfig):
    name = "django_easymcp"
    verbose_name = "Django EasyMCP"

    def ready(self):
        if apps.is_installed("oauth2_provider"):
            from .oauth import checks as oauth_checks  # noqa: F401


@checks.register(checks.Tags.urls)
def check_tools(app_configs, **kwargs):
    errors = []
    seen = set()

    def visit(resolver):
        if resolver in seen:
            return
        seen.add(resolver)
        for pattern in resolver.url_patterns:
            if isinstance(pattern, URLResolver):
                visit(pattern)
            elif (mcp := getattr(pattern.callback, "easymcp", None)) is not None:
                authenticators = pattern.callback.easymcp_authenticators
                jwt = getattr(settings, "SIMPLE_JWT", {})
                if any(
                    base.__module__ == "rest_framework_simplejwt.authentication"
                    for cls in authenticators
                    for base in cls.__mro__
                ) and not (jwt.get("AUDIENCE") and jwt.get("ISSUER")):
                    errors.append(
                        checks.Warning(
                            f"{mcp.name} uses Simple JWT without both AUDIENCE and ISSUER.",
                            hint="Ensure these API credentials are intended for this private MCP endpoint. "
                            "Configure both claims on issuance and validation or use auth='oauth'.",
                            id="django_easymcp.W001",
                        )
                    )
                try:
                    mcp.validate()
                except ImproperlyConfigured as exc:
                    errors.append(checks.Error(str(exc), id="django_easymcp.E001"))

    visit(get_resolver())
    return errors
