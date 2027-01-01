# Connect an MCP client with Django OAuth

Use `auth="oauth"` to let people sign in to your Django site, review a client's
permissions and disconnect it later. The optional integration runs [Django
OAuth Toolkit](https://django-oauth-toolkit.readthedocs.io/en/stable/) in the
same project and database. It serves one canonical MCP URL.

If you already run an authorization server, keep its configuration. For
clients that can supply your existing DRF credentials, see
[`auth="drf"`](../README.md). The bundled provider needs its own
`OAUTH2_PROVIDER` settings and `oauth2_provider` URL namespace.

## Set up a project with the CLI

**1. Install the OAuth extra** in your Django project's virtual environment.

```sh
python -m pip install "django-easymcp[oauth]"
```

This installs Django OAuth Toolkit and works with standalone Python functions.
For DRF views or DRF permission classes, use `[drf,oauth]` and include
`rest_framework` in `INSTALLED_APPS`. With that app enabled, OAuth uses
the DRF gateway and its configured throttles.

**2. Preview and apply the integration.** Run these commands beside
`manage.py`. Substitute the exact URL clients will use. For local development
you can use `http://127.0.0.1:8000/mcp`.

```sh
django-easymcp init --oauth --url https://shop.example/mcp --dry-run
django-easymcp init --oauth --url https://shop.example/mcp
```

The installer previews additions to the settings module, a new `mcp.py` next
to the project's URL configuration and the root `urlpatterns`. Press Enter at
the client host prompt to use pre-registered clients. Review the changes
before accepting. The command never runs migrations.

| Option | Effect |
| --- | --- |
| `--dry-run` | Print the additions without changing files. |
| `--yes`, `-y` | Apply without prompts. Without `--client-host`, clients need pre-registration. |
| `--client-host client.example` | Trust an exact client metadata host. Repeat for more hosts. |
| `--login project` or `--login builtin` | Use the project's login page or a bundled Django password form. |
| `--delegate-drf` | Append internal delegation to DRF's default authenticators. Requires `[drf,oauth]` and `rest_framework` in `INSTALLED_APPS`. |

Running the command again preserves the files, including your edits. Change
options in the generated files after installation. The installer declines
ambiguous projects, such as split settings, an existing `mcp.py` or a detected
OAuth configuration. See [manual setup](#manual-setup) for these projects.

**3. Register a tool.** In the generated `mcp.py`, add a function below the
`mcp = MCP(...)` line. No models or views are automatically exposed.

```python
from django_easymcp import MCPContext


@mcp.tool(read_only=True)
def my_account(ctx: MCPContext) -> str:
    """Return the signed-in account's username."""
    return ctx.user.get_username()
```

**4. Check the configuration and create the provider's tables.**

```sh
python manage.py check
python manage.py migrate
```

**5. Register a client** using one of the [options below](#register-clients).
Enter the MCP URL in the client, connect and approve the read permission.
Calling `my_account` should return the username you signed in with.

## Manual setup

Add the following to the project's settings module. Keep Django authentication,
sessions, and the app template loader enabled. Put `SessionMiddleware` before
`AuthenticationMiddleware`. The login page at `LOGIN_URL` must return to the
requested `next` URL after successful authentication.

```python
import os

from django_easymcp.oauth import oauth_settings

INSTALLED_APPS = [*INSTALLED_APPS, "django_easymcp", "oauth2_provider"]

EASYMCP = {
    "PUBLIC_URL": os.environ.get("MCP_PUBLIC_URL", "https://shop.example/mcp"),
    "LOGIN": "project",
    "NAME": "Shop",
}
OAUTH2_PROVIDER = oauth_settings(EASYMCP["PUBLIC_URL"])
```

Add the public hostname to `ALLOWED_HOSTS`. In `config/mcp.py`, create a server
and register your functions or views.

```python
from django_easymcp import MCP

mcp = MCP("Shop", auth="oauth")
```

In `config/urls.py`, import the server and prepend its routes to your existing
root URL patterns. Leave the existing application routes in place.

```python
from .mcp import mcp

urlpatterns = [*mcp.urlpatterns(), *urlpatterns]
```

Run `python manage.py check`, then `python manage.py migrate`. The checks
cover the public host, session and authentication middleware, login route,
templates, provider settings and shadowed endpoints.

### Choose a login flow

`LOGIN = "project"` is the default for existing projects. It preserves the
project's login flow, including SSO and MFA. The installer selects
`"builtin"` automatically only for a recognized, bare Django scaffold.

Choose `"builtin"` if you have Django users and a password authentication
backend but no browser login page. It mounts Django's `LoginView` at
`/oauth/login/` for OAuth and leaves the global `LOGIN_URL` unchanged. Use
the project login if password authentication alone would bypass a required
sign-in step.

### Customize the pages

Set `EASYMCP["NAME"]`, `EASYMCP["LOGO"]` (a trusted image URL) and
`EASYMCP["PRIMARY_COLOR"]` (for example `"#175E54"`). To change the layout,
override templates under `templates/django_easymcp/oauth/` in your project.
The package includes `base.html`, `login.html`, `authorize.html` and
`connected_apps.html`. Serve the packaged stylesheet through Django static
files, using `collectstatic` for deployments that require it.

Keep CSRF fields and all hidden form fields, including the signed `consent`
value. Show the client origin, account and requested permissions. The
consent template also displays `request.tenant` when set by your middleware.
Enforce tenant access in your application on every tool call.

## Register clients

### Pre-register a client

Use this option when the client accepts a configured client ID. Copy its
exact redirect URI, including the path, port and any trailing slash.

```sh
python manage.py mcp_register_client \
  --name "Personal assistant" \
  --redirect-uri https://assistant.example/oauth/callback
```

The command prints a generated `client_id`. Repeat `--redirect-uri` for more
exact callbacks or supply `--client-id` to set the ID. Public clients use
PKCE without a client secret. For a confidential server-side client, add
`--confidential` and securely store the printed secret. Keep secrets out
of logs and version control.

Use HTTPS callbacks. When the MCP server runs on loopback, the integration
also permits exact local callbacks such as `http://127.0.0.1:7030/callback`.
Wildcard callbacks and plain HTTP callbacks on public hosts are rejected.

### Trust client ID metadata documents (CIMD)

For a client that publishes an HTTPS metadata document, use
`--client-host assistant.example` during installation or set the hosts
explicitly in settings.

```python
OAUTH2_PROVIDER = oauth_settings(
    EASYMCP["PUBLIC_URL"],
    client_hosts=["assistant.example"],
)
```

Use the hostname serving the client ID document. Review who can publish
documents there. Django OAuth Toolkit fetches and validates the document.
The allowlist accepts bare hostnames without schemes, paths or wildcards.
CIMD is disabled when the list is empty.

The bundled server accepts public clients using authorization code with
PKCE. If the document lists `token_endpoint_auth_methods_supported`, that
list must include `none`. Clients can also advertise `private_key_jwt`
as a legacy preference and JWT bearer as an additional grant, as in
[ChatGPT's metadata](https://developers.openai.com/plugins/build/auth).
EasyMCP selects the public code flow and leaves JWT grants disabled.
Clients that require a signed assertion need a different provider.

### Restrict dynamic client registration (DCR)

Enable this option only for a client that can send an initial registration
token. Generate a strong random value, deliver it to the client securely,
and load it from a secret manager or environment variable.

```python
EASYMCP["DCR_TOKEN"] = os.environ["MCP_DCR_TOKEN"]
OAUTH2_PROVIDER = oauth_settings(EASYMCP["PUBLIC_URL"], dcr=True)
```

Registration requests to `/oauth/register/` require
`Authorization: Bearer <initial-registration-token>`. This credential is
only for registration. DCR is disabled by default. Clients that require
unrestricted dynamic registration need a different setup.

## Authorize DRF operations

The gateway accepts a bearer token for the exact MCP resource and an active
Django user. The read scope `mcp:read` covers GET operations and functions
marked `read_only=True`. Other operations require `mcp:write`. A client that
needs both must request both. The initial HTTP 401 challenge suggests read
access.

DRF views must explicitly accept the internally verified identity. Limit this
to selected views by appending the authenticator to their existing classes.

```python
from rest_framework.viewsets import ModelViewSet

from django_easymcp.authentication import DelegatedAuthentication


class OrderViewSet(ModelViewSet):
    authentication_classes = [
        *ModelViewSet.authentication_classes,
        DelegatedAuthentication,
    ]
    # Keep the project's existing permissions, serializer and queryset.
```

If the view already defines its own `authentication_classes`, append to that
list instead. Register only the intended actions, for example
`mcp.register(OrderViewSet, actions=["list", "retrieve"])`, once the router
and server are available in the URL module.

For project-wide opt-in, the CLI's `--delegate-drf` preserves existing
authenticators and appends `DelegatedAuthentication` to DRF's defaults.
Views with their own authentication classes still need explicit configuration.
The delegated authenticator accepts only internal requests created by the
library. The adapter does not forward the MCP bearer header to the API.
The original view still enforces its permissions, throttles and queryset.

## Verify and operate the provider

For `https://shop.example/mcp`, confirm the following endpoints from outside
the deployment. Use the exact public scheme, hostname, port and path, including
any trailing slash. When behind a proxy, ensure Django sees the public host
and HTTPS scheme. Only trust forwarded headers set by your own proxy.

| Endpoint | Expected result |
| --- | --- |
| `POST /mcp` without credentials | HTTP 401 with a Bearer challenge and a `resource_metadata` URL. |
| `GET /.well-known/oauth-protected-resource/mcp` | The public resource URL and its authorization server. |
| `GET /.well-known/oauth-authorization-server/oauth` | Issuer, endpoints, client capabilities and S256 support. |
| `GET /oauth/connections/` | Sign-in or a list of the current user's connected apps. |

Clients use the authorization code flow with PKCE S256. Send the exact
`PUBLIC_URL` as the `resource` parameter to `/oauth/authorize/` and to
`/oauth/token/` for exchanges and renewals. The signed consent form expires
after 10 minutes. Access tokens last 15 minutes. Refresh tokens rotate,
with reuse protection enabled. Clients can revoke a token at
`/oauth/revoke_token/`.

To disconnect an app, open `/oauth/connections/` and revoke its access.
This invalidates the current user's access tokens, refresh tokens and
pending codes for that client and resource. Other users keep their own
connections.

For production, use HTTPS, secure session and CSRF cookies, protect Django's
secret key, rate-limit sign-in and token endpoints, and run
`python manage.py check --deploy`. Verify the client flow against your own
login policy and tenant restrictions before enabling real data access.

See the [MCP authorization specification](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)
and the [example Django shop](../examples/shop/) for a working integration.
