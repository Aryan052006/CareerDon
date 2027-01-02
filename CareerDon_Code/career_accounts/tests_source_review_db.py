"""Isolated synthetic fixtures only. No real source approvals or participant data."""
from copy import deepcopy
from django.test import TestCase
from django.utils import timezone
from career_clarity.models import SourceRelease, SourceFile, ImportRun, KnowledgeSnapshot
from .source_review_logic import CORE, SCOPE
from .source_review_db import dossier, packet_for, register_decision, snapshot_candidate

class SourceReviewDbTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for key,(version,region,_,count) in CORE.items():
            release = SourceRelease.objects.create(source_key=key, claimed_version=version,
                publisher="Synthetic test only", language="en", geographic_context=region)
            for i in range(count):
                SourceFile.objects.create(release=release, file_name=f"test{i}.csv",
                    raw_locator=f"test{i}.csv", sha256="a"*64, file_size_bytes=10,
                    parser_version="fixture-v1")
            now=timezone.now()
            ImportRun.objects.create(release=release, parser_version="fixture-v1",
                started_at=now, finished_at=now, status="succeeded")

    def packet(self, key):
        _,rows=dossier()
        row=rows[key]
        row["review"].update(decision="permit_reference", reviewer="Synthetic fixture",
            review_reference="TEST-ONLY", terms_url="https://example.invalid/terms",
            terms_summary="Synthetic test", attribution="Synthetic test",
            limitations="Synthetic test", evidence_sha256="b"*64, scope=SCOPE)
        return packet_for(rows)

    def approve_all(self):
        for key in CORE:
            register_decision(self.packet(key),key,"b"*64,apply=True)

    def test_dossier_does_not_change_registry(self):
        _,rows=dossier()
        self.assertTrue(all(rows[k]["approval"]=="pending" for k in CORE))
        self.assertFalse(KnowledgeSnapshot.objects.exists())

    def test_dry_run_no_write_then_apply(self):
        key="onet_database"
        packet=self.packet(key)
        register_decision(packet,key,"b"*64)
        self.assertEqual(SourceRelease.objects.get(source_key=key).approval_state,"pending")
        register_decision(packet,key,"b"*64,apply=True)
        self.assertEqual(SourceRelease.objects.get(source_key=key).approval_state,"permitted_for_product")
        self.assertTrue(dossier()[1][key]["review_pin_valid"])
        with self.assertRaises(ValueError):
            register_decision(packet,key,"b"*64,apply=True)

    def test_pending_blocks_draft(self):
        blockers,pk=snapshot_candidate("fixture",create=True)
        self.assertTrue(blockers)
        self.assertIsNone(pk)
        self.assertFalse(KnowledgeSnapshot.objects.exists())

    def test_draft_inactive_and_no_duplicate(self):
        self.approve_all()
        self.assertEqual(snapshot_candidate("fixture"),([],None))
        self.assertFalse(KnowledgeSnapshot.objects.exists())
        blockers,pk=snapshot_candidate("fixture",create=True)
        self.assertFalse(blockers)
        draft=KnowledgeSnapshot.objects.get(pk=pk)
        self.assertEqual(draft.qa_status,"draft")
        self.assertIsNone(draft.activated_at)
        self.assertIsNone(draft.superseded_at)
        self.assertEqual(set(draft.snapshot_releases.values_list("source_role",flat=True)),
                         {"onet","esco","crosswalk"})
        self.assertFalse(draft.qa_report["personal_serving_authorized"])
        self.assertTrue(snapshot_candidate("fixture",create=True)[0])
        self.assertEqual(KnowledgeSnapshot.objects.count(),1)

    def test_stale_packet_rejected(self):
        key="esco"
        packet=self.packet(key)
        SourceFile.objects.filter(release__source_key=key).update(sha256="c"*64)
        with self.assertRaises(ValueError):
            register_decision(packet,key,"b"*64,apply=True)
        self.assertEqual(SourceRelease.objects.get(source_key=key).approval_state,"pending")

    def test_manifest_change_invalidates_review_pin(self):
        self.approve_all()
        SourceFile.objects.filter(release__source_key="esco").update(sha256="c"*64)
        self.assertFalse(dossier()[1]["esco"]["review_pin_valid"])
        self.assertTrue(snapshot_candidate("fixture",create=True)[0])
        self.assertFalse(KnowledgeSnapshot.objects.exists())
