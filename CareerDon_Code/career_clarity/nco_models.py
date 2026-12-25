"""NCO code occurrence index; no text, equivalence, or product approval."""
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.db.models import F,Q
from .services.nco_parser import SECTIONS,INDEX_NAME,pdf_name


class NcoOccupationReference(models.Model):
    id=models.BigAutoField(primary_key=True)
    nco_release=models.ForeignKey("career_clarity.SourceRelease",on_delete=models.PROTECT,related_name="nco_references")
    source_file=models.ForeignKey("career_clarity.SourceFile",on_delete=models.PROTECT,related_name="nco_index_rows")
    source_row=models.PositiveBigIntegerField()
    nco_code=models.CharField(max_length=9)
    isco_family=models.CharField(max_length=4,db_index=True)
    coverage=models.CharField(max_length=16,choices=[("all_sections","All three sections"),("needs_review","Missing section evidence")])

    class Meta:
        db_table="career_clarity_nco_references"
        constraints=[
            models.UniqueConstraint(fields=["nco_release","nco_code"],name="cc_nco_code_unique"),
            models.UniqueConstraint(fields=["source_file","source_row"],name="cc_nco_index_row_unique"),
            models.CheckConstraint(condition=Q(source_row__gte=2),name="cc_nco_row_valid"),
            models.CheckConstraint(condition=Q(nco_code__regex=r"^[1-9][0-9]{3}\.[0-9]{4}$"),name="cc_nco_code_valid"),
            models.CheckConstraint(condition=Q(isco_family__regex=r"^[1-9][0-9]{3}$"),name="cc_nco_family_valid"),
            models.CheckConstraint(condition=Q(coverage__in=["all_sections","needs_review"]),name="cc_nco_coverage_valid"),
        ]

    def clean(self):
        super().clean()
        if self.isco_family!=self.nco_code[:4]:
            raise ValidationError("Family must equal the first four code digits.")
        try:
            if self.nco_release.source_key!="nco" or self.source_file.release_id!=self.nco_release_id or self.source_file.file_name!=INDEX_NAME:
                raise ValidationError("NCO index source/release mismatch.")
        except ObjectDoesNotExist:
            pass


class NcoPageEvidence(models.Model):
    id=models.BigAutoField(primary_key=True)
    reference=models.ForeignKey(NcoOccupationReference,on_delete=models.PROTECT,related_name="page_evidence")
    source_file=models.ForeignKey("career_clarity.SourceFile",on_delete=models.PROTECT,related_name="nco_page_evidence")
    section=models.CharField(max_length=20,choices=[(s,s) for s in SECTIONS])
    volume=models.CharField(max_length=4,choices=[(v,v) for v in ("I","II-A","II-B")])
    pdf_page=models.PositiveSmallIntegerField()
    printed_page=models.PositiveSmallIntegerField()

    class Meta:
        db_table="career_clarity_nco_page_evidence"
        constraints=[
            models.UniqueConstraint(fields=["reference","section"],name="cc_nco_section_unique"),
            models.CheckConstraint(condition=Q(pdf_page=F("printed_page")+12),name="cc_nco_page_offset"),
            models.CheckConstraint(condition=(Q(section="concordance",volume="I",pdf_page__range=(45,250)) |
                                               Q(section="alphabetical_index",volume="I",pdf_page__range=(251,383)) |
                                               Q(section="description_a",volume="II-A",pdf_page__range=(13,585)) |
                                               Q(section="description_b",volume="II-B",pdf_page__range=(13,579))),name="cc_nco_section_page"),
        ]

    def clean(self):
        super().clean()
        try:
            if self.source_file.release_id!=self.reference.nco_release_id or self.source_file.file_name!=pdf_name(self.volume):
                raise ValidationError("NCO page evidence source/release mismatch.")
            if self.section.startswith("description") and self.volume!=("II-A" if self.reference.nco_code[:1] in "12345" else "II-B"):
                raise ValidationError("NCO description volume mismatch.")
        except ObjectDoesNotExist:
            pass
