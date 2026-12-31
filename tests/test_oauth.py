"""Integration tests with a real Django OAuth Toolkit provider and DRF resource."""

import base64
import hashlib
import io
import secrets
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urlsplit

import django
import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, override_settings
from django.urls import clear_url_caches
from oauth2_provider.models import AccessToken, Application, RefreshToken
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from django_easymcp.oauth import authentication_class, oauth_settings
from django_easymcp.oauth import urlpatterns as oauth_urls
from django_easymcp.oauth.checks import check_oauth

pytestmark = [pytest.mark.django_db, pytest.mark.urls(__name__)]
ORIGIN = "http://127.0.0.1:8000"
RESOURCE = ORIGIN + "/mcp"
CALLBACK = "https://assistant.example.org/return"
CLIENT_ID = "test-client"
CONSENT = "/oauth/authorize/"
CONNECTIONS = "/oauth/connections/"
METADATA = "/.well-known/oauth-protected-resource/mcp"


class Resource(APIView):
    authentication_classes = [authentication_class()]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        return Response({"user": request.user.username, "scopes": request.auth.scope})


urlpatterns = oauth_urls(Resource.as_view())


class HiddenFields(HTMLParser):
    """Read the rendered form as a browser would, including CSRF."""

    def __init__(self, response):
        super().__init__()
        self.data = {}
        self.feed(response.content.decode())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("type") == "hidden":
            self.data[attrs["name"]] = attrs.get("value", "")


@pytest.fixture
def browser():
    return Client(enforce_csrf_checks=True, HTTP_HOST=urlsplit(ORIGIN).netloc)


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user(username="alix", password="a local fixture")


@pytest.fixture
def app():
    call_command(
        "mcp_register_client",
        "--name",
        "Notebook",
        "--client-id",
        CLIENT_ID,
        "--redirect-uri",
        CALLBACK,
        stdout=io.StringIO(),
    )
    return Application.objects.get(client_id=CLIENT_ID)


def authorization(client_id=CLIENT_ID, **kwargs):
    verifier = secrets.token_urlsafe(60)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    params = {
        "client_id": client_id,
        "redirect_uri": CALLBACK,
        "scope": "mcp:read",
        "resource": RESOURCE,
        "response_type": "code",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "request-state",
        **kwargs,
    }
    return CONSENT + "?" + urlencode(params), verifier


def post(browser, url, data):
    return browser.post(url, data=urlencode(data), content_type="application/x-www-form-urlencoded")


def exchange(browser, **params):
    params.setdefault("client_id", CLIENT_ID)
    return post(browser, "/oauth/token/", dict(resource=RESOURCE, **params))


def approve(browser, client_id=CLIENT_ID):
    url, verifier = authorization(client_id)
    consent = browser.get(url)
    assert consent.status_code == 200, consent.content
    fields = HiddenFields(consent).data
    approved = post(browser, url, dict(fields, allow="true"))
    assert approved.status_code == 302, approved.content
    assert approved.url.startswith(CALLBACK + "?")
    query = parse_qs(urlsplit(approved.url).query)
    assert query["state"] == ["request-state"]
    assert query["iss"] == [ORIGIN + "/oauth"]
    return {
        "client_id": client_id,
        "code": query["code"][0],
        "grant_type": "authorization_code",
        "redirect_uri": CALLBACK,
        "code_verifier": verifier,
    }


def issue(browser, client_id=CLIENT_ID):
    params = approve(browser, client_id)
    response = exchange(browser, **params)
    assert response.status_code == 200, response.content
    return response.json()


def call(browser, token):
    return browser.post(
        "/mcp", data={}, content_type="application/json", HTTP_AUTHORIZATION="Bearer " + token
    )


def test_discovery(browser):
    anonymous = browser.post("/mcp")
    assert anonymous.status_code == 401
    assert f'resource_metadata="{ORIGIN}{METADATA}"' in anonymous["WWW-Authenticate"]
    assert 'scope="mcp:read"' in anonymous["WWW-Authenticate"]
    resource = browser.get(METADATA).json()
    assert resource["resource"] == RESOURCE
    assert resource["authorization_servers"] == [ORIGIN + "/oauth"]
    server = browser.get("/.well-known/oauth-authorization-server/oauth").json()
    assert server["issuer"] == ORIGIN + "/oauth"
    assert server["authorization_endpoint"] == ORIGIN + CONSENT
    assert server["token_endpoint"] == ORIGIN + "/oauth/token/"
    assert server["code_challenge_methods_supported"] == ["S256"]
    assert server["grant_types_supported"] == ["authorization_code", "refresh_token"]
    assert "registration_endpoint" not in server
    assert not server["client_id_metadata_document_supported"]
    assert browser.get("/oauth/applications/").status_code == 404


