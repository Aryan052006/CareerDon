import json
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from ...services.learning_pathway import fixture_pathway, pathway_summary
from ...services.pathway_repository import pathway_for_code
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help = "Read-only internal synthetic learning plan, never actual participant data."
    def add_arguments(self, parser):
        parser.add_argument("--code", default="15-2051.00")
        parser.add_argument("--mode", choices=("fixture", "empty", "illustrative"), default="illustrative")
        parser.add_argument("--focus-uri", action="append", default=[])
        parser.add_argument("--details", action="store_true")

    def handle(self, *args, **options):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as c:
                    c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                if options["mode"] == "fixture":
                    plan = fixture_pathway(focus_uris=options["focus_uri"])
                else:
                    plan = pathway_for_code(options["code"], mode=options["mode"], focus_uris=options["focus_uri"])
            self.stdout.write(json.dumps(plan if options["details"] else pathway_summary(plan), indent=2, ensure_ascii=True))
            self.stdout.write("LEARNING PATHWAY PREVIEW — synthetic, read-only, no eligibility claims.")
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
