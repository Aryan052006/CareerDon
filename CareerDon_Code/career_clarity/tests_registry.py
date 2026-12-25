"""Synthetic tests only. No downloaded data and no actual rights approvals."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from .models import (
    ApprovalState, ImportIssue, ImportRun, ImportStatus, IssueSeverity,
    KnowledgeSnapshot, QAStatus, SnapshotRelease, SourceFile, SourceRelease,
    SourceRole,
)


class RegistryTests(TestCase):
    def release(self, key="onet_database", version="TEST-1", permitted=False):
        release = SourceRelease(
            source_key=key, claimed_version=version, publisher="Synthetic fixture",
            approval_state=ApprovalState.PENDING,
        )
        if permitted:
            release.approval_state = ApprovalState.PERMITTED
            release.authorized_use_scope = "Synthetic test only; no real approval."
            release.terms_reference = "Synthetic fixture; not an external source."
            release.reviewed_by = "Test reviewer"
            release.reviewed_at = timezone.now()
        release.full_clean()
        release.save()
        return release

    def source_file(self, release):
        obj = SourceFile(
            release=release, file_name="fake.csv", raw_locator="fixtures/fake.csv",
            sha256="0" * 64, file_size_bytes=0,
        )
        obj.full_clean()
        obj.save()
        return obj

    def test_pending_default(self):
        release = self.release()
        self.assertEqual(release.approval_state, ApprovalState.PENDING)

    def test_approval_requires_review_evidence(self):
        release = SourceRelease(
            source_key="onet_database", publisher="Synthetic",
            approval_state=ApprovalState.PERMITTED,
        )
        with self.assertRaises(ValidationError):
            release.full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            release.save()

    def test_known_release_unique(self):
        self.release()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SourceRelease.objects.create(
                source_key="onet_database", claimed_version="TEST-1", publisher="Synthetic",
            )

    def test_unknown_version_may_stay_unknown(self):
        self.release(version=None)
        self.release(version=None)
        self.assertEqual(SourceRelease.objects.filter(claimed_version__isnull=True).count(), 2)

    def test_invalid_file_metadata_and_duplicate_locator(self):
        release = self.release()
        obj = SourceFile(
            release=release, file_name="fake.csv", raw_locator="../fake.csv",
            sha256="bad", file_size_bytes=0,
        )
        with self.assertRaises(ValidationError):
            obj.full_clean()
        self.source_file(release)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SourceFile.objects.create(
                release=release, file_name="fake.csv", raw_locator="fixtures/fake.csv",
                sha256="0" * 64, file_size_bytes=0,
            )

    def test_completed_import_needs_finish_time(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ImportRun.objects.create(
                release=self.release(), parser_version="test", status=ImportStatus.SUCCEEDED
            )

    def test_cross_release_issue_rejected_by_clean(self):
        file = self.source_file(self.release())
        run = ImportRun.objects.create(
            release=self.release(key="esco"), parser_version="test"
        )
        issue = ImportIssue(
            import_run=run, source_file=file, rule="test", severity=IssueSeverity.ERROR
        )
        with self.assertRaises(ValidationError):
            issue.full_clean()

    def test_snapshot_requires_permitted_matching_release(self):
        snapshot = KnowledgeSnapshot.objects.create(curation_version="test")
        pending = self.release()
        link = SnapshotRelease(
            snapshot=snapshot, source_role=SourceRole.ONET, release=pending
        )
        with self.assertRaises(ValidationError):
            link.full_clean()
        esco = self.release(key="esco", permitted=True)
        link.release = esco
        with self.assertRaises(ValidationError):
            link.full_clean()
        link.source_role = SourceRole.ESCO
        link.full_clean()
        link.save()
        self.assertEqual(snapshot.releases.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SnapshotRelease.objects.create(
                snapshot=snapshot, source_role=SourceRole.ESCO, release=esco
            )

    def test_activation_requires_passed_qa_and_only_one_active(self):
        now = timezone.now()
        with self.assertRaises(IntegrityError), transaction.atomic():
            KnowledgeSnapshot.objects.create(
                curation_version="draft", created_at=now, activated_at=now
            )
        # Direct writes are used only to test database constraints. The future
        # publication service must enforce approved memberships and QA evidence.
        KnowledgeSnapshot.objects.create(
            curation_version="test1", qa_status=QAStatus.PASSED,
            created_at=now, activated_at=now
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            KnowledgeSnapshot.objects.create(
                curation_version="test2", qa_status=QAStatus.PASSED,
                created_at=now, activated_at=now + timedelta(seconds=1)
            )
