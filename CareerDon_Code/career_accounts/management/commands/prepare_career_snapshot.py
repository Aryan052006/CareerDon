from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from career_accounts.readiness_db import local_guard, read_only
from career_accounts.source_review_db import snapshot_candidate

class Command(BaseCommand):
    help = "Preview or explicitly create an inactive reference snapshot draft; never activate."

    def add_arguments(self, parser):
        parser.add_argument("--curation-version", default="stage20a-reference-v1")
        parser.add_argument("--create-draft", action="store_true")

    def handle(self, *args, **options):
        local_guard()
        create = options["create_draft"]
        try:
            if create:
                blockers, draft = snapshot_candidate(options["curation_version"], create=True)
            else:
                with read_only():
                    blockers, draft = snapshot_candidate(options["curation_version"])
        except (ValueError, ValidationError) as exc:
            raise CommandError(str(exc)) from exc
        if blockers:
            self.stdout.write("SNAPSHOT DRAFT: BLOCKED")
            for blocker in blockers:
                self.stdout.write(f"- {blocker}")
            if create:
                raise CommandError("No snapshot draft created.")
        elif draft:
            self.stdout.write(f"INACTIVE DRAFT CREATED: {draft}")
        else:
            self.stdout.write("DRAFT ELIGIBLE (preview only; no DB write).")
        self.stdout.write("No QA pass, activation, assessment authorization or personal serving.")
