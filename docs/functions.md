# Python functions

Turn a synchronous Python function into an MCP tool with `@mcp.tool`.
Django EasyMCP uses its type hints for the input schema and its docstring
for the description. The function stays callable from Python.

## Register a tool

Add `"django_easymcp"` to `INSTALLED_APPS`. In `config/mcp.py`, create a
server for a unit converter. This example uses only the base package.

```python
from typing import Literal

from django_easymcp import MCP, ToolError, public

mcp = MCP("Measurements", auth=public)


@mcp.tool(read_only=True)
def length(value: int, unit: Literal["cm", "m"] = "cm") -> dict:
    """Convert a non-negative length to centimeters."""
    if value < 0:
        raise ToolError("Choose a length of zero or more.")
    return {"centimeters": value * 100 if unit == "m" else value}
```

**Anyone can call every tool on a public server.** Keep private operations
on a separate authenticated server. The `read_only` flag describes the
operation to clients. It cannot prevent a function from changing data.

In `config/urls.py`, append the endpoint to your existing URL patterns.

```python
from django.urls import path

from .mcp import mcp

urlpatterns += [path("mcp", mcp.as_view())]
```

## Try a call

Run `python manage.py check` and start Django with `python manage.py runserver`.
In a second terminal, send a request to convert three meters.

```sh
curl -sS http://127.0.0.1:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2026-07-28' \
  -H 'Mcp-Method: tools/call' \
  -H 'Mcp-Name: length' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {
      "name": "length",
      "arguments": {"value": 3, "unit": "m"},
      "_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}
      }
    }
  }'
```

Look for `{"centimeters": 300}` in `result.structuredContent`. Omit `unit`
to use centimeters. Try `"value": "3"` to see a type error, or `"value": -1`
to see the message from `ToolError`.

## Reuse an existing function

Call `mcp.tool()` directly when the function already lives in a service
module. For example, register this second converter in `config/mcp.py`.

```python
def grams(kilograms: int) -> int:
    return kilograms * 1000


mcp.tool(
    grams,
    name="weight_in_grams",
    description="Convert whole kilograms to grams.",
    read_only=True,
)
```

An MCP client calls `weight_in_grams`. Existing Python callers still use
`grams(2)`. Register each tool once, before the first request or registry
validation. The registry freezes when compiled. Names must be unique and
contain 1 to 128 ASCII letters, digits, periods, underscores or hyphens.

## Validate inputs

Give every input a type hint and a name that Python can pass by keyword.
Positional-only arguments, `*args`, `**kwargs` and `async def` tools are
unsupported. Unknown arguments are rejected before the function runs.

| Annotation | Accepted input |
| --- | --- |
| `int`, `float`, `bool`, `str` | Matching JSON values. A float also accepts an integer. A boolean cannot stand in for an integer. |
| `Literal["cm", "m"]` | One of the listed values. |
| `list[int]`, `Sequence[int]` | An array of integers. |
| `dict[str, int]`, `Mapping[str, int]` | An object with string keys and integer values. |
| `Any` | Any JSON value, including nested arrays and objects. |

Use a union such as `int | None` to allow JSON `null`. The argument is
still required until you give it a default, such as `count: int | None = None`.

For dates, UUIDs, Pydantic models or constraints on `Annotated`, install
the optional `[pydantic]` extra. When a tool needs it, Pydantic v2 validates
the whole input signature in strict JSON mode.

```python
from datetime import date


@mcp.tool(read_only=True)
def weekday(day: date) -> str:
    """Return the weekday of an ISO calendar date."""
    return day.strftime("%A")
```

The client sends `{"day": "2026-01-02"}`. The function receives a Python
`date` and returns the weekday name in the server's locale.

## Use the authenticated account

Add the next example to a registry configured for [OAuth](oauth.md) or
[DRF authentication](drf.md). It uses the example shop's `Order` model.

```python
from orders.models import Order

from django_easymcp import MCPContext


@mcp.tool(read_only=True)
def open_orders(ctx: MCPContext) -> dict:
    """Count unshipped orders for your store."""
    orders = Order.objects.filter(store__owner=ctx.user, shipped=False)
    return {"count": orders.count()}
```

The server injects one `MCPContext` with `ctx.user` and the Django
`ctx.request`. Clients see no context parameter in the schema. Public
servers reject tools that request context. Names such as `user_id`,
`tenant_id`, `password` and `token` are reserved.

Filter records and enforce permissions in the function itself. Calling a
service directly bypasses any view that normally wraps it. With OAuth,
`read_only=True` requires `mcp:read`. Other functions require `mcp:write`.

For a project with its own authentication, pass a callable as `auth`.
It receives the Django request on every call. Verify the caller's credential,
set `request.user` and return `None` to continue. Return an HTTP response to
deny access. The endpoint is CSRF-exempt, so use an explicit credential
independent of browser cookies.

## Return results and errors

Return JSON-compatible values. Dictionaries produce both a text block
and `structuredContent`. Strings become plain text, other values become
JSON text, and `None` produces an empty content list.

Raise `ToolError` for a message the caller can act on. Its text is visible
to the client, so keep sensitive data out. Django `PermissionDenied` and
`Http404` become short, generic messages. Unexpected exceptions return
`Tool execution failed.` See [protocol error handling](protocol.md#error-handling)
for the distinction between tool failures and JSON-RPC errors.
