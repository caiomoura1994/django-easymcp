"""Validate the subset of JSON Schema emitted by DRF's AutoSchema.

The real view still runs its own serializers, including custom validators.
Compiling these checks must never run a serializer's application code on input.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, localcontext
from operator import ge, gt, le, lt
from types import NoneType

from django.core.exceptions import ImproperlyConfigured

from .errors import ToolError
from .schemas import _is_json, _is_number

_TYPES = {
    "string": str,
    "boolean": bool,
    "integer": int,
    "null": NoneType,
    "object": dict,
    "array": list,
}
_BOUNDS = {"minimum": ge, "maximum": le, "exclusiveMinimum": gt, "exclusiveMaximum": lt}
_LENGTHS = {"minLength", "maxLength", "minItems", "maxItems"}
_SUPPORTED = {
    *_LENGTHS,
    *_BOUNDS,
    "type",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "anyOf",
    "enum",
    "pattern",
    "multipleOf",
    # OpenAPI annotations. The target view handles UUIDs, dates, emails, etc.
    "format",
    "title",
    "description",
    "default",
    "example",
    "examples",
    "readOnly",
    "writeOnly",
}


def compile_validator(schema, location):
    """Reject unsupported constraints when binding a route, before advertising it."""

    def invalid(key):
        raise ImproperlyConfigured(
            f"{location}: invalid or unsupported DRF schema keyword {key!r}. "
            "Use an explicit serializer for this operation."
        )

    if not isinstance(schema, dict):
        invalid("schema")
    for key in schema.keys() - _SUPPORTED:
        invalid(key)
    kind = schema.get("type")
    if "type" in schema and kind not in (*_TYPES, "number"):
        invalid("type")
    for key in _LENGTHS & schema.keys():
        if type(schema[key]) is not int or schema[key] < 0:
            invalid(key)
    for key in (*_BOUNDS, "multipleOf"):
        if key in schema and not _is_number(schema[key]):
            invalid(key)
    if "multipleOf" in schema and schema["multipleOf"] <= 0:
        invalid("multipleOf")
    for key in ("anyOf", "enum"):
        if key in schema and (not isinstance(schema[key], list) or not schema[key]):
            invalid(key)
    choices = schema.get("enum", ())
    if any(not _is_json(v) or isinstance(v, (list, dict)) for v in choices):
        invalid("enum")

    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        invalid("properties")
    required = schema.get("required", [])
    if not isinstance(required, list) or not all(isinstance(k, str) for k in required):
        invalid("required")
    extra = schema.get("additionalProperties", True)
    if not isinstance(extra, bool):
        invalid("additionalProperties")
    fields = {k: compile_validator(s, f"{location}.{k}") for k, s in properties.items()}
    item = compile_validator(schema["items"], f"{location}[]") if "items" in schema else None
    branches = [compile_validator(s, location) for s in schema.get("anyOf", ())]
    pattern = None
    if "pattern" in schema:
        try:
            # DRF converts Python's end-of-string anchor to OpenAPI's spelling.
            pattern = re.compile(schema["pattern"].replace(r"\z", r"\Z"))
        except (AttributeError, TypeError, re.error, OverflowError):
            invalid("pattern")
    bounds = {k: Decimal(str(schema[k])) for k in _BOUNDS if k in schema}
    multiple = Decimal(str(schema["multipleOf"])) if "multipleOf" in schema else None
    if multiple:
        # Decimal's default precision can be smaller than the field's max_digits.
        precision = (
            max((n.adjusted() for n in bounds.values()), default=0) - multiple.adjusted() + 1
        )

    def validate(value, path=""):
        def fail(rule):
            raise ToolError(f"Invalid arguments at {path or 'input'} ({rule}).")

        if kind == "number":
            if not _is_number(value):
                fail("type")
        elif kind and type(value) is not _TYPES[kind]:
            fail("type")
        if choices and not any(
            value == v and (type(value) is type(v) or (_is_number(value) and _is_number(v)))
            for v in choices
        ):
            fail("enum")
        if branches:
            for branch in branches:
                try:
                    branch(value, path)
                    break
                except ToolError:
                    continue
            else:
                fail("anyOf")

        if isinstance(value, dict):
            if any(k not in value for k in required):
                fail("required")
            if not extra and value.keys() - fields.keys():
                fail("additionalProperties")
            for key, check in fields.items():
                if key in value:
                    check(value[key], f"{path}.{key}" if path else key)
        if isinstance(value, (list, str)):
            suffix = "Items" if isinstance(value, list) else "Length"
            if len(value) < schema.get("min" + suffix, 0):
                fail("min" + suffix)
            if len(value) > schema.get("max" + suffix, len(value)):
                fail("max" + suffix)
        if item and isinstance(value, list):
            for index, entry in enumerate(value):
                item(entry, f"{path}.{index}")
        if isinstance(value, str) and pattern and not pattern.search(value):
            fail("pattern")

        # DRF emits numeric constraints even for string-encoded DecimalFields.
        if _is_number(value) or (isinstance(value, str) and schema.get("format") == "decimal"):
            try:
                number = Decimal(str(value))
                if not number.is_finite():
                    fail("decimal")
                for key, limit in bounds.items():
                    if not _BOUNDS[key](number, limit):
                        fail(key)
                if multiple:
                    with localcontext() as context:
                        context.prec = max(context.prec, precision)
                        if number % multiple:
                            fail("multipleOf")
            except InvalidOperation:
                fail("decimal")

    return validate
