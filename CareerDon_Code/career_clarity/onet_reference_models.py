"""Release-scoped O*NET element and scale lookup models."""
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q


class OnetReferenceBase(models.Model):
    id = models.BigAutoField(primary_key=True)
    onet_release = models.ForeignKey(
        "career_clarity.SourceRelease", on_delete=models.PROTECT,
        related_name="%(class)s_records",
    )
    source_file = models.ForeignKey(
        "career_clarity.SourceFile", on_delete=models.PROTECT,
        related_name="%(class)s_records",
    )
    source_row = models.PositiveBigIntegerField(validators=[MinValueValidator(2)])
    label = models.TextField()

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        if not self.label.strip():
            raise ValidationError({"label": "Label cannot be blank."})
        release_model = self._meta.get_field("onet_release").remote_field.model
        file_model = self._meta.get_field("source_file").remote_field.model
        release_key = release_model.objects.filter(pk=self.onet_release_id).values_list(
            "source_key", flat=True
        ).first() if self.onet_release_id else None
        if release_key is not None and release_key != "onet_database":
            raise ValidationError({"onet_release": "An O*NET database release is required."})
        if self.source_file_id and self.onet_release_id:
            file_record = file_model.objects.filter(pk=self.source_file_id).values(
                "release_id", "file_name"
            ).first()
            if file_record and (file_record["release_id"] != self.onet_release_id
                                or file_record["file_name"] != self.SOURCE_FILENAME):
                raise ValidationError({"source_file": "Use the reference file of this O*NET release."})


class OnetElement(OnetReferenceBase):
    SOURCE_FILENAME = "content_model_reference.csv"
    element_id = models.CharField(max_length=128, validators=[RegexValidator(r"^\S+$")])
    description = models.TextField(blank=True, default="")

    class Meta:
        db_table = "career_clarity_onet_elements"
        ordering = ["onet_release_id", "element_id"]
        constraints = [
            models.UniqueConstraint(fields=["onet_release", "element_id"], name="cc_element_release_id_unique"),
            models.UniqueConstraint(fields=["source_file", "source_row"], name="cc_element_file_row_unique"),
            models.CheckConstraint(condition=~Q(element_id="") & ~Q(label=""), name="cc_element_nonempty"),
            models.CheckConstraint(condition=Q(source_row__gte=2), name="cc_element_source_row"),
        ]

    def __str__(self):
        return f"{self.element_id} — {self.label}"


class OnetScale(OnetReferenceBase):
    SOURCE_FILENAME = "scales_reference.csv"
    scale_id = models.CharField(max_length=32, validators=[RegexValidator(r"^\S+$")])
    minimum = models.DecimalField(max_digits=18, decimal_places=6)
    maximum = models.DecimalField(max_digits=18, decimal_places=6)

    class Meta:
        db_table = "career_clarity_onet_scales"
        ordering = ["onet_release_id", "scale_id"]
        constraints = [
            models.UniqueConstraint(fields=["onet_release", "scale_id"], name="cc_scale_release_id_unique"),
            models.UniqueConstraint(fields=["source_file", "source_row"], name="cc_scale_file_row_unique"),
            models.CheckConstraint(condition=~Q(scale_id="") & ~Q(label=""), name="cc_scale_nonempty"),
            models.CheckConstraint(condition=Q(minimum__lte=F("maximum")), name="cc_scale_ordered_range"),
            models.CheckConstraint(condition=Q(source_row__gte=2), name="cc_scale_source_row"),
        ]

    def __str__(self):
        return f"{self.scale_id} — {self.label}"
