# Quickstart

Turn a Python function or a Django REST Framework view into a tool that MCP clients can discover and call.

## Install the package

From a [local checkout](installation.md) of Django EasyMCP, run this command in your Django project's virtual environment.

```sh
python -m pip install .
```

## Register a tool

Create `mcp.py` next to your project's `urls.py`. The type hints define the inputs and the docstring describes the tool to clients.

```python config/mcp.py
from django_easymcp import MCP, public

mcp = MCP("My project", auth=public)


@mcp.tool(read_only=True)
def add(a: int, b: int) -> int:
    """Add two integers."""
    return a + b
```

This example uses `auth=public` for a calculator. Anyone can call it. Use [DRF authentication](drf.md#choose-credentials) or [OAuth](oauth.md) before exposing private data.

## Mount the endpoint

Add `"django_easymcp"` to `INSTALLED_APPS` in your project's settings. Append this code after the existing URL patterns.

```python config/urls.py
from django.urls import path
from .mcp import mcp

urlpatterns += [path("mcp", mcp.as_view())]
```

Run the checks and start the development server beside `manage.py`.

```sh
python manage.py check
python manage.py runserver
```

## Call the tool

Connect a Streamable HTTP client to `http://127.0.0.1:8000/mcp` or run this request in another terminal. It uses the November 2025 protocol revision for a compact example.

```sh
curl -sS http://127.0.0.1:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'MCP-Protocol-Version: 2025-11-25' \
  -d '{
    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
    "params": {"name": "add", "arguments": {"a": 2, "b": 3}}
  }'
```

The first text block contains `5`. The complete response looks like this.

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "isError": false,
    "content": [{"type": "text", "text": "5"}]
  }
}
```

## Next steps

- [Register an existing function](functions.md#reuse-an-existing-function) without changing its source.
- [Choose an authentication mode](installation.md#choose-authentication) for your project.
- [Inspect a modern MCP request](protocol.md#make-a-request) with protocol metadata.
