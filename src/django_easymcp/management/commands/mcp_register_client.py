"""Pre-register one OAuth client without opening dynamic registration."""

from django.apps import apps
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from django_easymcp.oauth import safe_web_url


class Command(BaseCommand):
    help = "Register an OAuth client with one or more exact callback URLs."

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True)
        parser.add_argument("--redirect-uri", action="append", required=True)
        parser.add_argument("--client-id")
        parser.add_argument("--confidential", action="store_true")

    def handle(self, *args, **options):
        if not apps.is_installed("oauth2_provider"):
            raise CommandError("Enable the OAuth provider before registering clients.")

        from oauth2_provider.models import get_application_model

        application = get_application_model()
        uris = options["redirect_uri"]
        if not all(safe_web_url(uri) for uri in uris):
            raise CommandError("Register HTTPS redirects or loopback URLs for local development.")
        client = application(
            name=options["name"],
            redirect_uris=" ".join(dict.fromkeys(uris)),
            client_type=(
                application.CLIENT_CONFIDENTIAL
                if options["confidential"]
                else application.CLIENT_PUBLIC
            ),
            authorization_grant_type=application.GRANT_AUTHORIZATION_CODE,
        )
        if options["client_id"]:
            client.client_id = options["client_id"]
        secret = client.client_secret
        try:
            client.full_clean()
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        client.save()
        self.stdout.write(f"client_id={client.client_id}")
        if options["confidential"]:
            self.stdout.write(f"client_secret={secret}")
