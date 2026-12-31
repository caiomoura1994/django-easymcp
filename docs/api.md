# Python API

Import the registry, context, public access policy and tool exception from
the package root. Each `MCP` instance owns its own tools and access policy.

```python
from django_easymcp import MCP, MCPContext, ToolError, public
```

## MCP

```text
MCP(name, *, auth, version="0.1.0", permission_classes=(),
    authentication_classes=None, forward_headers=(), instructions=None)
```

`name` and `auth` are required. All parameters after `name` are keyword-only.
Clients receive the server's `name` and `version` as metadata. Set
`instructions` to a short description of how to use the server. The MCP
protocol revision is negotiated separately.

| `auth` value | Behavior | Extra |
| --- | --- | --- |
| `public` | Anonymous access to context-free [functions](functions.md). | Base package |
| A callable | Receives a Django request. Set `request.user` and return `None` on success, or return an HTTP response to stop. | Base package |
| `"drf"` | Authenticate through the project's [DRF gateway](drf.md#choose-credentials). | `[drf]` |
| `"oauth"` | Verify a bearer token issued for this [OAuth resource](oauth.md). | `[oauth]` for functions, `[drf,oauth]` for DRF operations |

### DRF options

For OAuth with DRF, include `rest_framework` in `INSTALLED_APPS`. The
gateway requires an authenticated user before checking additional permissions.

| Keyword | Behavior |
| --- | --- |
| `permission_classes` | Sequence of DRF permission classes checked on every gateway request. |
| `authentication_classes` | Only for `auth="drf"`. Defaults to the project's authenticators excluding session authentication. Pass classes explicitly to override the selection. |
| `forward_headers` | Extra header names forwarded to internal DRF requests, such as `("X-Branch",)`. Use `X-` names with letters, digits and hyphens. The `X-Forwarded-`, `X-Original-` and `X-Rewrite-` prefixes are rejected. |

## MCP.tool

```text
mcp.tool(func=None, *, name=None, description=None, method=None,
         route=None, input_serializer=None, query_serializer=None,
         permission_classes=(), read_only=None)
```

Use `@mcp.tool`, `@mcp.tool(...)` or `mcp.tool(existing_function, ...)`.
Registration returns the original callable. With no `func`, the method
returns a decorator.

| Keyword | Behavior |
| --- | --- |
| `name` | Override the inferred name. Use a unique name of 1–128 ASCII letters, digits, underscores, hyphens or periods. |
| `description` | Override the description inferred from the handler's documentation or tool name. |
| `permission_classes` | DRF permissions checked against the outer MCP request for both listing and calling this tool. The target view still checks its own permissions. |
| `read_only` | Defaults to true for DRF GET and false for other operations, including standalone functions. Set `True` only for side-effect-free functions or GET routes. |

With OAuth, read-only tools require `mcp:read`. All other tools require
`mcp:write`. A client using both kinds needs both scopes.

### DRF routing

| Keyword | Behavior |
| --- | --- |
| `method` | Select one HTTP method from GET, POST, PUT, PATCH or DELETE. |
| `route` | Match a named Django URL, including its namespace, such as `"orders:detail"`. |
| `input_serializer` | Serializer class for the POST, PUT or PATCH body. On GET, supplies the query schema when `query_serializer` is absent. |
| `query_serializer` | Serializer class for query parameters. Replaces inferred filter and pagination fields. |

Path, query and body inputs share a single argument object. See
[DRF input schemas](drf.md#understand-the-input-schema) for inference rules.

## MCP.register

```python
mcp.register(OrderViewSet, actions=["list", "retrieve"], basename="orders")
```

`mcp.register(viewset, *, actions, basename=None)` selects actions from a
ViewSet class already bound to a router. Pass a nonempty list or tuple of
action names, including inherited actions. The method returns `None`.

`basename` overrides the tool name prefix. The example registers
`orders_list` and `orders_retrieve`. Without it, the prefix comes from the
router's basename or the lowercased class name with the `ViewSet` suffix
removed. Each action must match exactly one named route.

## URLs and validation

| Method | Return value and use |
| --- | --- |
| `mcp.as_view()` | A Django view. Mount with `path("mcp", mcp.as_view())` for DRF, public or custom authentication. |
| `mcp.urlpatterns()` | A list of URL patterns for `auth="oauth"`. Include at the root to serve the configured MCP path, discovery documents and OAuth routes. |
| `mcp.validate()` | Compiles and freezes the registry. Returns `None` on success. Invalid registrations raise `ImproperlyConfigured`. |

Finish registration before validation or first use. With `django_easymcp` in
`INSTALLED_APPS`, `python manage.py check` validates mounted registries.

## Context and errors

| Symbol | Contract |
| --- | --- |
| `MCPContext` | A frozen object injected into one annotated function parameter. `ctx.user` is the identity supplied by the authentication layer. `ctx.request` is the outer Django request. |
| `public` | Pass the callable itself as `auth=public`. Every registered tool is available anonymously. |
| `ToolError(message)` | Raise inside a tool to return a result with `isError: true`. Clients see the message, so exclude private data. |

## OAuth helpers

```python
from django_easymcp.oauth import oauth_settings

OAUTH2_PROVIDER = oauth_settings(EASYMCP["PUBLIC_URL"])
```

`oauth_settings(url, *, client_hosts=(), dcr=False)` returns the provider
configuration for a dedicated authorization server. The URL includes the
MCP path. `client_hosts` accepts a list of exact hostnames for client ID
metadata documents. `dcr=True` enables restricted dynamic registration and
requires `EASYMCP["DCR_TOKEN"]`. See [client registration](oauth.md#register-clients).

For [delegated DRF access](oauth.md#authorize-drf-operations), add
`django_easymcp.authentication.DelegatedAuthentication` to the target
view's authenticators. It accepts the verified identity only on internal
requests created by Django EasyMCP.
