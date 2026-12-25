from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from ...services.onet_import import ImportRejected
from ...services.onet_parser import SourceValidationError
from ...services.onet_reference_import import get_release
from ...services.onet_profile_parser import parse_profiles
from ...services.onet_profile_import import load_profiles, validate_prerequisites


class Command(BaseCommand):
    help = "Validate and load O*NET 31.1 career interest types and Job Zones for local development."

    def add_arguments(self, parser):
        parser.add_argument("--dataset-dir", required=True)
        parser.add_argument("--source-version", default="31.1")
        # Count overrides exist for synthetic tests and explicitly reviewed development fixtures.
        parser.add_argument("--expected-occupations", type=int, default=1016)
        parser.add_argument("--expected-elements", type=int, default=3006)
        parser.add_argument("--expected-scales", type=int, default=33)
        parser.add_argument("--expected-profiles", type=int, default=923)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        settings = connection.settings_dict
        if connection.vendor != "postgresql" or settings.get("HOST") not in (
            "127.0.0.1", "localhost", "::1"
        ) or settings.get("NAME") not in ("careerdon_dev", "test_careerdon_dev"):
            raise CommandError("Restricted to named local PostgreSQL development/test databases.")
        try:
            batch = parse_profiles(options["dataset_dir"], options["source_version"],
                                   options["expected_occupations"], options["expected_elements"],
                                   options["expected_scales"], options["expected_profiles"])
            release = get_release(batch.references)
            validate_prerequisites(batch, release)
        except (SourceValidationError, ImportRejected) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Verified Stage 2A/B release: {release.pk}")
        self.stdout.write(f"OI ratings: {len(batch.oi)}; IH codes: {len(batch.ih)}")
        self.stdout.write(f"Job Zone definitions: {len(batch.zone_definitions)}; assignments: {len(batch.zone_rows)}")
        self.stdout.write(f"Complete RIASEC profiles: {batch.complete_profiles}")
        self.stdout.write(f"Occupations without a profile: {len(batch.references.master.records) - batch.complete_profiles}")
        self.stdout.write(f"Flat profiles (not rankable using Pearson): {batch.flat_profiles}")
        for meta in (batch.interests_file, batch.zone_reference_file, batch.job_zones_file):
            self.stdout.write(f"{meta.file_name} SHA-256: {meta.sha256}")
        if not options["apply"]:
            self.stdout.write(self.style.SUCCESS("DRY RUN PASSED — no database records written."))
            return
        try:
            result = load_profiles(batch)
        except ImportRejected as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"IMPORT SUCCEEDED — {result['action']}"))
        for label, key in (("OI", "oi"), ("IH", "ih"), ("Zone definitions", "zone_definitions"),
                           ("Zone assignments", "zone_assignments")):
            self.stdout.write(f"{label}: inserted {result[key + '_inserted']}; total {result[key + '_total']}")
        self.stdout.write(f"Release ID: {result['release_id']}")
        self.stdout.write(f"Import ID: {result['import_id']}")
        self.stdout.write(f"Approval: {result['approval_state']} (no snapshot activated)")
