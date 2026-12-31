import secrets
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from oauth2_provider.models import Application
from rest_framework.authtoken.models import Token

from orders.models import Order, Product, Store


class Command(BaseCommand):
    help = "Create the local example stores and print their development credentials."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-passwords", action="store_true", help="Rotate the two demo passwords."
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Only run this command in the local demo.")
        resource = urlsplit(settings.EASYMCP["PUBLIC_URL"])
        if resource.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise CommandError("Use a loopback URL for the example.")
        callback = f"{resource.scheme}://{resource.netloc}/"
        Application.objects.update_or_create(
            client_id="little-shop-browser",
            defaults={
                "name": "Shop explorer",
                "client_type": Application.CLIENT_PUBLIC,
                "authorization_grant_type": Application.GRANT_AUTHORIZATION_CODE,
                "redirect_uris": callback,
            },
        )
        for sku, name, stock in [
            ("mug", "Stoneware mug", 24),
            ("tea", "Jasmine tea", 13),
            ("tray", "Oak tray", 7),
        ]:
            Product.objects.get_or_create(sku=sku, defaults={"name": name, "stock": stock})
        for username, store, sku in [("alice", "Juniper", "mug"), ("bob", "Willow", "tea")]:
            password = secrets.token_urlsafe(12)
            user, created = get_user_model().objects.get_or_create(username=username)
            if not created and not Store.objects.filter(owner=user, name=store).exists():
                raise CommandError("This database already contains a non-demo account.")
            if created or options["reset_passwords"]:
                user.set_password(password)
                user.save()
            else:
                password = "(unchanged)"
            branch, _ = Store.objects.get_or_create(owner=user, defaults={"name": store})
            Order.objects.get_or_create(
                store=branch, reference="sample", defaults={"product_id": sku, "quantity": 2}
            )
            token, _ = Token.objects.get_or_create(user=user)
            self.stdout.write(f"{username} / {store}   password: {password}   Token {token.key}")
