"""Optional browser smoke test. Set PLAYWRIGHT_CHANNEL=chrome to use local Chrome."""

import json
import os
from pathlib import Path

import pytest
from django.core.management import call_command
from orders.models import Order

from django_easymcp.oauth import oauth_settings

playwright = pytest.importorskip("playwright.sync_api")


@pytest.mark.django_db(transaction=True)
def test_shop_in_browser(live_server, stores, settings):
    """Switch accounts in the same browser, using the real OAuth and MCP endpoints."""
    home = live_server.url + "/"
    resource = home + "mcp"
    settings.EASYMCP = {**settings.EASYMCP, "PUBLIC_URL": resource}
    settings.OAUTH2_PROVIDER = oauth_settings(resource)
    call_command(
        "mcp_register_client",
        "--name",
        "Shop explorer",
        "--client-id",
        "little-shop-browser",
        "--redirect-uri",
        home,
    )
    expect = playwright.expect
    with playwright.sync_playwright() as engine:
        channel = os.environ.get("PLAYWRIGHT_CHANNEL")
        if not channel and not Path(engine.chromium.executable_path).exists():
            channel = "chrome"
        browser = engine.chromium.launch(channel=channel)
        page = browser.new_page()
        page.set_default_timeout(10_000)
        errors = []
        page.on("pageerror", errors.append)
        for order, width, write in [(stores[0], 1280, False), (stores[1], 390, True)]:
            page.set_viewport_size({"width": width, "height": 844})
            page.goto(home)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if write:
                page.get_by_role("checkbox").check()
            page.get_by_role("button", name="Connect store").click()
            page.locator("input[name=username]").fill(order.store.owner.username)
            page.locator("input[name=password]").fill("only-a-test")
            page.get_by_role("button", name="Sign in").click()
            expect(page.locator(".permissions li")).to_have_count(2 if write else 1)
            page.get_by_role("button", name="Allow access").click()

            expect(page.locator("#store")).to_have_text(order.store.name)
            expect(page.locator("#tools")).to_have_value("orders_list")
            page.locator("#run").click()
            expect(page.locator("#status")).to_have_text("Success")
            orders = json.loads(page.locator("#result").inner_text())
            assert [row["id"] for row in orders] == [order.pk]
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            expect(page.locator("option[value=orders_create]")).to_have_count(int(write))
            if write:
                page.locator("#tools").select_option("orders_create")
                page.get_by_label("reference").fill("browser-order")
                page.get_by_role("button", name="Create order").click()
                expect(page.locator("#status")).to_have_text("Success")
                expect(page.locator("#result")).to_contain_text("browser-order")

            page.get_by_role("link", name="Connected apps").click()
            page.get_by_role("button", name="Disconnect Shop explorer").click()
            expect(page.get_by_text("No apps currently have access")).to_be_visible()
            page.goto(home)
            page.get_by_role("button", name="Sign out").click()
            expect(page.get_by_role("button", name="Sign out")).to_have_count(0)
        browser.close()
        assert not errors
    assert Order.objects.get(reference="browser-order").store_id == stores[1].store_id