@pytest.mark.skipif(django.VERSION < (5, 1), reason="LoginRequiredMiddleware arrived in 5.1")
@override_settings(
    MIDDLEWARE=[*settings.MIDDLEWARE, "django.contrib.auth.middleware.LoginRequiredMiddleware"]
)
def test_project_with_login_required_middleware(browser, app):
    assert browser.get(METADATA).status_code == 200
    assert browser.get("/.well-known/oauth-authorization-server/oauth").status_code == 200
    assert exchange(browser, grant_type="unknown").status_code == 400
    # The browser screens still require sign-in and use our opt-in login page.
    assert browser.get(CONNECTIONS).url.startswith("/oauth/login/?next=")
    assert browser.get(authorization()[0]).url.startswith("/oauth/login/?next=")


def test_consent_login_and_denial(browser, app, user):
    url, _ = authorization()
    start = browser.get(url)
    assert start.url.startswith("/oauth/login/?next=")
    login = browser.get(start.url)
    assert login.status_code == 200
    fields = HiddenFields(login).data
    logged = post(browser, start.url, dict(fields, username="alix", password="a local fixture"))
    consent = browser.get(logged.url)
    assert consent.status_code == 200
    assert b"Notebook" in consent.content
    assert b"assistant.example.org" in consent.content
    assert b"alix" in consent.content
    assert b"Read data" in consent.content and b"Make changes" not in consent.content
    assert "no-store" in consent["Cache-Control"]
    assert consent["X-Frame-Options"] == "DENY"
    assert post(browser, url, {}).status_code == 403
    refused = post(browser, url, HiddenFields(consent).data)
    query = parse_qs(urlsplit(refused.url).query)
    assert query["error"] == ["access_denied"]
    assert "code" not in query


def test_refresh_and_disconnect(browser, app, user):
    browser.force_login(user)
    token = issue(browser)
    assert call(browser, token["access_token"]).json() == {"user": "alix", "scopes": "mcp:read"}
    assert not AccessToken.objects.filter(token=token["access_token"]).exists()
    rotate = exchange(browser, grant_type="refresh_token", refresh_token=token["refresh_token"])
    assert rotate.status_code == 200, rotate.content
    fresh = rotate.json()
    assert call(browser, fresh["access_token"]).status_code == 200
    second = issue(browser)
    outstanding = approve(browser)
    page = browser.get(CONNECTIONS)
    assert page.status_code == 200
    assert page.content.count(b"<bdi>Notebook</bdi>") == 1
    assert post(browser, CONNECTIONS, {"application_id": app.pk}).status_code == 403
    removed = post(browser, CONNECTIONS, HiddenFields(page).data)
    assert removed.status_code == 302
    assert not RefreshToken.objects.filter(user=user, revoked__isnull=True).exists()
    for current in (fresh, second):
        assert call(browser, current["access_token"]).status_code == 401
        assert (
            exchange(
                browser, grant_type="refresh_token", refresh_token=current["refresh_token"]
            ).status_code
            == 400
        )
    assert exchange(browser, **outstanding).status_code == 400
    assert b"No apps" in browser.get(CONNECTIONS).content


def test_user_cannot_revoke_another_users_connection(browser, app, user, django_user_model):
    browser.force_login(user)
    original = issue(browser)
    browser.force_login(django_user_model.objects.create_user(username="dev"))
    issue(browser)
    post(browser, CONNECTIONS, HiddenFields(browser.get(CONNECTIONS)).data)
    assert call(browser, original["access_token"]).status_code == 200


def test_changed_consent_rejected(browser, user, app):
    browser.force_login(user)
    url, _ = authorization()
    fields = HiddenFields(browser.get(url)).data
    fields.update(scope="mcp:read mcp:write", allow="true")
    assert post(browser, url, fields).status_code == 400


def test_wrong_audience_and_inactive_account_rejected(browser, user, app):
    browser.force_login(user)
    token = issue(browser)["access_token"]
    for audience in ([], [ORIGIN], [RESOURCE, ORIGIN]):
        AccessToken.objects.filter(user=user).update(resource=audience)
        assert call(browser, token).status_code == 401
    AccessToken.objects.filter(user=user).update(resource=[RESOURCE])
    user.is_active = False
    user.save()
    assert call(browser, token).status_code == 401


