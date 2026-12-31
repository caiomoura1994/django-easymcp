"""Check the example entry point without binding a network socket."""

from io import StringIO
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from oauth2_provider.models import Application
from orders.models import Order


@pytest.mark.django_db(transaction=True)
def test_demo_command(settings):
    settings.DEBUG = True
    settings.EASYMCP = {**settings.EASYMCP, "PUBLIC_URL": "http://127.0.0.1:8000/mcp"}
    with patch("orders.management.commands.demo.call_command") as command:
        call_command("demo", stdout=StringIO())
        assert [c.args[0] for c in command.call_args_list] == ["migrate", "seed_demo", "runserver"]
        assert command.call_args.args[1] == "127.0.0.1:8000"
    for _ in range(2):
        output = StringIO()
        call_command("seed_demo", reset_passwords=True, stdout=output)
        assert "alice / Juniper" in output.getvalue() and "bob / Willow" in output.getvalue()
    assert get_user_model().objects.count() == 2
    assert Order.objects.count() == 2
    assert (
        Application.objects.get(client_id="little-shop-browser").redirect_uris
        == "http://127.0.0.1:8000/"
    )
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("demo")
