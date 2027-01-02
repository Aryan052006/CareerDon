import json
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from ...services.pathway_repository import recommendations_with_pathways
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help = "Attach contextual learning plans to synthetic Stage 10 recommendations without re-ranking."
    def add_arguments(self, parser):
        parser.add_argument("--mode", choices=("complete", "incomplete", "flat"), default="complete")
        parser.add_argument("--limit", type=int, default=3)
        parser.add_argument("--offset", type=int, default=0)

    def handle(self, *args, **options):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as c:
                    c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                result = recommendations_with_pathways(options["mode"], limit=options["limit"], offset=options["offset"])
            self.stdout.write(json.dumps(result, indent=2, ensure_ascii=True))
            self.stdout.write("INTEREST RANK UNCHANGED — no database writes.")
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
