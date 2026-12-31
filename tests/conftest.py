import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from orders.models import Order, Product, Store
from rest_framework.authtoken.models import Token


@pytest.fixture
def stores(db):
    product = Product.objects.create(sku="mug", name="Stoneware mug", stock=4)
    result = []
    for key in ("alice", "bob"):
        user = get_user_model().objects.create_user(
            username=key, password="only-a-test", is_staff=key == "alice"
        )
        Token.objects.create(user=user)
        store = Store.objects.create(owner=user, name=key.upper())
        result.append(Order.objects.create(store=store, reference=key, product=product, quantity=1))
    return result


def actor(order):
    return Client(HTTP_AUTHORIZATION="Token " + order.store.owner.auth_token.key)


def rpc(client, name=None, path="/private/mcp", **args):
    msg = {"jsonrpc": "2.0", "id": 1}
    if name is not None:
        msg.update(method="tools/call", params={"name": name, "arguments": args})
    else:
        msg.update(method="tools/list", params={})
    response = client.post(path, msg, content_type="application/json")
    assert response.status_code == 200, response.content[:300]
    return response.json()
