"""Browser and PKCE helpers shared by the integration and installed-wheel tests."""

import base64
import hashlib
import secrets
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urlsplit

ORIGIN = "http://127.0.0.1:8000"
RESOURCE = ORIGIN + "/mcp"
CALLBACK = "https://assistant.example.org/return"
CLIENT_ID = "test-client"
CONSENT = "/oauth/authorize/"
CONNECTIONS = "/oauth/connections/"
METADATA = "/.well-known/oauth-protected-resource/mcp"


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
