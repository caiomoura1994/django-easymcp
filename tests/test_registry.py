"""Standalone tools must work without DRF or an OAuth provider."""

import json

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponseForbidden
from django.test import RequestFactory

from django_easymcp import MCP, MCPContext, ToolError, public


def call(server, name, arguments, **headers):
    request = RequestFactory().post(
        "/mcp",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
        content_type="application/json",
        **headers,
    )
    return server.as_view()(request)


def test_public_function_remains_callable():
    mcp = MCP("Math", auth=public)

    @mcp.tool(read_only=True)
    def multiply(x: int, y: int = 2) -> int:
        """Multiply two integers."""
        return x * y

    assert multiply(3) == 6
    response = call(mcp, "multiply", {"x": 4})
    assert json.loads(response.content)["result"]["content"][0]["text"] == "8"
    assert "no-store" in response["Cache-Control"]
    assert call(mcp, "multiply", {"x": 4}, HTTP_ORIGIN="http://testserver:1234").status_code == 403
    for args in [{"x": "3"}, {"x": True}, {"x": 2, "user": 7}, {}]:
        assert json.loads(call(mcp, "multiply", args).content)["result"]["isError"]


def test_custom_auth_and_context():
    def authenticate(request):
        if "HTTP_AUTHORIZATION" not in request.META:
            return HttpResponseForbidden()
        request.user = get_user_model()(pk=42, username="trusted")
        return None

    mcp = MCP("Account", auth=authenticate)

    @mcp.tool
    def who(ctx: MCPContext):
        return ctx.user.username

    assert call(mcp, "who", {}).status_code == 403
    ok = call(mcp, "who", {}, HTTP_AUTHORIZATION="test")
    assert json.loads(ok.content)["result"]["content"][0]["text"] == "trusted"
    assert json.loads(call(mcp, "who", {"ctx": "other"}, HTTP_AUTHORIZATION="test").content)[
        "result"
    ]["isError"]
    with pytest.raises(ImproperlyConfigured, match="MCPContext"):
        anonymous = MCP("No auth", auth=public)
        anonymous.tool(who)
        anonymous.validate()


def test_errors_expose_only_public_messages():
    mcp = MCP("Test", auth=public)

    @mcp.tool
    def example(safe: bool):
        if safe:
            raise ToolError("Choose another item.")
        raise ValueError("Do not reveal.")

    assert b"Choose another item." in call(mcp, "example", {"safe": True}).content
    response = call(mcp, "example", {"safe": False})
    assert b"Do not reveal" not in response.content
    assert json.loads(response.content)["result"]["isError"]


@pytest.mark.parametrize(
    "target",
    [
        lambda a: a,
        lambda *args: None,
        lambda **kw: None,
    ],
)
def test_no_untyped_or_variadic_input(target):
    mcp = MCP("Types", auth=public)
    mcp.tool(target)
    with pytest.raises(ImproperlyConfigured):
        mcp.validate()


def test_configuration_is_checked_before_serving():
    def account(user_id: int):
        return user_id

    def one():
        return 1

    def two():
        return 2

    with pytest.raises(ImproperlyConfigured):
        MCP("No implicit public access", auth=None)
    mcp = MCP("Test", auth=public)
    with pytest.raises(ImproperlyConfigured):
        mcp.tool(one, read_only="false")
    mcp.tool(account)
    with pytest.raises(ImproperlyConfigured, match="reserved"):
        mcp.validate()
    duplicate = MCP("Test", auth=public)
    duplicate.tool(one)
    with pytest.raises(ImproperlyConfigured):
        duplicate.tool(one)
    duplicate.tool(two, name="one")
    with pytest.raises(ImproperlyConfigured, match="already registered"):
        duplicate.validate()
    frozen = MCP("Test", auth=public)
    frozen.validate()
    with pytest.raises(ImproperlyConfigured):
        frozen.tool(two)
