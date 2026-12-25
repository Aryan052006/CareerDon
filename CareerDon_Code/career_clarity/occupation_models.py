"""Stage 2A: release-scoped O*NET occupation master (non-serving)."""
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q


class Occupation(models.Model):
    id = models.BigAutoField(primary_key=True)
    onet_release = models.ForeignKey(
        "career_clarity.SourceRelease", on_delete=models.PROTECT,
        related_name="onet_occupations",
    )
    onet_code = models.CharField(
        max_length=10,
        validators=[RegexValidator(r"^[0-9]{2}-[0-9]{4}\.[0-9]{2}$")],
    )
    title = models.TextField()
    description = models.TextField()
    source_file = models.ForeignKey(
        "career_clarity.SourceFile", on_delete=models.PROTECT,
        related_name="occupation_records",
    )
    # Logical CSV record number, including header as record 1.
    source_row = models.PositiveBigIntegerField(validators=[MinValueValidator(2)])

    class Meta:
        db_table = "career_clarity_occupations"
        ordering = ["onet_release_id", "onet_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["onet_release", "onet_code"],
                name="cc_occ_release_code_unique",
            ),
            models.UniqueConstraint(
                fields=["source_file", "source_row"],
                name="cc_occ_file_row_unique",
            ),
            models.CheckConstraint(
                condition=Q(onet_code__regex=r"^[0-9]{2}-[0-9]{4}\.[0-9]{2}$"),
                name="cc_occ_code_format",
            ),
            models.CheckConstraint(
                condition=~Q(title="") & ~Q(description=""),
                name="cc_occ_nonempty_text",
            ),
            models.CheckConstraint(
                condition=Q(source_row__gte=2), name="cc_occ_source_row_valid",
            ),
        ]

    def clean(self):
        super().clean()
        if not self.title.strip() or not self.description.strip():
            raise ValidationError("Occupation title and description must not be blank.")
        if self.onet_release_id:
            release = type(self)._meta.get_field("onet_release").remote_field.model
            source_key = release.objects.filter(pk=self.onet_release_id).values_list(
                "source_key", flat=True
            ).first()
            if source_key is not None and source_key != "onet_database":
                raise ValidationError({"onet_release": "An O*NET database release is required."})
        if self.source_file_id and self.onet_release_id:
            file_model = type(self)._meta.get_field("source_file").remote_field.model
            record = file_model.objects.filter(pk=self.source_file_id).values(
                "release_id", "file_name"
            ).first()
            if record and (
                record["release_id"] != self.onet_release_id
                or record["file_name"] != "occupation_data.csv"
            ):
                raise ValidationError({"source_file": "Use the occupation master file of this release."})

    def __str__(self):
        return f"{self.onet_code} — {self.title}"
