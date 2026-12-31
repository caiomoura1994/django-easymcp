"""Input schemas must behave consistently with or without the optional extra."""

import json
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Annotated, Any, Literal
from unittest.mock import patch

import pytest
from django.core.exceptions import ImproperlyConfigured

from django_easymcp.errors import ToolError
from django_easymcp.schemas import compile_inputs


def test_native_fields_without_pydantic():
    fields = {
        "sku": (str, ...),
        "quantity": (int, 1),
        "unit": (Literal["box", "item"], "item"),
        "discount": (float | None, None),
        "gift": (bool, False),
        "items": (list[dict[str, int]], ...),
    }
    with patch.dict("sys.modules", {"pydantic": None}):
        schema, validate = compile_inputs("order", fields)
        assert schema["additionalProperties"] is False
        assert schema["required"] == ["sku", "items"]
        props = schema["properties"]
        assert props["quantity"] == {"type": "integer", "default": 1}
        assert props["unit"]["enum"] == ["box", "item"]
        assert props["discount"]["anyOf"] == [{"type": "number"}, {"type": "null"}]
        assert props["items"]["items"]["additionalProperties"] == {"type": "integer"}
        assert schema["type"] == "object"
        assert props["sku"] == {"type": "string"}
        assert props["gift"] == {"type": "boolean", "default": False}
        order = {"sku": "mug", "items": [{"blue": 3}]}
        assert validate(order) == {
            **order,
            "unit": "item",
            "quantity": 1,
            "discount": None,
            "gift": False,
        }


@pytest.mark.parametrize(
    ("hint", "valid", "invalid"),
    [
        (int, 1, True),
        (int, 0, "0"),
        (int, 2, 2.0),
        (bool, True, 1),
        (float, 0, True),
        (float, 1.2, float("inf")),
        (float, 1.2, float("nan")),
        (str, "", 1),
        (str | None, None, 0),
        (int | str, 0, False),
        (Literal[1], 1, True),
        (Literal[True, "on"], "on", 1),
        (Sequence[int], [1], ["1"]),
        (list[dict[str, int]], [{"key": 1}], [{"key": True}]),
        (Mapping[str, list[int | None]], {"x": [1, None]}, {"x": [1, False]}),
        (dict[str, int], {"x": 1}, {1: 1}),
        (list, ["test", 1], {}),
        (dict, {"x": True}, []),
        (Any, {"x": [1, "test"]}, [float("nan")]),
    ],
)
def test_strict_validation(hint, valid, invalid):
    schema, validate = compile_inputs("check", {"x": (hint, ...)})
    assert schema["required"] == ["x"] and "x" in schema["properties"]
    assert json.loads(json.dumps(schema, allow_nan=False)) == schema
    assert validate({"x": valid}) == {"x": valid}
    with pytest.raises(ToolError):
        validate({"x": invalid})


def test_defaults_are_private_to_each_call():
    schema, validate = compile_inputs("items", {"items": (list[dict[str, int]], [{"x": 1}])})
    validate({})["items"][0]["x"] = 3
    assert validate({}) == {"items": [{"x": 1}]}
    assert schema["properties"]["items"]["default"] == [{"x": 1}]
    with pytest.raises(ImproperlyConfigured, match="invalid default"):
        compile_inputs("items", {"limit": (int, False)})


def test_unknown_missing_and_sensitive_arguments_are_not_echoed():
    _, validate = compile_inputs("quote", {"count": (int, ...)})
    for args in ({}, [], {"top-secret": 1, "count": 2}, {"count": "top-secret"}):
        with pytest.raises(ToolError) as exc:
            validate(args)
        assert "top-secret" not in str(exc.value)
    schema, validate = compile_inputs("health", {})
    assert "required" not in schema
    assert validate({}) == {}
    with pytest.raises(ToolError):
        validate({"extra": True})


def test_optional_dependency_error_at_registration():
    with patch.dict("sys.modules", {"pydantic": None}):
        with pytest.raises(ImproperlyConfigured, match=r"django-easymcp\[pydantic\]"):
            compile_inputs("plan", {"dates": (list[date], ...)})


