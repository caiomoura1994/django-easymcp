"""Exercise the published HTTP protocol with the official Python client."""

import asyncio
import json

import pytest

httpx2 = pytest.importorskip("httpx2", reason="Install the sdk group for interoperability tests.")
Client = pytest.importorskip(
    "mcp", reason="Install the sdk group for interoperability tests."
).Client


class Header(httpx2.Auth):
    def __init__(self, credential):
        self.credential = credential

    def auth_flow(self, request):
        request.headers["Authorization"] = self.credential
        yield request


async def exercise(url, credential, order, *, can_write, mode, version):
    async with Client(url, auth=Header(credential), read_timeout_seconds=10, mode=mode) as client:
        assert client.protocol_version == version
        assert client.server_info.name == "Little Shop · Private"
        assert client.server_capabilities.tools is not None
        listing = await client.list_tools()
        tools = {tool.name for tool in listing.tools}
        assert "catalog" in tools and "orders_list" in tools
        assert ("orders_create" in tools) == can_write
        result = await client.call_tool("orders_list", {})
        assert not result.is_error, result
        assert [item["id"] for item in json.loads(result.content[0].text)] == [order]
        result = await client.call_tool("orders_retrieve", {"pk": order})
        assert result.structured_content["id"] == order
        stock = await client.call_tool("stock", {"sku": "mug"})
        assert stock.content[0].text == "4"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(("mode", "version"), [("auto", "2026-07-28"), ("legacy", "2025-11-25")])
def test_official_mcp_client(live_server, stores, mode, version):
    order = stores[0]
    asyncio.run(
        exercise(
            live_server.url + "/private/mcp",
            "Token " + order.store.owner.auth_token.key,
            order.pk,
            can_write=True,
            mode=mode,
            version=version,
        )
    )


@pytest.mark.django_db(transaction=True)
def test_sdk_oauth_consent_to_viewset(live_server, stores, settings):
    from django.core.management import call_command
    from mcp.client.oauth import InMemoryOAuthStore, OAuthApp, RegisteredClient, ServerSettings
    from oauth_flow import HiddenFields

    from django_easymcp.oauth import oauth_settings

    url = live_server.url + "/mcp"
    settings.EASYMCP = {**settings.EASYMCP, "PUBLIC_URL": url}
    settings.OAUTH2_PROVIDER = oauth_settings(url)
    issuer = live_server.url + "/oauth"
    redirect = "https://assistant.example.org/callback"
    call_command(
        "mcp_register_client",
        "--name",
        "Personal assistant",
        "--client-id",
        "store-test",
        "--redirect-uri",
        redirect,
    )
    registered = RegisteredClient(
        issuer=issuer, client_id="store-test", token_endpoint_auth_method="none"
    )

    async def run():
        async with httpx2.AsyncClient(follow_redirects=True) as browser:

            async def authorize(auth, challenge):
                # The official client performs discovery, state verification and PKCE.
                # Only the human interaction with the Django forms is simulated.
                start = await auth.start_authorization(challenge)
                login = await browser.get(start.url)
                assert login.status_code == 200 and login.url.path == "/oauth/login/"
                form = HiddenFields(login).data
                consent = await browser.post(
                    login.url, data=dict(form, username="bob", password="only-a-test")
                )
                assert consent.status_code == 200 and consent.url.path == "/oauth/authorize/"
                allow = await browser.post(
                    consent.url,
                    data=dict(HiddenFields(consent).data, allow="true"),
                    follow_redirects=False,
                )
                assert allow.status_code == 302 and allow.headers["location"].startswith(
                    redirect + "?"
                )
                await auth.finish_authorization(allow.headers["location"])

            app = OAuthApp(
                "Personal assistant",
                store=InMemoryOAuthStore(),
                server_settings={
                    url: ServerSettings(
                        redirect_uri=redirect,
                        client=registered,
                        scopes=["mcp:read"],
                        allow_fixed_redirect_uri=True,
                    )
                },
                authorization_handler=authorize,
            )
            auth = app.auth(url, user_id="bob")
            async with Client(url, auth=auth, read_timeout_seconds=12) as client:
                tools = await client.list_tools()
                assert {tool.name for tool in tools.tools} == {
                    "stock",
                    "orders_list",
                    "orders_retrieve",
                    "catalog",
                    "my_store",
                }
                result = await client.call_tool("orders_list", {})
                assert not result.is_error, result
                assert [order["id"] for order in json.loads(result.content[0].text)] == [
                    stores[1].pk
                ]
                denied = await client.call_tool("orders_retrieve", {"pk": stores[0].pk})
                assert denied.is_error and "404" in denied.content[0].text
            token = (await auth.get_tokens()).access_token
            headers = {"Authorization": "Bearer " + token}
            # A hidden write operation cannot be called by name.
            resp = await browser.post(
                url,
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "orders_create",
                        "arguments": {"reference": "denied", "quantity": 1, "product": "mug"},
                    },
                },
            )
            assert "error" in resp.json()
            manage = await browser.get(issuer + "/connections/")
            assert "Personal assistant" in manage.text
            await browser.post(manage.url, data=HiddenFields(manage).data)
            assert (await browser.post(url, headers=headers, json={})).status_code == 401

    asyncio.run(run())
