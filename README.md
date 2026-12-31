# Django EasyMCP

Expose a Python function or an existing Django REST Framework operation as a
[Model Context Protocol](https://modelcontextprotocol.io/) tool. Choose which
operations the client can discover. Keep authorization and data access in
your Django project.

```python
@mcp.tool
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_orders(request):
    """List the current customer's orders."""
    orders = Order.objects.filter(customer=request.user)
    return Response(OrderSerializer(orders, many=True).data)
```

**0.1.0 · Alpha** · Python 3.11+ · Django 5.2, 6.0 and 6.1 · [MIT](LICENSE)

[Run the demo](#try-the-shop) · [DRF guide](docs/drf.md) ·
[OAuth setup](docs/oauth.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md)

## Try the shop

Use a fresh virtual environment. From the repository root, install the
package and start the [example project](examples/shop/).

```sh
python -m pip install ".[oauth]"
python examples/shop/manage.py demo
```

Open [127.0.0.1:8000](http://127.0.0.1:8000/). Choose **Connect store**
and sign in with one of the two accounts printed in the terminal. Approve
read access and run `orders_list`. Sign out and switch accounts to see a
different store. Check **Also allow creating orders** to try a write.

![The example shop calls orders_list through an authorized MCP client](docs/images/explorer.png)

## Connect an existing API

**1. Install the DRF extra.** This checkout is the installation source for
the alpha. Run pip in your Django project's environment.

```sh
python -m pip install "/path/to/django-easymcp[drf]"
```

**2. Add the app** for Django's startup checks. Keep your current DRF
settings and authentication classes.

```python
# config/settings.py
INSTALLED_APPS += ["django_easymcp"]
```

**3. Create one registry** for your project.

```python
# config/mcp.py
from django_easymcp import MCP

mcp = MCP("Shop", auth="drf")
```

**4. Select tools.** Put `@mcp.tool` above an existing `@api_view`, on
an `APIView` method or above a ViewSet's `@action`. For an existing router,
select actions by name in the URL module. Choose one registration method per
operation.

```python
# config/urls.py — keep your existing API and router URLs
from django.urls import path

from orders.views import OrderViewSet

from .mcp import mcp

mcp.register(OrderViewSet, actions=["list", "retrieve"])
urlpatterns += [path("mcp", mcp.as_view())]
```

**5. Run `python manage.py check`** and connect a client to `/mcp` using
the same credentials as the API. The client must support the appropriate
request headers. For example, a private client might use DRF's
`Authorization: Token …` or a configured JWT authenticator.

The gateway requires an authenticated user, even when a view allows anonymous
requests. Each tool call runs the selected local route through Django and
DRF, including its HTTP verb, middleware, authentication, permissions,
throttling, filters and serializer. The model supplies arguments such as
`pk`. The server supplies the identity.

See [routing and permissions](docs/drf.md) for ambiguous routes, custom
actions, optional serializers and security boundaries.

## Register functions

Use the same registry in `config/mcp.py`. A direct registration preserves
the original callable. Declare typed arguments and return JSON-compatible
values. Mark safe read operations explicitly.

```python
from orders.services import stock

from django_easymcp import MCPContext

mcp.tool(stock, read_only=True)


@mcp.tool(read_only=True)
def my_account(ctx: MCPContext) -> dict:
    """Return the connected account's username."""
    return {"username": ctx.user.get_username()}
```

Type hints produce the input schema. A function's docstring becomes the
tool description. The injected context is absent from the schema. A function
must enforce its own business rules. Permissions from a view that happens to
call the same function do not transfer to the function.

For a server with no DRF dependency, install the base package with
`python -m pip install /path/to/django-easymcp`. Pass an authentication
callable to `MCP`, or use `from django_easymcp import public` and
`auth=public` for deliberately anonymous, standalone functions. Public
tools cannot request `MCPContext`. See the [standalone example](tests/smoke_base.py).

## Add an interactive OAuth login

Install the OAuth extra in a project without an existing OAuth provider.
From the directory containing `manage.py`, preview the installation and
apply it. Use your actual MCP URL.

```sh
python -m pip install "/path/to/django-easymcp[oauth]"
django-easymcp init --oauth --url https://shop.example/mcp --dry-run
django-easymcp init --oauth --url https://shop.example/mcp
python manage.py check
python manage.py migrate
```

The installer creates `mcp.py` with `auth="oauth"` and adds the provider
settings, metadata and routes. It leaves all tools unregistered. Choose a
[client registration method](docs/oauth.md#register-clients) and add your
tools. For DRF delegation, append `DelegatedAuthentication` on the selected
views or pass `--delegate-drf` during setup to opt in across DRF defaults.

The bundled provider uses your Django accounts, a consent screen, PKCE S256
and revocable connections. Keep your existing sign-in flow for SSO or MFA.
An optional password form is available to projects without a browser login.
The [OAuth guide](docs/oauth.md) covers manual setup and customization.

## Scope of this release

- Synchronous functions and JSON DRF operations over stateless HTTP POST.
  The transport uses [django-mcpz](https://pypi.org/project/django-mcpz/).
- Only explicitly registered tools are callable. There is no automatic
  model export, admin interface, background worker or separate MCP service.
- One bundled OAuth resource per Django project, backed by
  [Django OAuth Toolkit](https://django-oauth-toolkit.readthedocs.io/).
  An existing authorization server needs a separate integration.
- No file uploads, streaming view responses or automatic retries. Design
  write operations for duplicate requests and review the
  [deployment checklist](SECURITY.md) before using real data.
