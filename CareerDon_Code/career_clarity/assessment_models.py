"""Versioned assessment foundation. Attempts are synthetic-only until platform integration."""
import uuid
from django.db import models
from django.db.models import Q,F
from django.core.exceptions import ValidationError
from django.utils import timezone


class AssessmentVersion(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    instrument_key=models.CharField(max_length=64)
    version_tag=models.CharField(max_length=64)
    language=models.CharField(max_length=35,default="en")
    scoring_version=models.CharField(max_length=64)
    title=models.CharField(max_length=200)
    source_release=models.ForeignKey("career_clarity.SourceRelease",on_delete=models.PROTECT,related_name="assessment_versions")
    source_pdf=models.ForeignKey("career_clarity.SourceFile",on_delete=models.PROTECT,related_name="assessment_pdf_versions")
    source_bank=models.ForeignKey("career_clarity.SourceFile",on_delete=models.PROTECT,related_name="assessment_bank_versions")
    review_state=models.CharField(max_length=20,default="internal",choices=[("internal","Internal only"),("retired","Retired")])

    class Meta:
        db_table="career_clarity_assessment_versions"
        constraints=[models.UniqueConstraint(fields=["instrument_key","version_tag","language"],name="cc_assess_version_unique"),
                     models.CheckConstraint(condition=Q(review_state__in=["internal","retired"]),name="cc_assess_version_review")]


class AssessmentDimension(models.Model):
    id=models.BigAutoField(primary_key=True)
    version=models.ForeignKey(AssessmentVersion,on_delete=models.PROTECT,related_name="dimensions")
    code=models.CharField(max_length=32)
    name=models.CharField(max_length=100)
    position=models.PositiveSmallIntegerField()
    item_count=models.PositiveSmallIntegerField()
    minimum=models.SmallIntegerField()
    maximum=models.SmallIntegerField()
    class Meta:
        db_table="career_clarity_assessment_dimensions"
        constraints=[models.UniqueConstraint(fields=["version","code"],name="cc_assess_dimension_unique"),
                     models.UniqueConstraint(fields=["version","position"],name="cc_assess_dim_position"),
                     models.CheckConstraint(condition=Q(position__gte=1,item_count__gte=1,maximum__gt=F("minimum")),name="cc_assess_dim_range")]


class AssessmentItem(models.Model):
    id=models.BigAutoField(primary_key=True)
    version=models.ForeignKey(AssessmentVersion,on_delete=models.PROTECT,related_name="items")
    dimension=models.ForeignKey(AssessmentDimension,on_delete=models.PROTECT,related_name="items")
    item_number=models.PositiveSmallIntegerField()
    prompt=models.TextField()
    printed_page=models.PositiveSmallIntegerField(null=True,blank=True)
    class Meta:
        db_table="career_clarity_assessment_items"
        constraints=[models.UniqueConstraint(fields=["version","item_number"],name="cc_assess_item_unique"),
                     models.CheckConstraint(condition=Q(item_number__gte=1)&~Q(prompt=""),name="cc_assess_item_valid")]
    def clean(self):
        super().clean()
        if self.dimension_id and self.dimension.version_id!=self.version_id: raise ValidationError("Item dimension/version mismatch.")


class AssessmentOption(models.Model):
    id=models.BigAutoField(primary_key=True)
    item=models.ForeignKey(AssessmentItem,on_delete=models.PROTECT,related_name="options")
    option_code=models.CharField(max_length=32)
    label=models.CharField(max_length=250)
    position=models.PositiveSmallIntegerField()
    raw_value=models.SmallIntegerField(null=True,blank=True)
    class Meta:
        db_table="career_clarity_assessment_options"
        constraints=[models.UniqueConstraint(fields=["item","option_code"],name="cc_assess_option_unique"),
                     models.UniqueConstraint(fields=["item","position"],name="cc_assess_option_position"),
                     models.CheckConstraint(condition=Q(position__gte=1)&~Q(label=""),name="cc_assess_option_valid")]


class AssessmentScoringKey(models.Model):
    id=models.BigAutoField(primary_key=True)
    item=models.OneToOneField(AssessmentItem,on_delete=models.PROTECT,related_name="scoring_key")
    method=models.CharField(max_length=32)
    # Stage 6 only direct sums; later adapters must validate their own methods/parameters.
    parameters=models.JSONField(default=dict,blank=True)
    class Meta:
        db_table="career_clarity_assessment_scoring_keys"


class AssessmentAttempt(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    version=models.ForeignKey(AssessmentVersion,on_delete=models.PROTECT,related_name="attempts")
    mode=models.CharField(max_length=20,default="synthetic",choices=[("synthetic","Synthetic test only")])
    status=models.CharField(max_length=16,default="in_progress",choices=[("in_progress","In progress"),("scored","Scored")])
    started_at=models.DateTimeField(default=timezone.now)
    scored_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        db_table="career_clarity_assessment_attempts"
        constraints=[models.CheckConstraint(condition=Q(mode="synthetic"),name="cc_assess_synthetic_only"),
                     models.CheckConstraint(condition=Q(status="in_progress",scored_at__isnull=True)|Q(status="scored",scored_at__isnull=False,scored_at__gte=F("started_at")),name="cc_assess_attempt_state")]


class AssessmentResponse(models.Model):
    id=models.BigAutoField(primary_key=True)
    attempt=models.ForeignKey(AssessmentAttempt,on_delete=models.PROTECT,related_name="responses")
    item=models.ForeignKey(AssessmentItem,on_delete=models.PROTECT)
    option=models.ForeignKey(AssessmentOption,on_delete=models.PROTECT,null=True,blank=True)
    state=models.CharField(max_length=12,choices=[("answered","Answered"),("skipped","Skipped")])
    class Meta:
        db_table="career_clarity_assessment_responses"
        constraints=[models.UniqueConstraint(fields=["attempt","item"],name="cc_assess_response_unique"),
                     models.CheckConstraint(condition=Q(state="answered",option__isnull=False)|Q(state="skipped",option__isnull=True),name="cc_assess_response_state")]
    def clean(self):
        super().clean()
        if self.attempt_id and self.item_id and self.attempt.version_id!=self.item.version_id: raise ValidationError("Wrong item version.")
        if self.option_id and self.option.item_id!=self.item_id: raise ValidationError("Option belongs to another item.")


class AssessmentResult(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    attempt=models.OneToOneField(AssessmentAttempt,on_delete=models.PROTECT,related_name="result")
    scoring_version=models.CharField(max_length=64)
    input_hash=models.CharField(max_length=64)
    status=models.CharField(max_length=24)
    summary=models.JSONField(default=dict)
    created_at=models.DateTimeField(default=timezone.now)
    class Meta:
        db_table="career_clarity_assessment_results"
        constraints=[models.CheckConstraint(condition=Q(input_hash__regex=r"^[0-9a-f]{64}$"),name="cc_assess_result_hash")]


class AssessmentDimensionScore(models.Model):
    id=models.BigAutoField(primary_key=True)
    result=models.ForeignKey(AssessmentResult,on_delete=models.PROTECT,related_name="dimension_scores")
    dimension=models.ForeignKey(AssessmentDimension,on_delete=models.PROTECT)
    answered_count=models.PositiveSmallIntegerField()
    raw_score=models.SmallIntegerField()
    class Meta:
        db_table="career_clarity_assessment_dimension_scores"
        constraints=[models.UniqueConstraint(fields=["result","dimension"],name="cc_assess_result_dim_unique")]
