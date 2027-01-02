import tempfile
from pathlib import Path
from unittest.mock import patch
from django.test import TestCase
from .models import (CrosswalkResolution,SourceRelease,SourceFile,EscoOccupationSkill,KnowledgeSnapshot,
                     AssessmentAttempt,AssessmentResult,ImportRun,ApprovalState)
from .services.onet_import import load_batch,ImportRejected
from .services.onet_reference_import import load_references
from .services.onet_profile_import import load_profiles
from .services.esco_import import load_esco
from .services.crosswalk_import import load_crosswalk
from .services.skill_repository import mapping_packet,report_for_code,review_unique_exact,enrich_demo
from .tests_onet_profile_parser import ProfileFixture
from .tests_esco_parser import EscoFixture,O
from .tests_crosswalk_parser import CrosswalkFixture,CODE,OTHER
from .services.esco_parser import OCC,SKILL,LINK
from .services.crosswalk_parser import SOURCE_NAME


class SkillRepositoryTests(TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root=Path(folder.name)
        for name in ("onet","esco","crosswalk"):
            (root/name).mkdir()
        onet=ProfileFixture(root/"onet").parse()
        load_batch(onet.references.master)
        load_references(onet.references)
        load_profiles(onet)
        esco=EscoFixture(root/"esco").parse()
        load_esco(esco)
        cw=CrosswalkFixture(root/"crosswalk").parse()
        load_crosswalk(cw,enforce=False)
        refs={name:(esco.manifests[name].sha256,esco.manifests[name].row_count) for name in (OCC,SKILL,LINK)}
        refs[SOURCE_NAME]=(cw.file.sha256,cw.file.row_count)
        p=patch.multiple("career_clarity.services.skill_repository",REFERENCE_MANIFESTS=refs,
                         REFERENCE_COUNTS=(len(esco.occupations),len(esco.skills),len(esco.links),len(cw.records),len(cw.records)))
        p.start();self.addCleanup(p.stop)

    def approve(self):
        return review_unique_exact(CODE,O,"approve","Synthetic reviewer","Synthetic test only.",apply=True)

    def test_pending_technical_packet_and_unavailable_report(self):
        p=mapping_packet(CODE)
        self.assertEqual(p["mapping_state"],"pending_review")
        self.assertEqual(p["technical_unreviewed_skill_counts"],dict(essential=1,optional=0))
        r=report_for_code(CODE,"illustrative")
        self.assertIsNone(r["essential_count"])
        self.assertEqual(r["essential_skills"],[])

    def test_dry_run_never_approves(self):
        r=review_unique_exact(CODE,O,"approve","Synthetic reviewer","Synthetic test only.")
        self.assertEqual(r["action"],"dry_run_no_writes")
        self.assertEqual(CrosswalkResolution.objects.get(mapping_status="unique_exact").review_status,"pending")

    def test_explicit_review_then_partition(self):
        self.approve()
        r=report_for_code(CODE,"illustrative")
        self.assertEqual(r["mapping_state"],"reviewed_exact")
        self.assertEqual((r["essential_count"],r["supported_count"],r["unknown_count"]),(1,1,0))
        self.assertEqual(r["documented_overlap"],1)
        self.assertFalse(r["source"]["product_skill_enrichment_enabled"])
        self.assertFalse(KnowledgeSnapshot.objects.exists())

    def test_review_rejection_no_enrichment(self):
        review_unique_exact(CODE,O,"reject","Synthetic reviewer","Unclear equivalence.",apply=True)
        self.assertEqual(report_for_code(CODE)["mapping_state"],"rejected")
        self.assertIsNone(report_for_code(CODE)["documented_overlap"])

    def test_review_no_overwrite_or_wrong_target(self):
        with self.assertRaisesRegex(ImportRejected,"URI differs"):
            review_unique_exact(CODE,O+"x","approve","Reviewer","Notes",apply=True)
        self.approve()
        with self.assertRaisesRegex(ImportRejected,"no overwrite"):
            self.approve()

    def test_blank_review_evidence_rejected(self):
        with self.assertRaises(ValueError):
            review_unique_exact(CODE,O,"approve"," ","Notes",apply=True)

    def test_nonexact_not_reviewable(self):
        self.assertEqual(report_for_code(OTHER)["mapping_state"],"no_exact")
        with self.assertRaises(ImportRejected):
            review_unique_exact(OTHER,O,"approve","Reviewer","Notes",apply=True)

    def test_denied_release_blocked(self):
        SourceRelease.objects.filter(source_key="esco").update(approval_state=ApprovalState.DENIED)
        with self.assertRaises(ImportRejected):
            report_for_code(CODE)

    def test_manifest_change_blocked(self):
        SourceFile.objects.filter(file_name=LINK).update(sha256="a"*64)
        with self.assertRaisesRegex(ImportRejected,"manifest"):
            report_for_code(CODE)

    def test_link_label_mismatch_blocked(self):
        self.approve()
        EscoOccupationSkill.objects.update(source_skill_label="changed")
        with self.assertRaisesRegex(ImportRejected,"link has invalid"):
            report_for_code(CODE)

    def test_empty_evidence_not_failure(self):
        self.approve()
        r=report_for_code(CODE,"empty")
        self.assertEqual((r["supported_count"],r["learning_need_count"],r["unknown_count"]),(0,0,1))

    def test_report_does_not_write(self):
        models=(CrosswalkResolution,ImportRun,AssessmentAttempt,AssessmentResult,KnowledgeSnapshot)
        before=[m.objects.count() for m in models]
        report_for_code(CODE)
        self.assertEqual(before,[m.objects.count() for m in models])

    def test_enrichment_preserves_rank_and_score(self):
        source=SourceRelease.objects.get(source_key="onet_database")
        base=dict(occupation_source={"release_id":str(source.pk)},match_count=1,
                  recommendations=[dict(onet_code=CODE,rank=1,pearson_r=0.8,fit_category="Best")],
                  summary_recommendations=[])
        with patch("career_clarity.services.skill_repository.recommend_demo",return_value=base):
            result=enrich_demo()
        row=result["recommendations"][0]
        self.assertEqual((row["rank"],row["pearson_r"],row["fit_category"]),(1,0.8,"Best"))
        self.assertEqual(row["skill_evidence"]["mapping_state"],"pending_review")
