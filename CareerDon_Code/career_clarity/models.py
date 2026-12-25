"""Stage 01: source catalog, import quality, and knowledge snapshots.

Django 5.2 / PostgreSQL 18. No personal records, raw response content, data
import, or snapshot publication service is implemented in this module.
"""
import uuid
from pathlib import PurePosixPath

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


sha256_validator = RegexValidator(
    regex=r"^[0-9a-f]{64}$",
    message="Use exactly 64 lowercase hexadecimal characters.",
)
source_key_validator = RegexValidator(
    regex=r"^[a-z][a-z0-9_]*$",
    message="Use a lowercase source key, such as onet_database.",
)


def validate_raw_locator(value):
    """A metadata locator, relative to a controlled source archive root."""
    path = PurePosixPath(value)
    if (
        not value
        or path.is_absolute()
        or value == "."
        or ".." in path.parts
        or "\\" in value
        or ":" in value
        or "\x00" in value
        or path.as_posix() != value
    ):
        raise ValidationError("Use a normalized relative POSIX path.")


def validate_json_object(value):
    if not isinstance(value, dict):
        raise ValidationError("Expected a JSON object (key-value metadata).")


class ApprovalState(models.TextChoices):
    PENDING = "pending", "Pending review"
    RESEARCH_ONLY = "research_only", "Research only"
    PERMITTED = "permitted_for_product", "Permitted for product"
    DENIED = "denied", "Denied"


class ImportStatus(models.TextChoices):
    RUNNING = "running", "Running"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"


class IssueSeverity(models.TextChoices):
    INFO = "info", "Information"
    WARNING = "warning", "Warning"
    ERROR = "error", "Error"


class IssueDisposition(models.TextChoices):
    OPEN = "open", "Open"
    QUARANTINED = "quarantined", "Quarantined"
    RESOLVED = "resolved", "Resolved"


class QAStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PASSED = "passed", "Passed"
    FAILED = "failed", "Failed"


class SourceRole(models.TextChoices):
    ONET = "onet", "O*NET occupations and interests"
    ESCO = "esco", "ESCO occupations and skills"
    CROSSWALK = "crosswalk", "O*NET–ESCO bridge"
    NCO_REFERENCE = "nco_reference", "NCO reference (optional)"
    WORK_VALUES = "work_values", "Archived work values (optional)"


ROLE_SOURCE_KEY = {
    SourceRole.ONET: "onet_database",
    SourceRole.ESCO: "esco",
    SourceRole.CROSSWALK: "onet_esco_crosswalk",
    SourceRole.NCO_REFERENCE: "nco",
    SourceRole.WORK_VALUES: "onet_work_values",
}


class SourceRelease(models.Model):
    """One identified version (or explicitly unknown version) of a source."""

    release_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_key = models.CharField(max_length=64, validators=[source_key_validator])
    publisher = models.CharField(max_length=255)
    claimed_version = models.CharField(max_length=100, null=True, blank=True)
    language = models.CharField(max_length=35, blank=True, default="")
    geographic_context = models.CharField(max_length=128, blank=True, default="")

    retrieved_at = models.DateTimeField(null=True, blank=True)
    source_url = models.URLField(max_length=1000, blank=True)
    license_url = models.URLField(max_length=1000, blank=True)
    terms_reference = models.TextField(blank=True)

    approval_state = models.CharField(
        max_length=25, choices=ApprovalState.choices, default=ApprovalState.PENDING
    )
    authorized_use_scope = models.TextField(blank=True)
    reviewed_by = models.CharField(max_length=150, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        db_table = "career_clarity_source_releases"
        ordering = ["source_key", "claimed_version", "release_id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(source_key__regex=r"^[a-z][a-z0-9_]*$"),
                name="cc_release_source_key_format",
            ),
            models.CheckConstraint(
                condition=Q(claimed_version__isnull=True) | ~Q(claimed_version=""),
                name="cc_release_nonempty_version",
            ),
            models.UniqueConstraint(
                fields=["source_key", "claimed_version", "language", "geographic_context"],
                condition=Q(claimed_version__isnull=False),
                name="cc_release_known_version_unique",
            ),
            models.CheckConstraint(
                condition=Q(approval_state__in=ApprovalState.values),
                name="cc_release_valid_approval",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(approval_state=ApprovalState.PERMITTED)
                    | (
                        ~Q(authorized_use_scope="")
                        & ~Q(reviewed_by="")
                        & Q(reviewed_at__isnull=False)
                        & (~Q(license_url="") | ~Q(terms_reference=""))
                    )
                ),
                name="cc_release_approval_evidence",
            ),
        ]

    def clean(self):
        super().clean()
        if self.claimed_version is not None and not self.claimed_version.strip():
            raise ValidationError({"claimed_version": "Use null for an unknown version."})
        if self.approval_state == ApprovalState.PERMITTED:
            errors = {}
            if not self.authorized_use_scope.strip():
                errors["authorized_use_scope"] = "Document the approved use."
            if not self.reviewed_by.strip() or self.reviewed_at is None:
                errors["reviewed_by"] = "Record the authorized reviewer and review time."
            if not (self.license_url or self.terms_reference.strip()):
                errors["terms_reference"] = "Record the applicable license or terms."
            if errors:
                raise ValidationError(errors)

    def __str__(self):
        return f"{self.source_key} — {self.claimed_version or 'unknown version'}"


