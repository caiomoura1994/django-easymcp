"""Bring up a fresh local shop with no external services."""

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Migrate the example, rotate local demo passwords and serve on 127.0.0.1:8000."

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.EASYMCP["PUBLIC_URL"] != "http://127.0.0.1:8000/mcp":
            raise CommandError("Use the default local settings for the demo command.")
        call_command("migrate", interactive=False, verbosity=0)
        call_command("seed_demo", reset_passwords=True, stdout=self.stdout)
        self.stdout.write("Open http://127.0.0.1:8000/ and choose Connect store.")
        call_command("runserver", "127.0.0.1:8000", use_reloader=False)