def test_token_exchange_requires_exact_resource(browser, user, app):
    browser.force_login(user)
    params = approve(browser)
    for data in (params, dict(params, resource=ORIGIN)):
        response = post(browser, "/oauth/token/", data)
        assert response.status_code == 400
        assert response.json() == {"error": "invalid_target"}
    assert exchange(browser, **params).status_code == 200


@pytest.mark.parametrize(
    "params",
    [
        {"resource": "https://elsewhere.example/mcp"},
        {"code_challenge_method": "plain"},
        {"response_type": "token"},
        {"redirect_uri": "http://example.com/callback"},
    ],
)
def test_unsupported_authorization(browser, user, app, params):
    browser.force_login(user)
    assert browser.get(authorization(**params)[0]).status_code == 400


def test_pkce_and_revocation(browser, user, app):
    browser.force_login(user)
    invalid = approve(browser)
    invalid["code_verifier"] = secrets.token_urlsafe(60)
    assert exchange(browser, **invalid).status_code == 400
    token = issue(browser)["access_token"]
    assert (
        post(browser, "/oauth/revoke_token/", {"client_id": CLIENT_ID, "token": token}).status_code
        == 200
    )
    assert call(browser, token).status_code == 401


def test_oauth_client_registration():
    output = io.StringIO()
    call_command(
        "mcp_register_client",
        "--name",
        "Assistant",
        "--redirect-uri",
        "http://127.0.0.1:3545/redirect",
        "--confidential",
        stdout=output,
    )
    assert "client_secret=" in output.getvalue()
    assert Application.objects.get().client_type == "confidential"
    with pytest.raises(CommandError):
        call_command(
            "mcp_register_client",
            "--name",
            "Example",
            "--redirect-uri",
            "http://example.com/callback",
        )


def test_settings_checks():
    assert check_oauth(None) == []
    with override_settings(EASYMCP={"PUBLIC_URL": "http://prod.example/mcp"}):
        assert check_oauth(None)[0].id == "django_easymcp.E101"
    with override_settings(MIDDLEWARE=[]):
        assert "django_easymcp.E103" in {err.id for err in check_oauth(None)}
    with override_settings(OAUTH2_PROVIDER=oauth_settings(RESOURCE, dcr=True)):
        assert "django_easymcp.E109" in {err.id for err in check_oauth(None)}
    with override_settings(EASYMCP={"PUBLIC_URL": RESOURCE}, LOGIN_URL="missing-login"):
        assert "django_easymcp.E105" in {err.id for err in check_oauth(None)}
    with override_settings(EASYMCP={"PUBLIC_URL": RESOURCE}, LOGIN_URL="oauth2_provider:login"):
        assert check_oauth(None) == []


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org",
        "http://example.org/mcp",
        "https://example.org/path?foo",
        "https://user@example.org/mcp",
        "https://example.org/mcp#top",
        "https://example.org/.well-known/mcp",
        "https://example.org/../mcp",
        "https://example.org%20host/mcp",
        None,
    ],
)
def test_invalid_resource(url):
    with pytest.raises(ImproperlyConfigured):
        oauth_settings(url)


class FakeMetadata:
    def fetch(self, client_id):
        assert client_id == "https://client.example.org/client.json"
        return {
            "client_id": client_id,
            "client_name": "Automated client",
            "grant_types": ["authorization_code", "refresh_token"],
            "redirect_uris": [CALLBACK],
            "token_endpoint_auth_method": "none",
        }, 3600


@override_settings(
    OAUTH2_PROVIDER={
        **oauth_settings(RESOURCE, client_hosts=["client.example.org"]),
        "CIMD_METADATA_FETCHER": f"{__name__}.FakeMetadata",
    }
)
def test_trusted_client_registration(browser, user):
    browser.force_login(user)
    token = issue(browser, "https://client.example.org/client.json")
    assert call(browser, token["access_token"]).status_code == 200
    assert Application.objects.get().name == "Automated client"


@override_settings(
    OAUTH2_PROVIDER=oauth_settings(RESOURCE, dcr=True),
    EASYMCP={**settings.EASYMCP, "DCR_TOKEN": "fixture-token"},
)
def test_restricted_dcr(browser):
    global urlpatterns
    original = urlpatterns
    urlpatterns = oauth_urls(Resource.as_view())
    clear_url_caches()
    try:
        payload = {
            "redirect_uris": [CALLBACK],
            "client_name": "Test client",
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code"],
        }
        assert (
            browser.post("/oauth/register/", payload, content_type="application/json").status_code
            == 401
        )
        created = browser.post(
            "/oauth/register/",
            payload,
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer fixture-token",
        )
        assert created.status_code == 201, created.content
    finally:
        urlpatterns = original
        clear_url_caches()
