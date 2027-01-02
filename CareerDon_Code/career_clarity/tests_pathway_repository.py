from copy import deepcopy
from unittest.mock import patch
from django.test import TestCase
from . import tests_skill_repository as stage11
from .models import Occupation, SourceRelease, KnowledgeSnapshot, CrosswalkResolution, ImportRun, AssessmentResult
from .services.pathway_repository import pathway_for_code, recommendations_with_pathways
from .services.onet_import import ImportRejected


class PathwayRepositoryTests(TestCase):
    # Reuse Stage 11's fixture-backed exact-version import setup (not its test methods).
    setUp = stage11.SkillRepositoryTests.setUp

    def approve_fixture(self):
        return stage11.SkillRepositoryTests.approve(self)

    def test_pending_role_context_but_no_skill_actions(self):
        p=pathway_for_code(stage11.CODE)
        self.assertEqual(p["occupation_goal"]["onet_code"],stage11.CODE)
        self.assertEqual(p["occupation_goal"]["geographic_context"],"US")
        self.assertEqual(p["learning_plan_status"],"skill_mapping_unavailable")
        self.assertIsNone(p["skill_evidence_summary"]["essential_count"])
        self.assertEqual(p["pathway_status"],"unknown")

    def test_reviewed_empty_evidence(self):
        self.approve_fixture()
        p=pathway_for_code(stage11.CODE,mode="empty")
        self.assertEqual(p["task_count"],1)
        a=p["phases"][0]["actions"][0]
        self.assertEqual(a["action"],"clarify_skill_evidence")
        self.assertEqual(a["evidence_state"],"unknown")
        self.assertIn("relation_source_row",a["provenance"])
        self.assertEqual(p["skill_evidence_summary"]["learning_need_count"],0)

    def test_illustrative_supported_not_missing(self):
        self.approve_fixture()
        p=pathway_for_code(stage11.CODE)
        self.assertEqual(p["task_count"],0)
        self.assertEqual(p["skill_evidence_summary"]["supported_count"],1)
        self.assertEqual(p["learning_plan_status"],"no_learning_actions_identified")

    def test_nonexact_mapping_unavailable(self):
        p=pathway_for_code(stage11.OTHER)
        self.assertEqual(p["skill_evidence_summary"]["mapping_state"],"no_exact")
        self.assertEqual(p["phases"],[])

    def test_unknown_occupation_rejected(self):
        with self.assertRaises(ImportRejected):
            pathway_for_code("00-0000.00")

    def test_denied_source_rejected(self):
        SourceRelease.objects.filter(source_key="esco").update(approval_state="denied")
        with self.assertRaises(ImportRejected):
            pathway_for_code(stage11.CODE)

    def test_no_database_writes(self):
        models=(Occupation,SourceRelease,KnowledgeSnapshot,CrosswalkResolution,ImportRun,AssessmentResult)
        before=[m.objects.count() for m in models]
        pathway_for_code(stage11.CODE)
        self.assertEqual(before,[m.objects.count() for m in models])
        self.assertEqual(CrosswalkResolution.objects.get(mapping_status="unique_exact").review_status,"pending")

    def test_recommendation_rank_and_source_unchanged(self):
        source=SourceRelease.objects.get(source_key="onet_database")
        row=dict(onet_code=stage11.CODE,rank=1,pearson_r=0.8,fit_category="Best")
        base=dict(occupation_source={"release_id":str(source.pk)},match_count=1,
                  recommendations=[row],summary_recommendations=[row.copy()])
        old=deepcopy(base)
        with patch("career_clarity.services.pathway_repository.recommend_demo",return_value=base):
            result=recommendations_with_pathways()
        self.assertEqual(base,old)
        self.assertEqual(result["match_count"],1)
        for r in result["recommendations"]+result["summary_recommendations"]:
            self.assertEqual({k:r[k] for k in row},row)
            self.assertEqual(r["learning_pathway"]["occupation_goal"]["selection_mode"],
                             "recommendation_context_not_user_choice")
            self.assertFalse(r["learning_pathway"]["used_for_interest_rank"])

    def test_cross_release_recommendation_is_rejected(self):
        base=dict(occupation_source={"release_id":"wrong-release"},match_count=1,
                  recommendations=[dict(onet_code=stage11.CODE)],summary_recommendations=[])
        with patch("career_clarity.services.pathway_repository.recommend_demo",return_value=base):
            with self.assertRaisesRegex(ImportRejected,"reference releases differ"):
                recommendations_with_pathways()

    def test_incomplete_assessment_has_no_recommendations_to_enrich(self):
        base=dict(status="needs_completion",recommendations=[],summary_recommendations=[],match_count=None)
        with patch("career_clarity.services.pathway_repository.recommend_demo",return_value=base):
            self.assertEqual(recommendations_with_pathways("incomplete"),base)
