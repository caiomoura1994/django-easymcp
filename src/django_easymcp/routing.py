"""Resolve only explicitly selected REST operations from the fully loaded URLconf."""

from __future__ import annotations

import inspect
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.core.exceptions import ImproperlyConfigured
from django.core.serializers.json import DjangoJSONEncoder
from django.urls import URLResolver, get_resolver
from django.urls.converters import IntConverter, UUIDConverter
from rest_framework import serializers
from rest_framework.schemas.openapi import AutoSchema
from rest_framework.views import APIView

from .core import RESERVED, Operation
from .drf import dispatch
from .drf_inputs import compile_validator

_VERBS = ("get", "post", "put", "patch", "delete")


@dataclass(frozen=True)
class Route:
    callback: Any
    name: str
    method: str
    action: str
    params: dict

    @property
    def authentication_classes(self):
        return self.callback.initkwargs.get(
            "authentication_classes", self.callback.cls.authentication_classes
        )


def routes(resolver=None, namespace="", params=None):
    for entry in (resolver or get_resolver()).url_patterns:
        pattern = entry.pattern
        keys = dict(params or {})
        for key in pattern.regex.groupindex:
            keys[key] = getattr(pattern, "converters", {}).get(key)
        if isinstance(entry, URLResolver):
            ns = namespace + (f"{entry.namespace}:" if entry.namespace else "")
            yield from routes(entry, ns, keys)
            continue
        callback = entry.callback
        if not inspect.isclass(getattr(callback, "cls", None)) or not issubclass(
            callback.cls, APIView
        ):
            continue
        # Ignore DefaultRouter's second, optional .<format> URL for the same view.
        if "format" in keys:
            continue
        for verb in _VERBS:
            if verb not in callback.cls.http_method_names:
                continue
            action = getattr(callback, "actions", {}).get(verb, verb)
            if hasattr(callback.cls, action):
                yield Route(
                    callback,
                    namespace + entry.name if entry.name else "",
                    verb.upper(),
                    action,
                    keys,
                )


def _schema_dict(serializer_cls, partial=False):
    if not inspect.isclass(serializer_cls) or not issubclass(
        serializer_cls, serializers.Serializer
    ):
        raise ImproperlyConfigured("Provide a DRF Serializer class for this operation.")
    schema = AutoSchema().map_serializer(serializer_cls(partial=partial))

    def json_number(value):
        # DjangoJSONEncoder stringifies Decimal, which breaks numeric constraints.
        if not isinstance(value, Decimal):
            return value
        if not value.is_finite():
            raise ImproperlyConfigured("Decimal schema values must be finite.")
        number = int(value) if value == value.to_integral() else float(value)
        if Decimal(str(number)) != value:
            raise ImproperlyConfigured("A decimal schema value would lose precision in JSON.")
        return number

    def clean(node):
        for key in ("minimum", "maximum", "multipleOf"):
            if key in node:
                node[key] = json_number(node[key])
        if node.get("type") == "number" and "enum" in node:
            node["enum"] = [json_number(value) for value in node["enum"]]
        if "properties" in node:
            props = {
                key: clean(child)
                for key, child in node["properties"].items()
                if not child.get("readOnly") and key.lower() not in RESERVED
            }
            required = node.get("required", [])
            if any(k not in props for k in required):
                raise ImproperlyConfigured(
                    "A required input is reserved. Use an explicit safe serializer."
                )
            node.update(properties=props, additionalProperties=False)
        if "items" in node:
            node["items"] = clean(node["items"])
        if node.pop("nullable", False):
            return {"anyOf": [node, {"type": "null"}]}
        return node

    # Convert lazy translated strings, UUIDs and dates before publishing.
    return json.loads(json.dumps(clean(schema), cls=DjangoJSONEncoder))


