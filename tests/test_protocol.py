"""Black-box MCP tests that do not need an MCP SDK."""

import json
from base64 import b64encode

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory

from django_easymcp import MCP, ToolError, public

MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26")
VERSION = "io.modelcontextprotocol/protocolVersion"
CAPS = "io.modelcontextprotocol/clientCapabilities"
SERVER = "io.modelcontextprotocol/serverInfo"


@pytest.fixture
def endpoint():
    mcp = MCP("Tiny", auth=public, version="1.1", instructions="Read a value.")
    history = []

    @mcp.tool(read_only=True)
    def echo(number: int):
        """Return an object."""
        history.append(number)
        return {"number": number}

    def post(message, **headers):
        req = RequestFactory().post("/mcp", message, content_type="application/json", **headers)
        response = mcp.as_view()(req)
        return response.status_code, json.loads(response.content) if response.content else None

    post.history = history
    return post


def message(method, **params):
    return {"jsonrpc": "2.0", "id": "demo", "method": method, "params": params}


def modern(method, **params):
    msg = message(method, _meta={VERSION: MODERN, CAPS: {}}, **params)
    headers = {"HTTP_MCP_PROTOCOL_VERSION": MODERN, "HTTP_MCP_METHOD": method}
    if "name" in params:
        headers["HTTP_MCP_NAME"] = params["name"]
    return msg, headers


@pytest.mark.parametrize("version", [*LEGACY, "2024-11-05"])
def test_initialize_handshake(endpoint, version):
    status, data = endpoint(
        message(
            "initialize",
            protocolVersion=version,
            clientInfo={"name": "Inspector", "version": "1"},
            capabilities={},
        )
    )
    assert status == 200
    assert data["id"] == "demo"
    result = data["result"]
    assert result["protocolVersion"] == (version if version in LEGACY else LEGACY[0])
    assert result["serverInfo"] == {"name": "Tiny", "version": "1.1"}
    assert result["capabilities"] == {"tools": {}}
    assert result["instructions"] == "Read a value."
    initialized = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert endpoint(initialized) == (202, None)
    assert endpoint(message("ping"))[1]["result"] == {}
    _, tools = endpoint(message("tools/list"), HTTP_MCP_PROTOCOL_VERSION=result["protocolVersion"])
    assert tools["result"]["tools"][0]["name"] == "echo"


def test_discovery_and_direct_call_without_session(endpoint):
    msg, headers = modern("server/discover")
    status, data = endpoint(msg, **headers)
    assert status == 200
    result = data["result"]
    assert result["resultType"] == "complete"
    assert result["_meta"][SERVER] == {"name": "Tiny", "version": "1.1"}
    assert MODERN in result["supportedVersions"]
    assert result["capabilities"] == {"tools": {}}
    assert result["instructions"] == "Read a value."
    msg, headers = modern("tools/list")
    result = endpoint(msg, **headers)[1]["result"]
    assert result["cacheScope"] == "private" and result["ttlMs"] == 0
    assert result["tools"][0]["annotations"] == {"readOnlyHint": True}
    msg, headers = modern("tools/call", name="echo", arguments={"number": 32})
    headers["HTTP_MCP_NAME"] = "=?base64?" + b64encode(b"echo").decode() + "?="
    msg["id"] = 0
    status, data = endpoint(msg, **headers)
    assert status == 200 and data["id"] == 0
    result = data["result"]
    assert result["structuredContent"] == json.loads(result["content"][0]["text"]) == {"number": 32}
    assert result["resultType"] == "complete" and not result["isError"]
    assert endpoint.history == [32]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("HTTP_MCP_METHOD", None),
        ("HTTP_MCP_NAME", None),
        ("HTTP_MCP_PROTOCOL_VERSION", None),
        ("HTTP_MCP_PROTOCOL_VERSION", LEGACY[0]),
        ("HTTP_MCP_METHOD", "tools/list"),
        ("HTTP_MCP_NAME", "not_echo"),
        ("HTTP_MCP_NAME", "=?base64?!!!?="),
    ],
)
def test_metadata_mismatch_never_runs_a_tool(endpoint, key, value):
    msg, headers = modern("tools/call", name="echo", arguments={"number": 7})
    if value is not None:
        headers[key] = value
    else:
        del headers[key]
    status, data = endpoint(msg, **headers)
    assert status == 400 and data["error"]["code"] == -32020
    assert not endpoint.history


def test_unsupported_revision_lists_supported_versions(endpoint):
    msg, headers = modern("tools/list")
    msg["params"]["_meta"][VERSION] = headers["HTTP_MCP_PROTOCOL_VERSION"] = "2099-02-03"
    status, response = endpoint(msg, **headers)
    assert status == 400 and response["error"]["code"] == -32022
    detail = response["error"]["data"]
    assert MODERN in detail["supported"] and detail["requested"] == "2099-02-03"


