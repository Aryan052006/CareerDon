import json
from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from ...services.onet_candidates import development_release, inspect_profile
from ...services.onet_import import ImportRejected


class Command(BaseCommand):
    help = "Inspect one O*NET career profile for internal local development; not a recommendation."

    def add_arguments(self, parser):
        parser.add_argument("--code", required=True)
        parser.add_argument("--details", action="store_true", help="Include raw occupational attribute context.")

    def handle(self, *args, **options):
        config = connection.settings_dict
        if connection.vendor != "postgresql" or config.get("HOST") not in (
            "localhost", "127.0.0.1", "::1"
        ) or config.get("NAME") not in ("careerdon_dev", "test_careerdon_dev"):
            raise CommandError("Use the local CareerDON PostgreSQL development/test database.")
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                result = inspect_profile(development_release(), options["code"], options["details"])
        except ImportRejected as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, cls=DjangoJSONEncoder, indent=2, ensure_ascii=True))
