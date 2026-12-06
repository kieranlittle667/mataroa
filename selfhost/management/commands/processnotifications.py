import json

from django.core.management.base import BaseCommand

from selfhost.newsletter import send_due


class Command(BaseCommand):
    help = "Send only confirmed subscriptions; default is a dry run"

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-dryrun", action="store_false", dest="dryrun", default=True
        )
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 100:
            raise ValueError("Message limit must be from 1 to 100")
        self.stdout.write(json.dumps(send_due(options["dryrun"], options["limit"])))
