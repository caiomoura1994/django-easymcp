"""Registration is side-effect free until Django has loaded the complete URLconf."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cached_property
from importlib.util import find_spec
from typing import Any, get_type_hints

from django.apps import apps
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.http import Http404, HttpRequest, HttpResponseBase, HttpResponseForbidden
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt

from .errors import ToolError
from .protocol.server import Server
from .schemas import compile_inputs

RESERVED = {
    "request",
    "self",
    "cls",
    "user",
    "api_key",
    "client_secret",
    "cookie",
    "ctx",
    "authorization",
    "access_token",
    "refresh_token",
    "password",
    "user_id",
    "tenant_id",
    "actor_id",
    "company_id",
    "auth",
    "token",
}


def public(request: HttpRequest) -> None:
    """Allow anonymous access to a server of standalone, context-free tools."""
    return None


@dataclass(frozen=True, slots=True)
class MCPContext:
    """Server-injected context. Never accepted as a tool argument."""

    user: Any
    request: HttpRequest


@dataclass(frozen=True)
class Registration:
    target: Callable
    name: str | None = None
    description: str | None = None
    method: str | None = None
    route: str | None = None
    action: str | None = None
    permission_classes: tuple = ()
    input_serializer: type | None = None
    query_serializer: type | None = None
    read_only: bool | None = None


@dataclass(frozen=True)
class Operation:
    name: str
    description: str
    schema: dict
    invoke: Callable
    read_only: bool
    route_key: tuple | None = None


def _function(reg: Registration, *, anonymous=False) -> Operation:
    func = reg.target
    if any((reg.method, reg.route, reg.input_serializer, reg.query_serializer, reg.action)):
        raise ImproperlyConfigured(f"No matching DRF route for {func!r}.")
    if inspect.isclass(func) or inspect.iscoroutinefunction(func):
        raise ImproperlyConfigured("Register a synchronous function or a routed DRF method.")
    name = reg.name or func.__name__
    hints = get_type_hints(func, include_extras=True)
    fields = {}
    context = None
    for key, param in inspect.signature(func).parameters.items():
        if param.kind not in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY):
            raise ImproperlyConfigured(f"{name}: {key} must be a named argument.")
        if key not in hints or key in ("request", "self", "cls"):
            raise ImproperlyConfigured(
                f"{name}: expected a typed parameter for {key!r}. "
                "Place @mcp.tool above @api_view and bind DRF methods to a URL."
            )
        if hints[key] is MCPContext:
            if anonymous:
                raise ImproperlyConfigured("MCPContext requires an authenticated server.")
            if context is not None:
                raise ImproperlyConfigured(f"{name}: use only one MCPContext.")
            context = key
        else:
            if key.lower() in RESERVED or key.startswith("_"):
                raise ImproperlyConfigured(f"{name}: reserved argument {key!r}.")
            fields[key] = (hints[key], ... if param.default is param.empty else param.default)
    schema, validate = compile_inputs(name, fields)

    def invoke(request, arguments):
        args = validate(arguments)
        if context:
            args[context] = MCPContext(getattr(request, "user", None), request)
        try:
            return func(**args)
        except PermissionDenied:
            raise ToolError("Permission denied.") from None
        except Http404:
            raise ToolError("Not found.") from None

    return Operation(
        name,
        reg.description or inspect.getdoc(func) or name.replace("_", " "),
        schema,
        invoke,
        bool(reg.read_only),
    )


class MCP:
    """Explicitly register tools, then mount the server in the project's URLconf."""

    def __init__(
        self,
        name: str,
        *,
        auth: str | Callable,
        version: str = "0.1.0",
        permission_classes: Sequence[type] = (),
        authentication_classes: Sequence[type] | None = None,
        forward_headers: Sequence[str] = (),
        instructions: str | None = None,
    ):
        if not (auth in ("drf", "oauth") or callable(auth)):
            raise ImproperlyConfigured("Choose auth='drf', auth='oauth' or a Django auth callable.")
        if auth in ("drf", "oauth"):
            module = "rest_framework" if auth == "drf" else "oauth2_provider"
            if find_spec(module) is None:
                raise ImproperlyConfigured(f"Install django-easymcp[{auth}] for auth={auth!r}.")
        if authentication_classes is not None and auth != "drf":
            raise ImproperlyConfigured("authentication_classes requires auth='drf'.")
        if permission_classes and callable(auth):
            raise ImproperlyConfigured("DRF permissions require auth='drf' or auth='oauth'.")
        self.name = name
        self.auth = auth
        self.version = version
        self.instructions = instructions
        self.permission_classes = tuple(permission_classes)
        self.authentication_classes = authentication_classes
        self.forward_headers = tuple(forward_headers)
        self._registrations: list[Registration] = []

    def _add(self, reg):
        if "_server" in self.__dict__:
            raise ImproperlyConfigured("Register tools in your URLconf before the server is used.")
        if any(
            r.target is reg.target
            and (r.method, r.action, r.route) == (reg.method, reg.action, reg.route)
            for r in self._registrations
        ):
            raise ImproperlyConfigured(
                f"Already registered: {reg.target.__name__} {reg.action or ''}"
            )
        self._registrations.append(reg)

    def tool(
        self,
        func=None,
        *,
        name=None,
        description=None,
        method=None,
        route=None,
        input_serializer=None,
        query_serializer=None,
        permission_classes=(),
        read_only=None,
    ):
        """Works both as @mcp.tool and mcp.tool(existing_function)."""

        if read_only is not None and not isinstance(read_only, bool):
            raise ImproperlyConfigured("read_only must be True, False or None.")

        def add(target):
            self._add(
                Registration(
                    target=target,
                    name=name,
                    description=description,
                    method=method.upper() if method else None,
                    route=route,
                    input_serializer=input_serializer,
                    query_serializer=query_serializer,
                    permission_classes=tuple(permission_classes),
                    read_only=read_only,
                )
            )
            return target

        return add(func) if func is not None else add

    def register(self, viewset, *, actions: Sequence[str], basename: str | None = None):
        """Bind a strict allowlist of router actions, including inherited ones."""
        if (
            not isinstance(actions, (tuple, list))
            or not actions
            or any(not isinstance(a, str) or not a or a.startswith("_") for a in actions)
        ):
            raise ImproperlyConfigured("Supply a nonempty list of ViewSet actions.")
        for action in actions:
            self._add(
                Registration(
                    target=viewset, action=action, name=f"{basename}_{action}" if basename else None
                )
            )

    def _allowed(self, reg, operation):
        def allowed(request):
            if self.auth == "oauth":
                scope = "mcp:read" if operation.read_only else "mcp:write"
                if not request.auth.allow_scopes([scope]):
                    return False
            if reg.permission_classes:
                drf_request = request.easymcp_request
                return all(
                    p().has_permission(drf_request, drf_request.parser_context["view"])
                    for p in reg.permission_classes
                )
            return True

        return allowed

    @cached_property
    def _uses_drf(self):
        # An unrelated package in the environment must not change OAuth behavior.
        return self.auth == "drf" or (self.auth == "oauth" and apps.is_installed("rest_framework"))

    @cached_property
    def _server(self):
        server = Server(self.name, self.version, self.instructions)
        route_keys = set()
        registrations = tuple(self._registrations)
        if self._uses_drf:
            from .routing import bind, routes

            available = list(routes())
        elif self.auth == "oauth" and (self.permission_classes or self.forward_headers):
            raise ImproperlyConfigured(
                "For DRF options with OAuth, install django-easymcp[drf,oauth] "
                "and add 'rest_framework' to INSTALLED_APPS."
            )
        for reg in registrations:
            if self._uses_drf:
                op = bind(reg, available, self) or _function(reg)
            else:
                if reg.permission_classes or hasattr(reg.target, "cls"):
                    raise ImproperlyConfigured(
                        "DRF operations require auth='drf' or auth='oauth' with "
                        "'rest_framework' in INSTALLED_APPS."
                    )
                op = _function(reg, anonymous=self.auth is public)
            if op.route_key is not None:
                if op.route_key in route_keys:
                    raise ImproperlyConfigured(f"Duplicate DRF operation: {op.route_key}")
                route_keys.add(op.route_key)
            server.add(op, self._allowed(reg, op))
        return server

    def validate(self) -> None:
        """Compile the registry without exposing a view that bypasses authentication."""
        _ = self._server

    def as_view(self):
        if callable(self.auth):

            def endpoint(request):
                response = self.auth(request)
                if response is None:
                    return self._server(request)
                if isinstance(response, HttpResponseBase):
                    return response
                raise ImproperlyConfigured("An auth callable must return None or an HTTP response.")
        elif self._uses_drf:
            from .drf import gateway

            endpoint = gateway(self)
        else:
            from .oauth.authentication import gateway

            endpoint = gateway(self)

        @csrf_exempt
        @never_cache
        def view(request, *args, **kwargs):
            # Validate Host even without CommonMiddleware or an Origin header.
            origin = request.headers.get("Origin")
            host = request.get_host()
            if origin is not None and origin != f"{request.scheme}://{host}":
                return HttpResponseForbidden()
            return endpoint(request)

        view.login_required = False
        view.easymcp = self
        view.easymcp_authenticators = getattr(endpoint, "authenticators", ())
        return view

    def urlpatterns(self):
        if self.auth != "oauth":
            raise ImproperlyConfigured("Use path('mcp', mcp.as_view()) for non-OAuth modes.")
        from .oauth import urlpatterns

        return urlpatterns(self.as_view())