def test_pydantic_fallback_preserves_rich_types():
    pydantic = pytest.importorskip("pydantic", minversion="2")
    fields = {"day": (date, ...), "count": (Annotated[int, pydantic.Field(ge=1)], 1)}
    schema, validate = compile_inputs("plan", fields)
    assert schema["properties"]["day"]["format"] == "date"
    assert schema["properties"]["count"]["minimum"] == 1
    json.dumps(schema)
    args = {"day": "2026-01-02"}
    assert validate(args) == {"day": date(2026, 1, 2), "count": 1}
    for extra in ({"count": 0}, {"count": "1"}, {"extra": True}, {"day": "top-secret"}):
        with pytest.raises(ToolError) as exc:
            validate(args | extra)
        assert "top-secret" not in str(exc.value)


def test_pydantic_models_keep_their_types_and_definitions():
    pydantic = pytest.importorskip("pydantic", minversion="2")

    class Item(pydantic.BaseModel):
        sku: str

    schema, validate = compile_inputs("order", {"items": (list[Item], ...)})
    payload = {"items": [{"sku": "mug"}]}
    assert schema["properties"]["items"]["items"] == {"$ref": "#/$defs/Item"}
    assert schema["$defs"]["Item"]["properties"]["sku"]["type"] == "string"
    item = validate(payload)["items"][0]
    assert isinstance(item, Item) and item.sku == "mug"
    with pytest.raises(ToolError):
        validate({"items": [{"sku": 4}]})


def test_unsuitable_annotations_fail_before_calling_the_tool():
    class Opaque:
        pass

    for hint in (list[int, str], dict[str], Opaque):
        with pytest.raises(ImproperlyConfigured):
            compile_inputs("unsupported", {"value": (hint, ...)})


def test_integer_json_numbers_are_widened_only_for_float_fields():
    _, validate = compile_inputs(
        "prices",
        {
            "price": (float, ...),
            "weight": (float, 1),
            "metrics": (list[dict[str, float | None]], ...),
        },
    )
    data = {"price": 3, "metrics": [{"size": 2, "weight": None}]}
    result = validate(data)
    assert result["price"].hex() == (3.0).hex()
    assert type(result["weight"]) is float
    assert type(result["metrics"][0]["size"]) is float
    assert result["metrics"][0]["weight"] is None
    assert type(data["metrics"][0]["size"]) is int


def test_unions_prefer_exact_types_to_numeric_conversion():
    big = 2**54 + 1
    for hint in (int | float, float | int, float | Any, float | Literal[big]):
        _, validate = compile_inputs("numbers", {"x": (hint, ...)})
        result = validate({"x": big})["x"]
        assert type(result) is int and result == big
        assert type(validate({"x": 1.0})["x"]) is float

    _, validate = compile_inputs("numbers", {"x": (list[float] | list[int], ...)})
    assert type(validate({"x": [big]})["x"][0]) is int
    assert type(validate({"x": [1, 0.5]})["x"][0]) is float


def test_overflow_is_rejected_only_when_conversion_is_required():
    big = 10**400
    _, validate = compile_inputs("numbers", {"x": (list[float], ...)})
    with pytest.raises(ToolError):
        validate({"x": [big]})
    with pytest.raises(ImproperlyConfigured):
        compile_inputs("numbers", {"x": (float, big)})
    _, validate = compile_inputs("numbers", {"x": (float | int, ...)})
    assert validate({"x": big})["x"] == big


def test_float_conversion_with_the_optional_extra():
    pytest.importorskip("pydantic", minversion="2")
    _, validate = compile_inputs("plan", {"day": (date, ...), "price": (float, 1)})
    args = {"day": "2026-01-02"}
    assert type(validate(args)["price"]) is float
    assert type(validate(args | {"price": 2})["price"]) is float
    with pytest.raises(ToolError):
        validate(args | {"price": 10**400})
