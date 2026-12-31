# Little Shop

Run a real OAuth client and MCP server in one local Django project. The
browser handles the authorization code exchange with PKCE and uses the MCP
HTTP endpoint to list and invoke tools. You need no API keys or AI account.

![Local example showing a sample stock tool and its result](../../docs/images/shop.png)

## Start locally

The demo lives in the source distribution. In an empty directory with a fresh virtual environment, install the package and extract the matching example.

```sh
python -m pip install "django-easymcp[drf,oauth]==0.1.0"
python -m pip download --no-deps --no-binary django-easymcp django-easymcp==0.1.0
python -m tarfile -e django_easymcp-0.1.0.tar.gz .
python django_easymcp-0.1.0/examples/shop/manage.py demo
```

If you already have the library source, run these commands from its root instead.

```sh
python -m pip install ".[drf,oauth]"
python examples/shop/manage.py demo
```

The command migrates SQLite, seeds the shop, rotates the two demonstration
passwords and runs Django on loopback without the auto-reloader. The
terminal prints credentials for local use only. It preserves existing orders.
Stop it with Ctrl+C.

## Try two accounts

1. Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Use that exact
   host so the OAuth callback matches the registered address.
2. Connect as `alice` (Juniper). Approve read access. Run `orders_list`
   and note the order ID. Try `stock` with `mug`, `tea` or `tray`.
3. Choose **Sign out**. Select **Also allow creating orders**. Connect as
   `bob` (Willow). Looking up Alice's ID with `orders_retrieve` returns 404.
4. Run `orders_create` with a unique reference such as `next-1`. Repeat
   it to see duplicate protection. The store is chosen by the API.
5. Open **Connected apps** to revoke the grant. Signing out alone ends the
   Django session. Revocation also invalidates the application's tokens.

The explorer keeps access tokens in memory. Reloading the page starts a new
connection. The shop is a demonstration, with synthetic data, debug settings
and a development secret. Keep it on loopback.

## Connect a separate MCP client

| Endpoint | Authentication |
| --- | --- |
| `http://127.0.0.1:8000/mcp` | OAuth. Register the client's exact callback using [these instructions](../../docs/oauth.md#pre-register-a-client). |
| `http://127.0.0.1:8000/private/mcp` | Configure a private client to send `Authorization: Token <value>` using the printed DRF token. |

You can also inspect the tool list with curl. Set `SHOP_TOKEN` to a local
DRF token in the shell first.

```sh
curl -sS http://127.0.0.1:8000/private/mcp \
  -H "Authorization: Token $SHOP_TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2026-07-28' \
  -H 'Mcp-Method: tools/list' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/list",
    "params": {
      "_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}
      }
    }
  }'
```

The two servers share the same tools. See [function registration](shop/mcp.py),
[view decorators](orders/views.py), [router registration](shop/urls.py)
and the [browser client](orders/static/shop.js).

For a different port, set `MCP_PUBLIC_URL` to the matching loopback URL
ending in `/mcp`, then run `migrate`, `seed_demo --reset-passwords` and
`runserver` individually with `python examples/shop/manage.py`.
