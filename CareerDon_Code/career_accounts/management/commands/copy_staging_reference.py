"""Direct, allowlisted reference-table copy from local PostgreSQL to a fresh Neon DB."""
import os
from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction, models
import psycopg
from psycopg import sql
from config.staging_database import neon_params

# Explicit reference-only allowlist. Never add users, responses, attempts, consent, plans,
# audit notes, invitation/approval records, sessions, or participant data here.
CLARITY = (
    "SourceRelease", "SourceFile", "Occupation", "OnetElement", "OnetScale",
    "OccupationInterestRating", "InterestHighPoint", "JobZoneReference", "OccupationJobZone",
    "OnetCategory", "OnetLevelAnchor", "OccupationRating", "OccupationCategoryRating",
    "OccupationSoftwareExample", "OccupationSurveyMetadata",
    "IscoGroup", "EscoOccupation", "EscoSkill", "EscoSkillAlias", "EscoOccupationSkill",
    "CrosswalkRecord", "CrosswalkResolution", "NcoOccupationReference", "NcoPageEvidence",
    "AssessmentVersion", "AssessmentDimension", "AssessmentItem", "AssessmentOption", "AssessmentScoringKey",
)
CATALOGUE = ("Topic", "Branch", "Skill", "Domain", "Role", "Target", "Prerequisite", "Seed", "ReferenceLink")
APPS = ("career_clarity", "career_catalogue", "career_accounts")

def model_set():
    base = [apps.get_model("career_clarity", n) for n in CLARITY]
    base += [apps.get_model("career_catalogue", n) for n in CATALOGUE]
    through = []
    for model in base:
        for field in model._meta.local_many_to_many:
            obj = field.remote_field.through
            if not obj._meta.auto_created:
                raise CommandError("Unexpected explicit relation: review the staging allowlist.")
            through.append(obj)
    result = list(dict.fromkeys(base + through))
    # Verify there is no foreign key to a user or any non-allowlisted table.
    for model in result:
        for field in model._meta.local_concrete_fields:
            if field.is_relation and field.remote_field.model not in result:
                raise CommandError("Reference model dependency is outside the staging allowlist.")
    return result

def table(model):
    return sql.Identifier("public", model._meta.db_table)

def read_migrations(cursor):
    cursor.execute("SELECT app,name FROM public.django_migrations WHERE app = ANY(%s)", (list(APPS),))
    return set(cursor.fetchall())

def command_copy(source, target, model):
    cols = sql.SQL(", ").join(sql.Identifier(f.column) for f in model._meta.local_concrete_fields)
    prefix = sql.SQL("COPY {} ({})").format(table(model), cols)
    with source.copy(prefix + sql.SQL(" TO STDOUT")) as outgoing:
        with target.copy(prefix + sql.SQL(" FROM STDIN")) as incoming:
            for block in outgoing:
                incoming.write(block)
    source.execute(sql.SQL("SELECT count(*) FROM {}").format(table(model)))
    expected = source.fetchone()[0]
    target.execute(sql.SQL("SELECT count(*) FROM {}").format(table(model)))
    if target.fetchone()[0] != expected:
        raise CommandError("Reference row count did not match.")
    return expected

def reset_sequences(target, reference_models):
    for model in reference_models:
        pk = model._meta.pk
        if not isinstance(pk, (models.AutoField, models.BigAutoField, models.SmallAutoField)):
            continue
        target.execute("SELECT pg_get_serial_sequence(%s, %s)", ("public." + model._meta.db_table, pk.column))
        sequence = target.fetchone()[0]
        if not sequence:
            raise CommandError("Expected reference sequence not found.")
        target.execute(sql.SQL("SELECT max({}) FROM {}").format(sql.Identifier(pk.column), table(model)))
        largest = target.fetchone()[0]
        if largest is not None:
            target.execute("SELECT setval(%s::regclass, %s, true)", (sequence, largest))

class Command(BaseCommand):
    help = "Copy only registered reference/catalogue tables to a fresh, migrated Neon staging database."
    def add_arguments(self, parser):
        parser.add_argument("--confirm-reference-only", action="store_true")

    def handle(self, *args, **options):
        if not options["confirm_reference_only"]:
            raise CommandError("Confirm that the reference metadata and item sources may be transferred for restricted review.")
        cfg = connection.settings_dict
        if (not settings.DEBUG or connection.vendor != "postgresql" or connection.in_atomic_block
                or cfg.get("HOST") not in ("localhost", "127.0.0.1", "::1") or cfg.get("NAME") != "careerdon_dev"):
            raise CommandError("Run with the ORIGINAL local settings and careerdon_dev database, never Neon source settings.")
        try:
            target_params = neon_params(os.environ.get("DATABASE_URL", ""))
        except ValueError:
            raise CommandError("Set DATABASE_URL securely to the direct, dedicated Neon staging database.") from None
        reference_models = model_set()
        all_models = [m for m in apps.get_models(include_auto_created=True)
                      if m._meta.app_label in APPS and m._meta.managed]
        from django.contrib.auth import get_user_model
        all_models.append(get_user_model())
        all_tables = list(dict.fromkeys(all_models))
        self.stdout.write("REFERENCE-ONLY COPY: no accounts, participant records, demo records or pilot approvals transferred. Source registry metadata is preserved.")
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                # Run under a consistent snapshot. Source is never writable.
                with connection.connection.cursor() as src, psycopg.connect(**target_params) as remote:
                    with remote.cursor() as dst:
                        dst.execute("SET LOCAL lock_timeout = '10s'")
                        dst.execute("SET CONSTRAINTS ALL DEFERRED")
                        for cur in (src, dst):
                            cur.execute("SET LOCAL DateStyle = 'ISO, YMD'")
                            cur.execute("SET LOCAL TIME ZONE 'UTC'")
                            cur.execute("SET LOCAL client_encoding = 'UTF8'")
                        if read_migrations(src) != read_migrations(dst):
                            raise CommandError("Local and Neon migrations differ. Migrate Neon first.")
                        names = sql.SQL(", ").join(sorted([table(m) for m in all_tables], key=lambda x: x.as_string(dst)))
                        dst.execute(sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(names))
                        for model in all_tables:
                            dst.execute(sql.SQL("SELECT EXISTS(SELECT 1 FROM {} LIMIT 1)").format(table(model)))
                            if dst.fetchone()[0]:
                                raise CommandError("Neon is not empty. Refusing to overwrite any staging data.")
                        for model in reference_models:
                            count = command_copy(src, dst, model)
                            self.stdout.write(f"{model._meta.label}: {count} rows")
                        # Check all deferred FK constraints before finalizing sequence counters.
                        dst.execute("SET CONSTRAINTS ALL IMMEDIATE")
                        reset_sequences(dst, reference_models)
                    # psycopg connection context commits once, or rolls back on any error.
        except (psycopg.Error, OSError) as exc:
            # Do not echo DSNs, copied row contents, or credentials.
            raise CommandError(f"Reference transfer failed ({type(exc).__name__}). Transaction rolled back; inspect connectivity and schema locally.") from None
        self.stdout.write(self.style.SUCCESS("REFERENCE-ONLY COPY: PASS"))
