"""Immutable crosswalk rows and version-specific technical resolutions."""
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.db.models import Q
from .services.crosswalk_parser import RELATIONS


class CrosswalkRecord(models.Model):
    id = models.BigAutoField(primary_key=True)
    crosswalk_release = models.ForeignKey("career_clarity.SourceRelease", on_delete=models.PROTECT, related_name="crosswalk_records")
    source_file = models.ForeignKey("career_clarity.SourceFile", on_delete=models.PROTECT, related_name="crosswalk_records")
    source_row = models.PositiveBigIntegerField()
    onet_code = models.CharField(max_length=10)
    onet_title = models.TextField()
    onet_description = models.TextField()
    target_uri = models.CharField(max_length=150)
    target_title = models.TextField()
    target_description = models.TextField()
    relation = models.CharField(max_length=12, choices=[(x,x) for x in RELATIONS])
    target_kind = models.CharField(max_length=12, choices=[("occupation","Occupation"),("group","ISCO group")])

    class Meta:
        db_table = "career_clarity_crosswalk_records"
        constraints = [
            models.UniqueConstraint(fields=["crosswalk_release", "onet_code", "target_uri"], name="cc_crosswalk_pair_unique"),
            models.UniqueConstraint(fields=["source_file", "source_row"], name="cc_crosswalk_source_row_unique"),
            models.CheckConstraint(condition=Q(source_row__gte=18), name="cc_crosswalk_row_valid"),
            models.CheckConstraint(condition=Q(onet_code__regex=r"^[0-9]{2}-[0-9]{4}\.[0-9]{2}$"), name="cc_crosswalk_code_valid"),
            models.CheckConstraint(condition=(Q(relation="exactISCO", target_kind="group") | Q(relation__in=[x for x in RELATIONS if x != "exactISCO"], target_kind="occupation")), name="cc_crosswalk_relation_kind"),
        ]

    def clean(self):
        super().clean()
        try:
            if self.crosswalk_release_id and self.crosswalk_release.source_key != "onet_esco_crosswalk":
                raise ValidationError("Use a crosswalk source release.")
            if self.source_file_id and self.source_file.release_id != self.crosswalk_release_id:
                raise ValidationError("Crosswalk file release mismatch.")
        except ObjectDoesNotExist:
            pass


class CrosswalkResolution(models.Model):
    id = models.BigAutoField(primary_key=True)
    raw_record = models.ForeignKey(CrosswalkRecord, on_delete=models.PROTECT, related_name="resolutions")
    onet_release = models.ForeignKey("career_clarity.SourceRelease", on_delete=models.PROTECT, related_name="crosswalk_onet_resolutions")
    esco_release = models.ForeignKey("career_clarity.SourceRelease", on_delete=models.PROTECT, related_name="crosswalk_esco_resolutions")
    onet_occupation = models.ForeignKey("career_clarity.Occupation", on_delete=models.PROTECT, null=True, blank=True, related_name="crosswalk_resolutions")
    esco_occupation = models.ForeignKey("career_clarity.EscoOccupation", on_delete=models.PROTECT, null=True, blank=True, related_name="crosswalk_resolutions")
    isco_group = models.ForeignKey("career_clarity.IscoGroup", on_delete=models.PROTECT, null=True, blank=True, related_name="crosswalk_resolutions")
    target_kind = models.CharField(max_length=12, choices=[("occupation","Occupation"),("group","ISCO group")])
    is_valid = models.BooleanField(default=False)
    mapping_status = models.CharField(max_length=24, choices=[(x,x) for x in ("unique_exact","ambiguous_exact","non_exact","isco_group","unresolved")])
    reason = models.CharField(max_length=150)
    review_status = models.CharField(max_length=12, choices=[(x,x) for x in ("pending","blocked","approved","rejected")], default="pending")
    reviewed_by = models.CharField(max_length=150, blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True, default="")

    class Meta:
        db_table = "career_clarity_crosswalk_resolutions"
        constraints = [
            models.UniqueConstraint(fields=["raw_record", "onet_release", "esco_release"], name="cc_crosswalk_resolution_unique"),
            models.CheckConstraint(condition=(Q(target_kind="occupation", isco_group__isnull=True) | Q(target_kind="group", esco_occupation__isnull=True)), name="cc_crosswalk_target_type"),
            models.CheckConstraint(condition=(Q(is_valid=True, onet_occupation__isnull=False) & (Q(target_kind="occupation", esco_occupation__isnull=False, mapping_status__in=["unique_exact","ambiguous_exact","non_exact"]) | Q(target_kind="group", isco_group__isnull=False, mapping_status="isco_group")) | Q(is_valid=False, mapping_status="unresolved") & (Q(onet_occupation__isnull=True) | Q(target_kind="occupation", esco_occupation__isnull=True) | Q(target_kind="group", isco_group__isnull=True))), name="cc_crosswalk_resolution_valid"),
            models.CheckConstraint(condition=(Q(is_valid=False, review_status="blocked") | Q(is_valid=True, review_status__in=["pending","approved","rejected"])), name="cc_crosswalk_review_state"),
            models.CheckConstraint(condition=(~Q(review_status="approved") | Q(is_valid=True, mapping_status__in=["unique_exact","ambiguous_exact"])), name="cc_crosswalk_approved_exact"),
            models.CheckConstraint(condition=(~Q(review_status__in=["approved","rejected"]) | (Q(reviewed_at__isnull=False) & ~Q(reviewed_by="") & ~Q(review_notes=""))), name="cc_crosswalk_review_evidence"),
        ]

    def clean(self):
        super().clean()
        try:
            r = self.raw_record
            if self.target_kind != r.target_kind:
                raise ValidationError("Resolution target kind mismatch.")
            if self.onet_release_id and self.onet_release.source_key != "onet_database":
                raise ValidationError("Use an O*NET release.")
            if self.esco_release_id and self.esco_release.source_key != "esco":
                raise ValidationError("Use an ESCO release.")
            if self.onet_occupation_id and (self.onet_occupation.onet_release_id != self.onet_release_id or self.onet_occupation.onet_code != r.onet_code):
                raise ValidationError("Resolved O*NET identity or release mismatch.")
            for obj in (self.esco_occupation, self.isco_group):
                if obj is not None and (obj.esco_release_id != self.esco_release_id or obj.uri != r.target_uri):
                    raise ValidationError("Resolved ESCO identity or release mismatch.")
            if self.mapping_status in ("unique_exact","ambiguous_exact") and r.relation != "exactMatch":
                raise ValidationError("Exact mapping status requires raw exactMatch.")
        except ObjectDoesNotExist:
            pass