class SourceFile(models.Model):
    """Manifest for an original file or an identified member of its archive."""

    file_id = models.BigAutoField(primary_key=True)
    release = models.ForeignKey(
        SourceRelease, on_delete=models.PROTECT, related_name="files"
    )
    file_name = models.CharField(max_length=255)
    raw_locator = models.CharField(max_length=512, validators=[validate_raw_locator])
    sha256 = models.CharField(max_length=64, validators=[sha256_validator])
    file_size_bytes = models.PositiveBigIntegerField()
    parser_version = models.CharField(max_length=100, blank=True)
    schema_fingerprint = models.CharField(
        max_length=64, blank=True, validators=[sha256_validator]
    )
    observed_row_count = models.PositiveBigIntegerField(null=True, blank=True)
    schema_metadata = models.JSONField(default=dict, blank=True, validators=[validate_json_object])
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        db_table = "career_clarity_source_files"
        ordering = ["release_id", "raw_locator"]
        constraints = [
            models.UniqueConstraint(
                fields=["release", "raw_locator"], name="cc_file_release_locator_unique"
            ),
            models.CheckConstraint(
                condition=Q(sha256__regex=r"^[0-9a-f]{64}$"),
                name="cc_file_sha256_format",
            ),
            models.CheckConstraint(
                condition=Q(schema_fingerprint="") | Q(schema_fingerprint__regex=r"^[0-9a-f]{64}$"),
                name="cc_file_schema_hash_format",
            ),
        ]

    def __str__(self):
        return self.file_name


class ImportRun(models.Model):
    """One execution of a parser for a particular source release."""

    import_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    release = models.ForeignKey(
        SourceRelease, on_delete=models.PROTECT, related_name="import_runs"
    )
    parser_version = models.CharField(max_length=100)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=12, choices=ImportStatus.choices, default=ImportStatus.RUNNING
    )
    quality_summary = models.JSONField(default=dict, blank=True, validators=[validate_json_object])

    class Meta:
        db_table = "career_clarity_import_runs"
        ordering = ["-started_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(status=ImportStatus.RUNNING, finished_at__isnull=True)
                    | Q(status__in=[ImportStatus.SUCCEEDED, ImportStatus.FAILED], finished_at__isnull=False)
                ),
                name="cc_import_status_finish",
            ),
            models.CheckConstraint(
                condition=Q(finished_at__isnull=True) | Q(finished_at__gte=F("started_at")),
                name="cc_import_time_order",
            ),
        ]

    def __str__(self):
        return f"{self.release.source_key} / {self.status}"


class ImportIssue(models.Model):
    """Sanitized quality finding. No raw sensitive rows or answers."""

    issue_id = models.BigAutoField(primary_key=True)
    import_run = models.ForeignKey(
        ImportRun, on_delete=models.PROTECT, related_name="issues"
    )
    source_file = models.ForeignKey(
        SourceFile, on_delete=models.PROTECT, related_name="issues", null=True, blank=True
    )
    source_row_or_locator = models.CharField(max_length=512, blank=True)
    rule = models.CharField(max_length=100)
    severity = models.CharField(max_length=10, choices=IssueSeverity.choices)
    sanitized_details = models.TextField(blank=True)
    disposition = models.CharField(
        max_length=15, choices=IssueDisposition.choices, default=IssueDisposition.OPEN
    )
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        db_table = "career_clarity_import_issues"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(severity__in=IssueSeverity.values), name="cc_issue_valid_severity"
            ),
            models.CheckConstraint(
                condition=Q(disposition__in=IssueDisposition.values),
                name="cc_issue_valid_disposition",
            ),
        ]

    def clean(self):
        super().clean()
        if self.source_file_id is not None and self.import_run_id is not None:
            file_release = SourceFile.objects.filter(pk=self.source_file_id).values_list(
                "release_id", flat=True
            ).first()
            run_release = ImportRun.objects.filter(pk=self.import_run_id).values_list(
                "release_id", flat=True
            ).first()
            if file_release is not None and run_release is not None and file_release != run_release:
                raise ValidationError({"source_file": "File and import run must belong to the same release."})

    def __str__(self):
        return f"{self.rule} ({self.severity})"


