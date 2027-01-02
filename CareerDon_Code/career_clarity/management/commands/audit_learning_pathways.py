from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from ...services.learning_pathway import fixture_pathway
from ...services.pathway_repository import pathway_for_code, recommendations_with_pathways
from ...services.onet_import import ImportRejected
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help = "Read-only Stage 12 technical QA against synthetic and audited recommendation benchmarks."
    def handle(self, *args, **options):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as c:
                    c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                fixture = fixture_pathway()
                counts = {p["phase_id"]: p["action_count"] for p in fixture["phases"]}
                if counts != {"clarify_essential": 2, "learn_essential": 1} or fixture["task_count"] != 3:
                    raise ImportRejected("Fictional skill action benchmark differs.")
                plan = pathway_for_code("15-2051.00")
                s = plan["skill_evidence_summary"]
                if s["mapping_state"] == "reviewed_exact":
                    counts_real = {p["phase_id"]: p["action_count"] for p in plan["phases"]}
                    if (s["essential_count"],s["optional_count"],plan["task_count"]) != (63,34,51) or counts_real != {
                            "clarify_essential":43,"learn_essential":8}:
                        raise ImportRejected("Reviewed Data Scientists synthetic action benchmark differs.")
                elif plan["learning_plan_status"] != "skill_mapping_unavailable" or plan["task_count"]:
                    raise ImportRejected("Unreviewed mapping exposed learning tasks.")
                if plan["pathway_status"] != "unknown" or plan["local_prerequisite_evidence"]:
                    raise ImportRejected("Unsupported Indian prerequisite claim.")
                result = recommendations_with_pathways(limit=3)
                if result["match_count"] != 209 or [r["onet_code"] for r in result["recommendations"]] != [
                        "15-2051.00", "15-1254.00", "15-2041.00"]:
                    raise ImportRejected("Recommendation benchmark changed.")
                if any(r["learning_pathway"]["used_for_interest_rank"] or r["learning_pathway"]["pathway_status"]!="unknown"
                       for r in result["recommendations"]):
                    raise ImportRejected("Invalid recommendation enrichment.")
                if any(r["learning_pathway"]["skill_evidence_summary"]["learning_need_count"] not in (None,0)
                       for r in result["recommendations"]):
                    raise ImportRejected("Empty evidence invented learning needs.")
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("Fictional example: 2 essential evidence checks; 1 explicit essential learning action.")
        self.stdout.write(f"Data Scientists mapping: {s['mapping_state']}; plan: {plan['learning_plan_status']}; skill actions: {plan['task_count']}.")
        self.stdout.write("Indian qualification/prerequisite status: unknown (no applicable verified local evidence).")
        self.stdout.write("Recommendation benchmark: 209 matches; top 3 unchanged.")
        self.stdout.write(self.style.SUCCESS("LEARNING PATHWAY TECHNICAL QA PASSED — no database writes."))
