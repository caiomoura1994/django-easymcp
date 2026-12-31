"""Compile Python tool arguments to a JSON schema and strict input checks."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from types import NoneType, UnionType
from typing import Any, Literal, Union, get_args, get_origin

from django.core.exceptions import ImproperlyConfigured

from .errors import ToolError

_INVALID = object()
_SCALARS = {str: "string", bool: "boolean", int: "integer", float: "number", NoneType: "null"}


class _NeedsPydantic(Exception):
    """An annotation needs a richer validator than the native JSON types."""


def _is_number(value):
    # JSON numbers include integers, but Python's bool is also a subclass of int.
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _is_json(value):
    if isinstance(value, list):
        return all(_is_json(item) for item in value)
    if isinstance(value, dict):
        return all(isinstance(k, str) and _is_json(v) for k, v in value.items())
    return type(value) in (str, bool, NoneType) or _is_number(value)


def _as_float(value):
    if not _is_number(value):
        return _INVALID
    try:
        return float(value)
    except OverflowError:
        return _INVALID


def _collection(kind, parse_item):
    def parse(value):
        if not isinstance(value, kind):
            return _INVALID
        items = enumerate(value) if kind is list else value.items()
        result = value
        for key, item in items:
            if kind is dict and not isinstance(key, str):
                return _INVALID
            parsed = parse_item(item)
            if parsed is _INVALID:
                return _INVALID
            # Keep an exact match distinguishable from a numeric conversion in a union.
            if parsed is not item:
                if result is value:
                    result = value.copy()
                result[key] = parsed
        return result

    return parse


def _compile(annotation) -> tuple[dict, Callable[[Any], Any]]:
    """Compile a schema and parser. Parsers return the typed value or _INVALID."""
    if annotation is Any:
        return {}, lambda v: v if _is_json(v) else _INVALID
    if annotation is None:
        annotation = NoneType
    if annotation is float:
        return {"type": "number"}, _as_float
    if isinstance(annotation, type) and annotation in _SCALARS:
        return {"type": _SCALARS[annotation]}, lambda v: v if type(v) is annotation else _INVALID

    origin, args = get_origin(annotation), get_args(annotation)
    if origin is Literal:
        if not args or not all(type(item) in _SCALARS and _is_json(item) for item in args):
            raise _NeedsPydantic
        options = {"enum": list(args)}
        if len({type(item) for item in args}) == 1:
            options["type"] = _SCALARS[type(args[0])]

        def parse_literal(value):
            if any(type(value) is type(item) and value == item for item in args):
                return value
            return _INVALID

        return options, parse_literal

    if origin in (Union, UnionType):
        branches = [_compile(arg) for arg in args]

        def parse_union(value):
            # Prefer a matching int, Literal or Any even when float is listed first.
            fallback = _INVALID
            for _, parse in branches:
                result = parse(value)
                if result is value:
                    return value
                if fallback is _INVALID:
                    fallback = result
            return fallback

        return {"anyOf": [schema for schema, _ in branches]}, parse_union

    if (origin or annotation) in (list, Sequence):
        if len(args) > 1:
            raise ImproperlyConfigured("Expected a single item type in the array annotation.")
        item, parse = _compile(args[0] if args else Any)
        return {"type": "array", "items": item}, _collection(list, parse)

    if (origin or annotation) in (dict, Mapping) and (not args or args[0] is str):
        if args and len(args) != 2:
            raise ImproperlyConfigured("Expected a key and value type in the mapping annotation.")
        item, parse = _compile(args[1] if args else Any)
        return {"type": "object", "additionalProperties": item}, _collection(dict, parse)

    raise _NeedsPydantic


def compile_inputs(name: str, fields: dict) -> tuple[dict, Callable[[dict], dict]]:
    """Compile named arguments. Ellipsis denotes a required parameter."""
    properties, parsers, defaults = {}, {}, {}
    required = []
    for key, (annotation, default) in fields.items():
        try:
            properties[key], parsers[key] = _compile(annotation)
        except _NeedsPydantic:
            return _pydantic_inputs(name, fields, key)
        if default is ...:
            required.append(key)
        else:
            if not _is_json(default):
                return _pydantic_inputs(name, fields, key)
            parsed = parsers[key](default)
            if parsed is _INVALID:
                raise ImproperlyConfigured(f"{name}: invalid default for {key!r}.")
            defaults[key] = deepcopy(parsed)
            properties[key]["default"] = deepcopy(parsed)

    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = required

    def validate(arguments):
        if not isinstance(arguments, dict) or arguments.keys() - parsers.keys():
            raise ToolError("Invalid arguments. Expected an object with only declared fields.")
        # One invocation must not mutate another's defaults or the advertised schema.
        result = deepcopy(defaults)
        for key, parse in parsers.items():
            if key not in arguments:
                if key not in defaults:
                    raise ToolError(f"Missing required argument {key!r}.")
                continue
            result[key] = parse(arguments[key])
            if result[key] is _INVALID:
                raise ToolError(f"Invalid value for {key!r}.")
        return result

    return schema, validate


def _pydantic_inputs(name, fields, key):
    """Load the optional extra only for signatures using richer Python types."""
    try:
        from pydantic import ConfigDict, PydanticUserError, create_model
    except ImportError:
        raise ImproperlyConfigured(
            f"{name}: install django-easymcp[pydantic] for the annotation or default of {key!r}."
        ) from None

    try:
        model = create_model(
            f"{name}Input",
            __config__=ConfigDict(extra="forbid", allow_inf_nan=False, validate_default=True),
            **fields,
        )
        schema = model.model_json_schema()
    except (PydanticUserError, TypeError, ValueError) as exc:
        raise ImproperlyConfigured(f"{name}: cannot build the tool's input schema.") from exc

    def validate(arguments):
        try:
            value = model.model_validate_json(json.dumps(arguments, allow_nan=False), strict=True)
        except (TypeError, ValueError):
            # Validators may echo client-supplied values, including in field paths.
            raise ToolError("Invalid arguments. Check the tool's input schema.") from None
        return {key: getattr(value, key) for key in fields}

    return schema, validate
