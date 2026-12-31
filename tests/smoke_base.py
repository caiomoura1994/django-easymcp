"""Run in an isolated environment with only the base wheel installed."""

import importlib.util
import json

import django
from django.conf import settings
from django.test import RequestFactory


def main():
    assert importlib.util.find_spec("rest_framework") is None
    assert importlib.util.find_spec("oauth2_provider") is None
    settings.configure(
        SECRET_KEY="temporary-test-key",
        ALLOWED_HOSTS=["testserver"],
        INSTALLED_APPS=["django_easymcp"],
    )
    django.setup()
    from django_easymcp import MCP, public

    mcp = MCP("Base", auth=public)

    @mcp.tool(read_only=True)
    def hello(name: str) -> str:
        return f"Hello, {name}!"

    request = RequestFactory().post(
        "/mcp",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "hello", "arguments": {"name": "World"}},
        },
        content_type="application/json",
    )
    response = mcp.as_view()(request)
    assert json.loads(response.content)["result"]["content"][0]["text"] == "Hello, World!"


if __name__ == "__main__":
    main()
