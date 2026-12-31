# Quickstart

Turn a Python function or a Django REST Framework view into a tool that MCP clients can discover and call.

## Install the package

Run this from a [local checkout](installation.md) in the virtual environment of your existing DRF project. This example uses DRF's default Basic authentication on localhost.

```sh
python -m pip install ".[drf]"
```

## Create a registry

Include `"django_easymcp"` and `"rest_framework"` in `INSTALLED_APPS`. Create a registry next to the project's root URL configuration.

```python config/mcp.py
from django_easymcp import MCP

mcp = MCP("Accounts", auth="drf")
```

## Register a view

Place `@mcp.tool` above `@api_view`. The API keeps its own authentication, permissions and response handling.

```python accounts/views.py
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from config.mcp import mcp


@mcp.tool
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def profile(request):
    """Get the signed-in user's username."""
    return Response({"name": request.user.get_username()})
```

## Mount the endpoint

Keep the view's existing named route. Add the profile route shown here only if you are creating it for this example. Adjust the module names for your project.

```python config/urls.py
from django.urls import path
from accounts.views import profile
from .mcp import mcp

urlpatterns += [
    path("profile/", profile, name="profile"),
    path("mcp", mcp.as_view()),
]
```

From the directory containing `manage.py`, run Django's checks and start the development server.

```sh
python manage.py check
python manage.py runserver
```

## Call the tool

Replace `alice` with a local test account. In a second terminal, let curl prompt for the password. For a project using JWT or API tokens, use its [existing credentials](drf.md#choose-credentials) instead of `-u`.

```sh
curl -sS -u alice http://127.0.0.1:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'MCP-Protocol-Version: 2025-11-25' \
  -d '{
    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
    "params": {"name": "profile", "arguments": {}}
  }'
```

Look for the account name in `result.structuredContent.name`. A call without credentials should fail. Learn how to [register selected ViewSet actions](drf.md#select-inherited-actions-without-editing-the-viewset) or [delegate access with OAuth](oauth.md#authorize-drf-operations).
