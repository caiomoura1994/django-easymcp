# MCP over Django HTTP

Django EasyMCP implements the tools portion of MCP in Python and Django.
A Django view handles each HTTP POST. The server keeps a registry of tools
in the process and authenticates every request independently. There are
no protocol sessions to share between workers.

## Protocol revisions

| Client | Server behavior |
| --- | --- |
| `2026-07-28` | Per-request metadata, `server/discover`, `tools/list` and `tools/call`. |
| `2025-11-25`, `2025-06-18`, `2025-03-26` | `initialize`, `notifications/initialized`, `ping` and the same tool methods. |

The server uses the JSON response option of
[Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http).
It accepts one UTF-8 JSON-RPC message per POST. Notifications return 202
with no body. Missing version headers are accepted for clients from March
2025. Modern metadata cannot be downgraded by removing a header.

The advertised server capability is `tools`. The endpoint does not
provide SSE streams, stdio, prompts, resources, subscriptions, batch
requests, parameter header mirroring or server-initiated interactions.
It returns the entire visible tool list in one response. Discovery and
listing are private with a zero cache lifetime because permissions can change.

## Make a request

This example uses the [local shop](../examples/shop/) and its private DRF
endpoint. Set `SHOP_TOKEN` to the token for one of the local accounts.

```sh
curl -sS http://127.0.0.1:8000/private/mcp \
  -H "Authorization: Token $SHOP_TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2026-07-28' \
  -H 'Mcp-Method: tools/call' \
  -H 'Mcp-Name: stock' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {
      "name": "stock",
      "arguments": {"sku": "mug"},
      "_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}
      }
    }
  }'
```

The first text block contains the stock count. Object responses also include
`structuredContent`. Non-string results are JSON-encoded, and a function
returning `None` produces an empty content list.

## Error handling

- HTTP authentication and origin checks run before dispatch. A request with
  conflicting metadata or a missing required header cannot execute a tool.
- Unknown names and tools hidden by the current scope or tool permission
  produce the same JSON-RPC error. A tool listed moments ago can become
  unavailable before the call.
- Invalid tool arguments, a view denial or a deliberate `ToolError` produce
  a result with `isError: true`. An unexpected tool exception produces a
  generic failure. Keep `ToolError` text safe to disclose.
- When Django already has an open transaction, a failed tool rolls back
  its savepoint. With autocommit, use explicit transactions in your service
  for multi-step writes. Protect against duplicate requests independently.

See [the MCP tools specification](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
and the [legacy initialization flow](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle).

## Implementation guide

| Location | Responsibility |
| --- | --- |
| [core.py](../src/django_easymcp/core.py) | Registration, injected context and access policy |
| [schemas.py](../src/django_easymcp/schemas.py) | Python input schemas and validation |
| [protocol/](../src/django_easymcp/protocol/) | JSON-RPC parsing, HTTP metadata, version handling and tool execution |
| [routing.py](../src/django_easymcp/routing.py) and [drf.py](../src/django_easymcp/drf.py) | Existing DRF operation selection and internal dispatch |
| [oauth/](../src/django_easymcp/oauth/) | Optional Django OAuth Toolkit integration |