@pytest.mark.parametrize(
    "meta", [{}, {VERSION: MODERN}, {CAPS: {}}, {VERSION: MODERN, CAPS: []}, 5]
)
def test_modern_requests_require_metadata(endpoint, meta):
    msg, headers = modern("tools/call", name="echo", arguments={"number": 56})
    msg["params"]["_meta"] = meta
    status, response = endpoint(msg, **headers)
    assert status == 400 and response["error"]["code"] == -32602
    assert not endpoint.history


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b"\xff", -32700),
        (b"{", -32700),
        (b'{"id":NaN}', -32700),
        (b'{"id":1e999}', -32700),
        (b'{"id":1,"id":2}', -32700),
        (b"[{}]", -32600),
        (b"null", -32600),
        ({"method": "tools/list", "id": 4}, -32600),
        ({"jsonrpc": "2.0", "id": True, "method": "ping"}, -32600),
        ({"jsonrpc": "2.0", "id": None, "method": "ping"}, -32600),
        ({"jsonrpc": "2.0", "id": 1.1, "method": "ping"}, -32600),
        ({"jsonrpc": "2.0", "id": 4, "result": {}}, -32600),
        (
            {
                "jsonrpc": "2.0",
                "method": "tools/call",
                "params": {"name": "echo", "arguments": {"number": 5}},
            },
            -32600,
        ),
        ({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": []}, -32602),
    ],
)
def test_invalid_requests_do_not_execute(endpoint, raw, code):
    status, response = endpoint(raw)
    assert status == 400 and response["error"]["code"] == code
    assert not endpoint.history


def test_protocol_and_execution_errors_are_distinct(endpoint):
    status, data = endpoint(message("resources/list"))
    assert status == 200 and data["error"]["code"] == -32601
    msg, headers = modern("resources/list")
    status, data = endpoint(msg, **headers)
    assert status == 404 and data["error"]["code"] == -32601
    for params in [{}, {"name": "missing"}, {"name": "echo", "arguments": []}]:
        _, data = endpoint(message("tools/call", **params))
        assert data["error"]["code"] == -32602
    _, data = endpoint(message("tools/call", name="echo", arguments={"number": "secret-value"}))
    assert data["result"]["isError"] and "secret-value" not in str(data)
    assert not endpoint.history


def test_method_and_content_type():
    view = MCP("Tiny", auth=public).as_view()
    factory = RequestFactory()
    for verb in (factory.get, factory.delete):
        assert view(verb("/mcp")).status_code == 405
    assert view(factory.post("/mcp", b"{}", content_type="text/plain")).status_code == 415


@pytest.mark.django_db
def test_tool_error_rolls_back_writes_in_outer_transaction():
    from django.contrib.auth import get_user_model

    mcp = MCP("Example", auth=public)

    @mcp.tool
    def write():
        get_user_model().objects.create_user(username="temporary")
        raise ToolError("Could not complete operation.")

    request = RequestFactory().post(
        "/mcp", message("tools/call", name="write"), content_type="application/json"
    )
    response = mcp.as_view()(request)
    assert json.loads(response.content)["result"]["isError"]
    assert not get_user_model().objects.filter(username="temporary").exists()


def test_invalid_name_rejected():
    server = MCP("Names", auth=public)

    @server.tool(name="invalid name")
    def hello():
        return "hello"

    with pytest.raises(ImproperlyConfigured):
        server.validate()


def test_private_failure_does_not_leak_or_commit_invalid_output(caplog):
    mcp = MCP("Test", auth=public)

    @mcp.tool
    def broken():
        raise RuntimeError("secret-in-trace")

    @mcp.tool
    def non_finite():
        return {"value": float("inf")}

    for name in ("broken", "non_finite"):
        request = RequestFactory().post(
            "/mcp", message("tools/call", name=name), content_type="application/json"
        )
        response = mcp.as_view()(request)
        result = json.loads(response.content)["result"]
        assert result["isError"] and "structuredContent" not in result
        assert "secret-in-trace" not in str(result)
    assert "secret-in-trace" not in caplog.text


def test_legacy_metadata_and_modern_headers_cannot_disagree(endpoint):
    msg = message("tools/call", name="echo", arguments={"number": 1})
    status, error = endpoint(msg, HTTP_MCP_METHOD="tools/list", HTTP_MCP_PROTOCOL_VERSION=LEGACY[0])
    assert status == 400 and error["error"]["code"] == -32020
    assert not endpoint.history


def test_modern_call_works_before_discovery(endpoint):
    msg, headers = modern("tools/call", name="echo", arguments={"number": 42})
    status, response = endpoint(msg, **headers)
    assert status == 200
    assert response["result"]["structuredContent"] == {"number": 42}
    assert endpoint.history == [42]


def test_unknown_cursor_and_notification_id(endpoint):
    for msg in (message("tools/list", cursor="fake"), message("notifications/initialized")):
        status, error = endpoint(msg)
        assert status == 400 and error["id"] == "demo"
        assert error["error"]["code"] in {-32600, -32602}
