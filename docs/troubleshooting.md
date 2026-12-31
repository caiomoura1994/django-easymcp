# Troubleshooting

Run the Django checks in the same environment as the server. For a failed
request, capture the HTTP status, the JSON-RPC `error.code` if present and
the tool name. Remove credentials, cookies and private arguments before
sharing details.

```sh
python manage.py check
```

## Installation

**Django cannot import a module.** Check the active interpreter and the
installed package version.

```sh
python -c "import sys, django_easymcp as m; print(sys.executable, m.__file__)"
python -c "from importlib.metadata import version; print(version('django-easymcp'))"
```

| Missing module or feature | What to check |
| --- | --- |
| `django_easymcp` | Install the base package into this interpreter. Add `"django_easymcp"` to `INSTALLED_APPS` for system checks and management commands. |
| `rest_framework` | Install the `[drf]` extra. For DRF tools with OAuth, use `[drf,oauth]` and include `"rest_framework"` in `INSTALLED_APPS`. |
| `oauth2_provider` | Install `[oauth]` and complete the [OAuth setup](oauth.md). Functions with OAuth work independently of DRF. |
| Rich type annotations | Use `[pydantic]` for dates, UUIDs, constrained parameters or Pydantic models. |

**The OAuth installer declines the project.** Run the preview beside
`manage.py` with your actual endpoint URL.

```sh
python -m django_easymcp.cli init --oauth --url https://shop.example/mcp --dry-run
```

Split settings, dynamic configuration, a pre-existing `mcp.py` or
overlapping routes can require [manual setup](oauth.md#manual-setup).
If the installer reports that EasyMCP is already configured, edit the
generated files directly. The installer preserves existing changes.

## Registration errors

`django_easymcp.E001` reports a problem compiling a mounted registry.
Read the accompanying message to identify the failing tool.

| Message | Fix |
| --- | --- |
| `expected one named DRF route` | Give the route a name and include it in the URL configuration. For multiple matches use `@mcp.tool(route="orders:detail", method="GET")`. |
| `expected a typed parameter` | Annotate each function input. For a DRF view, put `@mcp.tool` above `@api_view` and check the route binding. |
| `reserved argument` | Remove identity and credential arguments. Derive the caller from [MCPContext](functions.md#use-the-authenticated-account). |
| `already registered` or `Duplicate DRF operation` | Use unique tool names. Expose each operation once through a decorator or `mcp.register()`. |
| `Ambiguous inputs` | Give path, query and body fields distinct names. Supply an explicit [serializer](drf.md#understand-the-input-schema) for custom fields. |

If a tool is missing, make sure Django imports its registration before the
registry freezes. Confirm the URL points to the same `MCP` instance that
registered the tool.

## HTTP responses

| Status | Next check |
| --- | --- |
| 401 | Send the credential expected by the gateway. For OAuth, inspect `WWW-Authenticate` and obtain a bearer token for this exact resource. Signing into the browser alone cannot authorize an MCP call. |
| 403 | If sent, `Origin` must match the request scheme and host, including the port. Check gateway permissions. Explicit DRF session authentication also requires a valid CSRF token on the MCP POST. |
| 404 | Check the mounted path and trailing slash. If the body contains JSON-RPC error `-32601`, check the method and protocol revision. |
| 405 | Use an HTTP POST to call the endpoint. Opening its URL in a browser sends a GET. |
| 415 | Send `Content-Type: application/json` and one UTF-8 JSON-RPC object per request. |

## Protocol errors

Compare the request with the [HTTP example](protocol.md#make-a-request).
For a tool call, keep the header values in sync with the JSON body.

| Code | Next check |
| --- | --- |
| `-32700` | Validate the JSON. Remove duplicate keys and non-finite numbers. |
| `-32600` | Use `"jsonrpc": "2.0"` and an integer or string `id` for requests. Omit the ID for notifications. Batch arrays are unsupported. |
| `-32020` | Match `Mcp-Method` to `method`, `Mcp-Name` to `params.name` on calls, and the version header to protocol metadata. |
| `-32022` | Choose a revision from the response's `error.data.supported` list. |
| `-32602` | Check that `params` and tool arguments are objects. For revision `2026-07-28`, include the version and client capabilities in `params._meta`. |

**Unknown tool** also uses `-32602`. Request `tools/list` with the same
credentials. Tool permissions or OAuth scopes can hide an operation.
Read and write scopes are independent.

## Tool failures

An HTTP 200 response with `result.isError: true` means the call reached
tool handling. Check the first text block in `result.content`.

| Message | Next check |
| --- | --- |
| `Invalid arguments` | Compare field names and JSON types with `inputSchema` from `tools/list`. Remove undeclared fields. |
| `The operation requires different authentication (403).` | The route must accept the same authenticator as the DRF gateway. For OAuth, enable [delegation](oauth.md#authorize-drf-operations) on the intended route. |
| `Not found (404).` | Check the object identifier and the queryset visible to this user. A tool listing cannot guarantee access to individual objects. |
| `Expected a JSON response.` | Return a non-streaming JSON response from the selected DRF operation, or use HTTP 204 for an empty success. |
| `Tool execution failed.` | Reproduce with synthetic inputs in a local test. Check for an unexpected exception or a result that cannot be serialized. |

## OAuth checks

The following codes use the `django_easymcp.` prefix. Correct the setting
and rerun `python manage.py check`.

| Code | Fix |
| --- | --- |
| `E101`, `E102` | Set `EASYMCP["PUBLIC_URL"]` to an HTTPS endpoint with a path and allow its hostname in `ALLOWED_HOSTS`. Local loopback development can use HTTP. |
| `E103`, `E104`, `E105` | Load session middleware before authentication middleware. Choose `project` with a working `LOGIN_URL`, or `builtin` where a Django password form is appropriate. |
| `E106`, `E107` | Enable app template loading for missing templates. Generate the provider configuration with `oauth_settings(EASYMCP["PUBLIC_URL"])`. |
| `E108`, `E109` | Review [client registration](oauth.md#register-clients). CIMD requires trusted hosts. Dynamic registration requires a restricted permission class and an initial token. |
| `E110` | Mount `mcp.urlpatterns()` at the root before catch-all routes. Verify the public [discovery URLs](oauth.md#verify-and-operate-the-provider). |

**Token exchange returns `invalid_target`.** Send the exact public MCP URL
as a single `resource` parameter on authorization, exchange and refresh.
Check the scheme, hostname, port, path and trailing slash.

**Consent expired.** Restart authorization. The signed form expires after
ten minutes. Custom templates must preserve the hidden fields, including
`consent` and the CSRF token.