class KnowledgeSnapshot(models.Model):
    """Versioned reference collection; activation will be a separate service."""

    snapshot_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    curation_version = models.CharField(max_length=100)
    parser_versions = models.JSONField(default=dict, blank=True, validators=[validate_json_object])
    qa_status = models.CharField(max_length=10, choices=QAStatus.choices, default=QAStatus.DRAFT)
    qa_report = models.JSONField(default=dict, blank=True, validators=[validate_json_object])
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    activated_at = models.DateTimeField(null=True, blank=True, editable=False)
    superseded_at = models.DateTimeField(null=True, blank=True, editable=False)
    releases = models.ManyToManyField(
        SourceRelease, through="SnapshotRelease", related_name="knowledge_snapshots", blank=True
    )

    class Meta:
        db_table = "career_clarity_knowledge_snapshots"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(qa_status__in=QAStatus.values), name="cc_snapshot_valid_qa"
            ),
            models.CheckConstraint(
                condition=Q(activated_at__isnull=True) | Q(qa_status=QAStatus.PASSED),
                name="cc_snapshot_activation_passed",
            ),
            models.CheckConstraint(
                condition=Q(activated_at__isnull=True) | Q(activated_at__gte=F("created_at")),
                name="cc_snapshot_activation_order",
            ),
            models.CheckConstraint(
                condition=(
                    Q(superseded_at__isnull=True)
                    | (Q(activated_at__isnull=False) & Q(superseded_at__gte=F("activated_at")))
                ),
                name="cc_snapshot_superseded_order",
            ),
            models.UniqueConstraint(
                fields=["qa_status"],
                condition=Q(activated_at__isnull=False, superseded_at__isnull=True),
                name="cc_snapshot_one_active",
            ),
        ]

    def __str__(self):
        return f"{self.curation_version} ({self.qa_status})"


class SnapshotRelease(models.Model):
    """A particular permitted source release in a named snapshot role."""

    id = models.BigAutoField(primary_key=True)
    snapshot = models.ForeignKey(
        KnowledgeSnapshot, on_delete=models.PROTECT, related_name="snapshot_releases"
    )
    source_role = models.CharField(max_length=20, choices=SourceRole.choices)
    release = models.ForeignKey(
        SourceRelease, on_delete=models.PROTECT, related_name="snapshot_memberships"
    )

    class Meta:
        db_table = "career_clarity_snapshot_releases"
        ordering = ["snapshot_id", "source_role"]
        constraints = [
            models.UniqueConstraint(
                fields=["snapshot", "source_role"], name="cc_snapshot_role_unique"
            ),
            models.CheckConstraint(
                condition=Q(source_role__in=SourceRole.values), name="cc_snapshot_valid_role"
            ),
        ]

    def clean(self):
        super().clean()
        if self.release_id is not None:
            record = SourceRelease.objects.filter(pk=self.release_id).values(
                "source_key", "approval_state"
            ).first()
            if record is not None:
                if record["approval_state"] != ApprovalState.PERMITTED:
                    raise ValidationError({"release": "Only product-permitted releases may join a knowledge snapshot."})
                expected = ROLE_SOURCE_KEY.get(self.source_role)
                if expected and record["source_key"] != expected:
                    raise ValidationError({"source_role": f"This role requires source_key {expected}."})

    def __str__(self):
        return f"{self.snapshot.curation_version} / {self.source_role}"

from .occupation_models import Occupation

from .onet_reference_models import OnetElement, OnetScale

from .onet_profile_models import (
    OccupationInterestRating,
    InterestHighPoint,
    JobZoneReference,
    OccupationJobZone,
)

from .onet_attribute_models import (
    OnetCategory,
    OnetLevelAnchor,
    OccupationRating,
    OccupationCategoryRating,
    OccupationSoftwareExample,
    OccupationSurveyMetadata,
)

from .esco_models import (
    IscoGroup,
    EscoOccupation,
    EscoSkill,
    EscoSkillAlias,
    EscoOccupationSkill,
)

from .crosswalk_models import (
    CrosswalkRecord,
    CrosswalkResolution,
)

from .nco_models import (
    NcoOccupationReference,
    NcoPageEvidence,
)

from .assessment_models import (
    AssessmentVersion,
    AssessmentDimension,
    AssessmentItem,
    AssessmentOption,
    AssessmentScoringKey,
    AssessmentAttempt,
    AssessmentResponse,
    AssessmentResult,
    AssessmentDimensionScore,
)