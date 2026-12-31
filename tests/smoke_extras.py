"""Run against a single installed wheel in a fresh environment without test dependencies."""

import base64
import sys
from datetime import date
from importlib.util import find_spec
from urllib.parse import urlsplit

import django
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client
from django.urls import path
from oauth_flow import CALLBACK, CLIENT_ID, METADATA, ORIGIN, RESOURCE, issue, post

from django_easymcp import MCP, MCPContext, public
from django_easymcp.oauth import oauth_settings

extras = set(sys.argv[1].split(","))
for module in ("mcp", "jsonschema", "httpx", "httpx2", "build"):
    assert find_spec(module) is None, module
for extra, module in (
    ("drf", "rest_framework"),
    ("oauth", "oauth2_provider"),
    ("pydantic", "pydantic"),
):
    assert (find_spec(module) is not None) == (extra in extras), module

apps = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django_easymcp",
]
if "oauth" in extras:
    apps.append("oauth2_provider")
if "drf" in extras:
    apps.append("rest_framework")
settings.configure(
    SECRET_KEY="local-wheel-test",
    ALLOWED_HOSTS=[urlsplit(ORIGIN).hostname],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    ROOT_URLCONF=__name__,
    INSTALLED_APPS=apps,
    MIDDLEWARE=[
        "django.contrib.sessions.middleware.SessionMiddleware",
        "django.contrib.auth.middleware.AuthenticationMiddleware",
    ],
    TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}],
    EASYMCP={"PUBLIC_URL": RESOURCE, "LOGIN": "builtin"},
    OAUTH2_PROVIDER=oauth_settings(RESOURCE) if "oauth" in extras else {},
)
django.setup()
browser = Client(enforce_csrf_checks=True, HTTP_HOST=urlsplit(ORIGIN).netloc)
urlpatterns = []


def send(credential="", name=None, **arguments):
    body = {"id": 1, "jsonrpc": "2.0", "method": "tools/list"}
    if name:
        body.update(method="tools/call", params={"name": name, "arguments": arguments})
    return browser.post(
        "/mcp", body, content_type="application/json", HTTP_AUTHORIZATION=credential
    )


if extras == {"pydantic"}:
    server = MCP("Dates", auth=public)

    @server.tool
    def year(day: date):
        return str(day.year)

    urlpatterns.append(path("mcp", server.as_view()))
    assert send(name="year", day="2026-01-01").json()["result"]["content"][0]["text"] == "2026"
    sys.exit(0)

server = MCP("Accounts", auth="oauth" if "oauth" in extras else "drf")


@server.tool(read_only=True)
def whoami(ctx: MCPContext):
    return ctx.user.username


@server.tool
def change():
    raise AssertionError("A read-only grant must not allow writes.")


if "drf" in extras:
    from rest_framework.authentication import BasicAuthentication
    from rest_framework.decorators import api_view, authentication_classes, permission_classes
    from rest_framework.permissions import IsAuthenticated
    from rest_framework.response import Response

    from django_easymcp.authentication import DelegatedAuthentication

    @server.tool
    @api_view(["GET"])
    @authentication_classes([BasicAuthentication, DelegatedAuthentication])
    @permission_classes([IsAuthenticated])
    def profile(request, number):
        return Response({"name": request.user.username, "number": number})

    urlpatterns.append(path("profile/<int:number>/", profile, name="profile"))

if "oauth" in extras:
    urlpatterns.extend(server.urlpatterns())
else:
    urlpatterns.append(path("mcp", server.as_view()))

call_command("check")
call_command("migrate", interactive=False, verbosity=0)
user = get_user_model().objects.create_user(username="alix", password="local-test")
assert send().status_code == 401
if "oauth" in extras:
    call_command(
        "mcp_register_client",
        "--name",
        "Test",
        "--client-id",
        CLIENT_ID,
        "--redirect-uri",
        CALLBACK,
    )
    browser.force_login(user)
    challenge = send()
    assert challenge.status_code == 401
    assert f'resource_metadata="{ORIGIN}{METADATA}"' in challenge["WWW-Authenticate"]
    assert 'scope="mcp:read"' in challenge["WWW-Authenticate"]
    assert browser.get(METADATA).json()["resource"] == RESOURCE
    token = issue(browser)["access_token"]
    credential = "Bearer " + token
    browser.logout()
    names = {tool["name"] for tool in send(credential).json()["result"]["tools"]}
    assert "whoami" in names and "change" not in names
    assert "error" in send(credential, "change").json()
else:
    credential = "Basic " + base64.b64encode(b"alix:local-test").decode()

assert send(credential, "whoami").json()["result"]["content"][0]["text"] == "alix"
if "drf" in extras:
    response = send(credential, "profile", number=7)
    assert response.json()["result"]["structuredContent"] == {"name": "alix", "number": 7}
    assert send(credential, "profile", number=True).json()["result"]["isError"]

if "oauth" in extras:
    revoked = post(browser, "/oauth/revoke_token/", {"client_id": CLIENT_ID, "token": token})
    assert revoked.status_code == 200
    assert send(credential).status_code == 401
