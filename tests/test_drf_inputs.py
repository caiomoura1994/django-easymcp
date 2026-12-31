"""The schema check must run even when an APIView reads request.data directly."""

from decimal import Decimal
from unittest.mock import Mock

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.urls.converters import IntConverter
from rest_framework import serializers
from rest_framework.filters import SearchFilter
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import APIView

from django_easymcp import routing
from django_easymcp.core import Registration
from django_easymcp.errors import ToolError


class Line(serializers.Serializer):
    sku = serializers.RegexField(r"^[A-Z]+\Z", min_length=2, max_length=5)
    count = serializers.IntegerField(min_value=1, max_value=10)
    owner = serializers.CharField(read_only=True)
    user_id = serializers.IntegerField(required=False)


class Basket(serializers.Serializer):
    lines = Line(many=True)
    note = serializers.CharField(allow_null=True, max_length=5)
    flags = serializers.ListField(child=serializers.BooleanField(), min_length=1, max_length=2)
    price = serializers.DecimalField(
        max_digits=4,
        decimal_places=2,
        min_value=Decimal("0.01"),
        max_value=Decimal("5.00"),
        coerce_to_string=False,
    )
    discount = serializers.DecimalField(max_digits=4, decimal_places=2, required=False)


class Options(serializers.Serializer):
    mode = serializers.ChoiceField(choices=["save", "preview"])
    code = serializers.ChoiceField(choices=[1, "other"], required=False)


class Endpoint(APIView):
    serializer_class = Basket
    filter_backends = [SearchFilter]
    filterset_fields = ["shipped"]
    pagination_class = PageNumberPagination

    def get(self, request, order):
        pass

    def post(self, request, order):
        pass


def operation(verb="post", **kwargs):
    route = routing.Route(
        Endpoint.as_view(), "basket", verb.upper(), verb, {"order": IntConverter()}
    )
    return routing.bind(Registration(getattr(Endpoint, verb), **kwargs), [route], None)


@pytest.fixture
def dispatch(monkeypatch):
    mocked = Mock()
    monkeypatch.setattr(routing, "dispatch", mocked)
    return mocked


def arguments():
    return dict(
        order=1, mode="save", lines=[{"sku": "AB", "count": 1}], note=None, flags=[True], price=0.29
    )


def test_serializer_schema_and_dispatch_preserve_json_values(dispatch):
    op = operation(query_serializer=Options)
    fields = op.schema["properties"]
    assert fields["note"]["anyOf"][1] == {"type": "null"}
    assert fields["lines"]["items"]["properties"].keys() == {"sku", "count"}
    assert fields["price"]["minimum"] == 0.01
    args = arguments() | {"code": 1, "discount": "3.50"}
    op.invoke(None, args)
    _, _, path, query, body, _ = dispatch.call_args.args
    assert path == {"order": 1}
    assert query == {"mode": "save", "code": 1}
    assert body == {k: v for k, v in args.items() if k not in path and k not in query}


@pytest.mark.parametrize(
    "changes, rule",
    [
        ({"unexpected": 1}, "additionalProperties"),
        ({"order": -1}, "minimum"),
        ({"order": True}, "type"),
        ({"order": "1"}, "type"),
        ({"mode": "delete"}, "enum"),
        ({"code": True}, "enum"),
        ({"note": 1}, "anyOf"),
        ({"note": "longer"}, "anyOf"),
        ({"lines": {}}, "type"),
        ({"lines": [{"sku": "AB"}]}, "required"),
        ({"lines": [{"sku": "AB", "count": 1, "owner": "actor"}]}, "additionalProperties"),
        ({"lines": [{"sku": "AB", "count": 1, "user_id": 1}]}, "additionalProperties"),
        ({"lines": [{"sku": "Aa", "count": 1}]}, "pattern"),
        ({"lines": [{"sku": "A", "count": 1}]}, "minLength"),
        ({"lines": [{"sku": "ABCDEF", "count": 1}]}, "maxLength"),
        ({"lines": [{"sku": "AB", "count": 11}]}, "maximum"),
        ({"flags": [1]}, "type"),
        ({"flags": []}, "minItems"),
        ({"flags": [False] * 3}, "maxItems"),
        ({"price": "1.00"}, "type"),
        ({"price": False}, "type"),
        ({"price": float("nan")}, "type"),
        ({"price": 5.01}, "maximum"),
        ({"price": 0}, "minimum"),
        ({"price": 0.291}, "multipleOf"),
        ({"discount": "NaN"}, "decimal"),
        ({"discount": "0.291"}, "multipleOf"),
        ({"discount": "101.21"}, "maximum"),
    ],
)
def test_invalid_input_never_reaches_view(dispatch, changes, rule):
    op = operation(query_serializer=Options)
    with pytest.raises(ToolError, match=rule):
        op.invoke(None, arguments() | changes)
    dispatch.assert_not_called()


def test_filter_and_pagination_types(dispatch):
    op = operation("get")
    query = dict(shipped="true", page=2, search="apple")
    op.invoke(None, {"order": 1, **query})
    assert dispatch.call_args.args[3] == query
    for changes in [{"page": "2"}, {"search": 1}, {"shipped": True}]:
        with pytest.raises(ToolError, match="type"):
            op.invoke(None, {"order": 1, **changes})
    dispatch.assert_called_once()


@pytest.mark.parametrize(
    "schema, keyword",
    [
        ({"oneOf": [{"type": "string"}]}, "oneOf"),
        ({"type": "array", "items": {"$ref": "#/$defs/myfield"}}, "ref"),
        ({"type": "float"}, "type"),
        ({"pattern": "["}, "pattern"),
        ({"multipleOf": 0}, "multipleOf"),
        ({"maxItems": -1}, "maxItems"),
        ({"minimum": True}, "minimum"),
        ({"anyOf": []}, "anyOf"),
    ],
)
def test_unsupported_filter_constraints_fail_at_registration(monkeypatch, schema, keyword):
    class CustomFilter:
        def get_schema_operation_parameters(self, view):
            return [{"name": "filter", "in": "query", "schema": schema}]

    monkeypatch.setattr(Endpoint, "filter_backends", [CustomFilter])
    with pytest.raises(ImproperlyConfigured, match=rf"basket.filter.*{keyword}"):
        operation("get")
    # Provide a safe replacement schema for a third-party filter.
    operation("get", query_serializer=Options)


def test_decimal_choices_and_large_decimal_fields(dispatch):
    class Amount(serializers.Serializer):
        rate = serializers.ChoiceField(choices=[Decimal("0.10"), Decimal("0.25")])
        total = serializers.DecimalField(max_digits=32, decimal_places=2)

    op = operation(input_serializer=Amount)
    assert op.schema["properties"]["rate"]["enum"] == [0.1, 0.25]
    args = {"order": 3, "rate": 0.1, "total": "9" * 30 + ".01"}
    op.invoke(None, args)
    with pytest.raises(ToolError, match="multipleOf"):
        op.invoke(None, args | {"total": args["total"] + "9"})
    dispatch.assert_called_once()


def test_inexact_decimal_limits_fail_at_registration():
    class Amount(serializers.Serializer):
        total = serializers.DecimalField(
            max_digits=32, decimal_places=2, min_value=Decimal("12345678901234567890.01")
        )

    with pytest.raises(ImproperlyConfigured, match="precision"):
        operation(input_serializer=Amount)


def test_required_reserved_fields_fail_at_registration():
    class Actor(serializers.Serializer):
        user = serializers.IntegerField()

    with pytest.raises(ImproperlyConfigured, match="reserved"):
        operation(input_serializer=Actor)
