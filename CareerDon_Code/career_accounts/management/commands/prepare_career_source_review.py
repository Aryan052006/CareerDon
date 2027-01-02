import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from career_accounts.readiness_db import read_only
from career_accounts.source_review_db import dossier, packet_for

class Command(BaseCommand):
    help = "Export reference release evidence; never approve sources or write database rows."

    def add_arguments(self, parser):
        parser.add_argument("--output", required=True)

    def handle(self, *args, **options):
        with read_only():
            _, rows = dossier()
            packet = packet_for(rows)
        try:
            with Path(options["output"]).open("x", encoding="utf-8") as f:
                json.dump(packet, f, indent=2, ensure_ascii=False, allow_nan=False)
                f.write("\n")
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        for key, row in rows.items():
            self.stdout.write(f"{key}: {row['approval']}; {row.get('manifest_files',0)} files; "
                              f"{len(row['blockers'])} metadata blockers")
            for blocker in row["blockers"]:
                self.stdout.write(f"  BLOCKED: {blocker}")
        self.stdout.write("Review packet exported. No approval or DB change.")
