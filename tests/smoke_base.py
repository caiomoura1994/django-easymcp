"""Run from outside the checkout with only Django and the base wheel installed."""

import importlib.util
import json
from datetime import date
from typing import Literal

import django
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory


def main():
    for module in (
        "rest_framework",
        "oauth2_provider",
        "pydantic",
        "mcp",
        "django_mcpz",
        "django_msgspec",
        "jsonschema",
        "httpx",
        "httpx2",
        "build",
    ):
        assert importlib.util.find_spec(module) is None, module
    settings.configure(
        SECRET_KEY="temporary-test-key",
        ALLOWED_HOSTS=["testserver"],
        INSTALLED_APPS=["django_easymcp"],
    )
    django.setup()
    from django_easymcp import MCP, public

    for mode in ("drf", "oauth"):
        try:
            MCP("Requires extra", auth=mode)
        except ImproperlyConfigured as exc:
            assert f"django-easymcp[{mode}]" in str(exc)
        else:
            raise AssertionError(f"Missing installation hint for {mode}.")
    server = MCP("Base", auth=public)

    @server.tool(read_only=True)
    def hello(name: str) -> str:
        return f"Hello, {name}!"

    @server.tool(read_only=True)
    def total(items: list[dict[str, int]], unit: Literal["g", "kg"] = "g") -> dict:
        return {"total": sum(item["quantity"] for item in items), "unit": unit}

    def send(method, **params):
        request = RequestFactory().post(
            "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            content_type="application/json",
        )
        response = server.as_view()(request)
        assert response.status_code == 200
        return json.loads(response.content)["result"]

    assert [tool["name"] for tool in send("tools/list")["tools"]] == ["hello", "total"]
    assert (
        send("tools/call", name="hello", arguments={"name": "World"})["content"][0]["text"]
        == "Hello, World!"
    )
    assert send("tools/call", name="total", arguments={"items": [{"quantity": 2}]})[
        "structuredContent"
    ] == {"total": 2, "unit": "g"}
    assert send("tools/call", name="total", arguments={"items": [{"quantity": True}]})["isError"]

    optional = MCP("Optional", auth=public)

    @optional.tool
    def tomorrow(day: date) -> str:
        return day.isoformat()

    try:
        optional.validate()
    except ImproperlyConfigured as exc:
        assert "django-easymcp[pydantic]" in str(exc)
    else:
        raise AssertionError("Expected installation instructions for the optional dependency.")


if __name__ == "__main__":
    main()
