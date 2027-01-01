# Django EasyMCP

Expose a Python function or an existing Django REST Framework operation as a
[Model Context Protocol](https://modelcontextprotocol.io/) tool. Choose which
operations the client can discover. Keep authorization and data access in
your Django project.

```sh
python -m pip install django-easymcp
```

For an existing DRF endpoint, install the `drf` extra and add `@mcp.tool`
above `@api_view`. See the [DRF quickstart](https://caiomoura1994.github.io/django-easymcp/quickstart-drf.html)
for the registry and URL configuration.

```python
@mcp.tool
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_orders(request):
    """List the current customer's orders."""
    orders = Order.objects.filter(customer=request.user)
    return Response(OrderSerializer(orders, many=True).data)
```

**0.1.0 · Alpha** · Python 3.11+ · Django 4.2 through 6.1 · MIT license

[Documentation](https://caiomoura1994.github.io/django-easymcp/) ·
[PyPI](https://pypi.org/project/django-easymcp/) ·
[Contributing](https://github.com/caiomoura1994/django-easymcp/blob/main/CONTRIBUTING.md) ·
[Example shop](https://caiomoura1994.github.io/django-easymcp/shop.html) ·
[DRF guide](https://caiomoura1994.github.io/django-easymcp/drf.html) ·
[OAuth setup](https://caiomoura1994.github.io/django-easymcp/oauth.html) ·
[Security](https://caiomoura1994.github.io/django-easymcp/security.html)

## Installation options

The base package depends only on Django. It implements the
[MCP HTTP protocol](https://caiomoura1994.github.io/django-easymcp/protocol.html)
directly. The official Python SDK is used in interoperability tests.

| Install in your project's environment | What it enables |
| --- | --- |
| `python -m pip install django-easymcp` | Standalone functions with typed JSON inputs |
| `python -m pip install "django-easymcp[drf]"` | Existing DRF operations, permissions and credentials |
| `python -m pip install "django-easymcp[oauth]"` | Django sign-in, consent and revocation for standalone functions |
| `python -m pip install "django-easymcp[drf,oauth]"` | OAuth for DRF operations and standalone functions |
| `python -m pip install "django-easymcp[pydantic]"` | Richer type annotations and Pydantic models |

Combine extras when needed, for example `"django-easymcp[oauth,pydantic]"`. On an
existing project, install with the project's constraints or lock file so
your Django version stays pinned.

CI covers Django 5.2, 6.0 and 6.1. It also exercises **experimental legacy
compatibility** with Django 4.2, 5.0 and 5.1 on Python 3.11. Those three
series have [ended upstream security support](https://www.djangoproject.com/download/).
Use a maintained Django release for production.

## Try the shop

The [example shop](https://caiomoura1994.github.io/django-easymcp/shop.html)
ships in the source distribution. In an empty directory with a fresh virtual
environment, install the package with both integrations and unpack the matching demo.

```sh
python -m pip install "django-easymcp[drf,oauth]==0.1.0"
python -m pip download --no-deps --no-binary django-easymcp django-easymcp==0.1.0
python -m tarfile -e django_easymcp-0.1.0.tar.gz .
python django_easymcp-0.1.0/examples/shop/manage.py demo
```

Open `http://127.0.0.1:8000/` locally. Choose **Connect store**
and sign in with one of the two accounts printed in the terminal. Approve
read access and run `orders_list`. Sign out and switch accounts to see a
different store. Check **Also allow creating orders** to try a write.

![Django EasyMCP example shop](https://caiomoura1994.github.io/django-easymcp/assets/shop.png)

## Connect an existing API

**1. Install the DRF extra** in your Django project's environment.

```sh
python -m pip install "django-easymcp[drf]"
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

See [routing and permissions](https://caiomoura1994.github.io/django-easymcp/drf.html) for ambiguous routes, custom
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
`python -m pip install django-easymcp`. Pass an authentication
callable to `MCP`, or use `from django_easymcp import public` and
`auth=public` for deliberately anonymous, standalone functions. Public
tools cannot request `MCPContext`. See the [standalone example](https://caiomoura1994.github.io/django-easymcp/functions.html).

### Supported function inputs

Native validation supports JSON scalars, `list[T]`, `dict[str, T]`,
`Sequence[T]`, `Mapping[str, T]`, `Literal`, optional types, unions,
JSON defaults and `Any` for JSON values. Extra arguments are rejected.
Booleans do not pass as integers. For example, this tool works with just
Django installed.

```python
from typing import Literal

from django_easymcp import MCP, public

mcp = MCP("Measures", auth=public)


@mcp.tool(read_only=True)
def length(value: int, unit: Literal["cm", "m"] = "cm") -> int:
    """Convert a length into centimeters."""
    return value * 100 if unit == "m" else value
```

For dates, UUIDs, Pydantic models or constrained `Annotated` parameters,
install the `pydantic` extra. In these cases Pydantic v2 validates the whole
signature. Django's system check points to the missing extra when needed.

## Add an interactive OAuth login

Install the OAuth extra in a project without an existing OAuth provider.
From the directory containing `manage.py`, preview the installation and
apply it. Use your actual MCP URL.

```sh
python -m pip install "django-easymcp[oauth]"
django-easymcp init --oauth --url https://shop.example/mcp --dry-run
django-easymcp init --oauth --url https://shop.example/mcp
python manage.py check
python manage.py migrate
```

The installer creates `mcp.py` with `auth="oauth"` and adds the provider
settings, metadata and routes. It leaves all tools unregistered. Choose a
[client registration method](https://caiomoura1994.github.io/django-easymcp/oauth.html#register-clients) and add your
tools. For DRF delegation, install `[drf,oauth]`, include `rest_framework`
in `INSTALLED_APPS` and append `DelegatedAuthentication` on the selected
views or pass `--delegate-drf` during setup to opt in across DRF defaults.

The bundled provider uses your Django accounts, a consent screen, PKCE S256
and revocable connections. Keep your existing sign-in flow for SSO or MFA.
An optional password form is available to projects without a browser login.
The [OAuth guide](https://caiomoura1994.github.io/django-easymcp/oauth.html) covers manual setup and customization.

## Scope of this release

- Synchronous functions and JSON DRF operations over stateless HTTP POST.
  See [supported protocol revisions and an HTTP example](https://caiomoura1994.github.io/django-easymcp/protocol.html).
- Only explicitly registered tools are callable. There is no automatic
  model export, admin interface, background worker or separate MCP service.
- One bundled OAuth resource per Django project, backed by
  [Django OAuth Toolkit](https://django-oauth-toolkit.readthedocs.io/).
  An existing authorization server needs a separate integration.
- No file uploads, streaming view responses or automatic retries. Design
  write operations for duplicate requests and review the
  [deployment checklist](https://caiomoura1994.github.io/django-easymcp/security.html#before-enabling-tools) before using real data.

## Contributing

The [GitHub repository](https://github.com/caiomoura1994/django-easymcp) contains
the library, the example shop and the documentation. To suggest a change,
[open an issue](https://github.com/caiomoura1994/django-easymcp/issues) or
follow the [contributing guide](https://github.com/caiomoura1994/django-easymcp/blob/main/CONTRIBUTING.md)
to run the tests and submit a pull request. Each manual page has an **Edit
this page on GitHub** link for corrections.

[Report security issues privately](https://github.com/caiomoura1994/django-easymcp/security/advisories/new).