def _query_fields(view):
    fields = {}
    for backend in getattr(view, "filter_backends", ()):
        get_params = getattr(backend(), "get_schema_operation_parameters", None)
        if get_params:
            for item in get_params(view):
                if item.get("in") == "query":
                    fields[item["name"]] = item["schema"]
    for key in getattr(view, "filterset_fields", ()) or ():
        fields.setdefault(key, {"type": "string"})
    pagination = getattr(view, "pagination_class", None)
    if pagination:
        for item in pagination().get_schema_operation_parameters(view):
            fields[item["name"]] = item["schema"]
    return fields


def _inputs(reg, route):
    view = route.callback.cls(**route.callback.initkwargs)
    view.action = route.action
    view.request = None
    view.args = ()
    view.kwargs = {}
    props = {}
    required = []
    for key, converter in route.params.items():
        if isinstance(converter, IntConverter):
            props[key] = {"type": "integer", "minimum": 0}
        elif isinstance(converter, UUIDConverter):
            props[key] = {"type": "string", "format": "uuid"}
        else:
            props[key] = {"type": "string", "minLength": 1}
    required.extend(props)

    def extend(schema):
        overlap = props.keys() & schema["properties"].keys()
        if overlap:
            raise ImproperlyConfigured(f"Ambiguous inputs on {route.name}: {sorted(overlap)}")
        props.update(schema["properties"])
        required.extend(schema.get("required", ()))

    query = reg.query_serializer
    if route.method == "GET":
        query = query or reg.input_serializer
    if query:
        extend(_schema_dict(query))
    elif route.method == "GET" and route.callback.initkwargs.get("detail") is not True:
        extend({"properties": _query_fields(view)})
    query_keys = props.keys() - route.params.keys()
    if route.method in ("POST", "PUT", "PATCH"):
        cls = reg.input_serializer or getattr(view, "serializer_class", None)
        if cls:
            extend(_schema_dict(cls, partial=route.method == "PATCH"))
    if any(key.lower() in RESERVED for key in props):
        raise ImproperlyConfigured(f"{route.name}: do not expose credentials or actor identifiers.")
    schema = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema, query_keys


def bind(reg, available, mcp):
    target = reg.target
    if reg.action:
        matches = [r for r in available if r.callback.cls is target and r.action == reg.action]
    else:
        matches = [
            r
            for r in available
            if r.callback is target or getattr(r.callback.cls, r.action) is target
        ]
        if not matches and not hasattr(target, "cls"):
            return None
    if reg.method:
        matches = [r for r in matches if r.method == reg.method]
    if reg.route:
        matches = [r for r in matches if r.name == reg.route]
    if len(matches) != 1 or not matches[0].name:
        label = getattr(getattr(target, "cls", target), "__name__", "view")
        raise ImproperlyConfigured(
            f"{label}.{reg.action or ''}: expected one named DRF route, found {len(matches)}. "
            "Check the router or specify route= and method=."
        )
    route = matches[0]
    if reg.read_only and route.method != "GET":
        raise ImproperlyConfigured("Only GET routes can be advertised as read-only.")
    schema, query_keys = _inputs(reg, route)
    validate = compile_validator(schema, route.name)

    def invoke(request, arguments):
        validate(arguments)
        path = {key: arguments[key] for key in route.params}
        query = {k: v for k, v in arguments.items() if k in query_keys}
        body = {k: v for k, v in arguments.items() if k not in path and k not in query}
        return dispatch(request, route, path, query, body, mcp)

    if hasattr(route.callback, "actions"):
        base = (
            route.callback.initkwargs.get("basename")
            or route.callback.cls.__name__.removesuffix("ViewSet").lower()
        )
        default = f"{base}_{route.action}"
    elif route.callback is target:
        default = route.callback.cls.__name__
    else:
        default = route.name
    name = reg.name or re.sub(r"[^A-Za-z0-9_.-]", "_", default)
    handler = getattr(route.callback.cls, route.action)
    description = (
        reg.description
        or inspect.getdoc(handler)
        or (route.callback.cls.__doc__ if route.callback is target else None)
        or name.replace("_", " ").capitalize()
    )
    return Operation(
        name,
        description,
        schema,
        invoke,
        route.method == "GET" and reg.read_only is not False,
        (route.name, route.method),
    )
