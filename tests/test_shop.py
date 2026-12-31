import json

from conftest import actor, rpc
from django.test import Client
from orders.models import Order
from rest_framework.authtoken.models import Token


def value(client, name, **args):
    result = rpc(client, name, **args)["result"]
    assert not result["isError"], result
    return json.loads(result["content"][0]["text"])


def test_schema_and_function(stores):
    alice = actor(stores[0])
    result = rpc(alice)
    tools = {t["name"]: t for t in result["result"]["tools"]}
    assert set(tools) == {
        "stock",
        "my_store",
        "catalog",
        "orders_list",
        "orders_retrieve",
        "orders_create",
    }
    assert "ctx" not in tools["my_store"]["inputSchema"]["properties"]
    assert tools["stock"]["inputSchema"]["properties"]["sku"]["type"] == "string"
    assert "stock" in tools["stock"]["description"]
    assert value(alice, "stock", sku="mug") == 4
    assert value(alice, "my_store") == {"store": "ALICE"}
    assert value(alice, "catalog") == alice.get("/api/catalog/").json()
    assert tools["orders_create"]["annotations"]["readOnlyHint"] is False
    assert tools["orders_list"]["annotations"]["readOnlyHint"] is True


def test_account_isolation(stores):
    for own, other in [stores, stores[::-1]]:
        c = actor(own)
        assert (
            value(c, "orders_list")
            == c.get("/api/orders/").json()
            == [value(c, "orders_retrieve", pk=own.pk)]
        )
        assert c.get(f"/api/orders/{other.pk}/").status_code == 404
        denied = rpc(c, "orders_retrieve", pk=other.pk)["result"]
        assert denied["isError"] and "404" in denied["content"][0]["text"]
        assert other.reference not in str(denied)


def test_creation_once_and_no_mass_assignment(stores):
    alice = actor(stores[0])
    args = {"product": "mug", "reference": "next", "quantity": 3}
    for extra in (
        {"quantity": 0},
        {"store": stores[1].store_id},
        {"shipped": True},
        {"user_id": 1},
    ):
        assert rpc(alice, "orders_create", **(args | extra))["result"]["isError"]
    assert Order.objects.count() == 2
    created = value(alice, "orders_create", **args)
    assert Order.objects.get(pk=created["id"]).store == stores[0].store
    assert rpc(alice, "orders_create", **args)["result"]["isError"]
    assert Order.objects.count() == 3
    assert "error" in rpc(alice, "orders_destroy", pk=created["id"])
    assert Order.objects.count() == 3


def test_private_gateway(stores):
    anonymous = Client()
    alice = actor(stores[0])

    def status(c, **headers):
        return c.post("/private/mcp", {}, content_type="application/json", **headers).status_code

    assert status(anonymous) == 401
    assert status(alice, HTTP_ORIGIN="https://unrelated.test") == 403
    assert rpc(alice, "my_store", ctx={})["result"]["isError"]
    assert rpc(alice, "stock", sku=1)["result"]["isError"]
    assert rpc(alice, "stock", sku="mug", extra=True)["result"]["isError"]
    assert rpc(alice, "stock", sku="missing")["result"]["isError"]
    Token.objects.filter(user=stores[0].store.owner).delete()
    assert status(alice) == 401
