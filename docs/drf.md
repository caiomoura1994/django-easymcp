# Use an existing Django REST Framework API

Create a registry in a module that does not import your views. Mount
`path("mcp", mcp.as_view())` in the root URL configuration. This guide uses
the [private DRF setup](../README.md#connect-an-existing-api). The same
registration patterns work with [OAuth delegation](oauth.md#authorize-drf-operations).

## Register one operation

For a function-based view, place `@mcp.tool` above `@api_view`. If several
routes or methods point at a function, identify just one. The route is the
Django URL **name**, including its namespace when applicable.

```python
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from config.mcp import mcp


@mcp.tool(method="GET", route="accounts:me")
@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def me(request):
    if request.method == "PATCH":
        return update_profile(request)
    return Response({"username": request.user.get_username()})
```

In an `APIView`, decorate the method. Declare a query serializer for
parameters the router cannot infer. For a route such as
`path("orders/<int:pk>/", Delivery.as_view(), name="delivery")`, the
tool accepts an integer `pk` and an optional string `language`.

```python
from rest_framework import serializers
from rest_framework.views import APIView


class DeliveryQuery(serializers.Serializer):
    language = serializers.ChoiceField(choices=["en", "pt"], required=False)


class Delivery(APIView):
    @mcp.tool(query_serializer=DeliveryQuery)
    def get(self, request, pk):
        """Find the delivery estimate for one of your orders."""
        order = get_object_or_404(Order, customer=request.user, pk=pk)
        return Response(estimate(order, request.query_params.get("language", "en")))
```

In a ViewSet, mark a method such as `list` or `retrieve`, or put the
decorator above `@action`. DRF's router remains responsible for the
method, URL and action-specific settings.

```python
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.viewsets import ReadOnlyModelViewSet


class ReportViewSet(ReadOnlyModelViewSet):
    # Existing queryset and serializer omitted.

    @mcp.tool(name="monthly_report", permission_classes=[IsAdminUser])
    @action(detail=False, methods=["get"], permission_classes=[IsAdminUser])
    def monthly(self, request):
        return Response(report_for(request.user))
```

Here the tool permission hides the tool from non-staff clients. The action
permission protects the original HTTP route on every call.

## Select inherited actions without editing the ViewSet

Register the class already bound to your router. Do this once in the URL
module after importing the server and the views.

```python
router.register("orders", OrderViewSet, basename="orders")
mcp.register(OrderViewSet, actions=["list", "retrieve", "create"])
```

The tool names are `orders_list`, `orders_retrieve` and `orders_create`.
Pass `basename="shop"` to `mcp.register` to change the tool name prefix.
Unselected methods such as `destroy` remain unavailable, even if the model
guesses the name. Do not also decorate the same operations. Use an explicit
decorator with `route=` and `method=` to disambiguate a repeated URL binding.

## Understand the input schema

| Input | Generation |
| --- | --- |
| URL captures | Named parameters are required. `<int:pk>` becomes an integer. Regex captures, including the default router's `pk`, are strings. |
| GET query | Inferred from filter backends, `filterset_fields` and pagination on collection routes. Use `query_serializer=` for custom query parameters. |
| POST, PUT, PATCH | Writable fields from a static `serializer_class` or the explicit `input_serializer=`. Use an explicit serializer for a dynamic `get_serializer_class()` or a plain APIView with a request body. |
| Additional arguments | Rejected. Client identity and credential names are reserved. Read-only serializer fields are omitted. |

An explicit query serializer replaces inferred query parameters. For GET,
`input_serializer=` is also accepted as a query schema. URL, query and
body fields share a flat namespace. Avoid colliding names. Keep query
parameters simple enough for form encoding.

The schema describes permitted arguments and the gateway checks JSON types.
Your view remains responsible for application validation, including custom
serializer validators. A declared input schema cannot make a field safe for
mass assignment. Set ownership on the server and filter every list queryset
by the current user's access. See the [shop implementation](../examples/shop/orders/views.py).

## Choose credentials

`auth="drf"` requires an authenticated user and takes the project's default
DRF authentication classes, excluding session classes. Configure an explicit
subset or require an extra gateway permission when appropriate.

```python
from django_easymcp import MCP
from rest_framework.authentication import TokenAuthentication

mcp = MCP(
    "Staff tools",
    auth="drf",
    authentication_classes=[TokenAuthentication],
    permission_classes=[IsAdminUser],
)
```

- A private client sends the API's normal authorization header. The selected
  route must accept the same authenticator class. With Simple JWT, check
  both `ISSUER` and `AUDIENCE` on your project. `manage.py check` reports
  `django_easymcp.W001` when either setting is missing.
- To allow same-origin browser sessions, explicitly include DRF's
  `SessionAuthentication` in `authentication_classes`. Send the session
  cookie and a valid CSRF header on every MCP POST, including calls to GET
  operations. Avoid enabling cookies for third-party clients.
- For a trusted project header such as `X-Branch`, use
  `forward_headers=["X-Branch"]`. The value comes from the HTTP caller.
  Check membership server-side. A header alone cannot prove tenant access.
- OAuth uses the [internal delegation authenticator](oauth.md#authorize-drf-operations).
  A route that requires a different credential is denied. The adapter does
  not pass the MCP bearer token in the downstream Authorization header.

## What happens on a call

1. The gateway validates the origin when present, authenticates the HTTP
   request and checks gateway permissions.
2. The registry checks the tool name, consent scope and any extra tool
   permission. Tool permission classes receive the **outer** DRF POST
   request. A tool listing cannot predict object permissions or guarantee a
   later call will succeed.
3. The adapter checks the arguments and reverses a named Django route. It
   sends an in-process WSGI request through the project's middleware,
   checking the resolved callback, route name and HTTP method.
4. The API authenticates the same user, checks permissions and throttles,
   and runs the original handler. Standard DRF behavior applies, including
   the need to explicitly check object permissions in custom views.
5. The result is the JSON response or a short error such as
   `Not found (404).` Redirects are never followed. A 204 response becomes
   `{"status": 204}`.

Use `python manage.py check` after changing registration or routing. The
registry is compiled once. Dynamic tenant-specific URL configurations,
custom authentication pipelines that bypass DRF's request lifecycle, file
uploads and streaming responses are outside this release's scope.
