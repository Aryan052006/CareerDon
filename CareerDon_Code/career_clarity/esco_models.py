"""Versioned ESCO master, alias and occupation-skill records (internal staging)."""
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.db.models import Q


class EscoRecord(models.Model):
    id = models.BigAutoField(primary_key=True)
    esco_release = models.ForeignKey("career_clarity.SourceRelease", on_delete=models.PROTECT,
                                     related_name="%(class)s_records")
    source_file = models.ForeignKey("career_clarity.SourceFile", on_delete=models.PROTECT,
                                    related_name="%(class)s_records")
    source_row = models.PositiveBigIntegerField()
    SOURCE_FILENAME = ""

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        try:
            if self.esco_release_id and self.esco_release.source_key != "esco":
                raise ValidationError("Use an ESCO source release.")
            if self.source_file_id and (self.source_file.release_id != self.esco_release_id or
                                       self.source_file.file_name != self.SOURCE_FILENAME):
                raise ValidationError("Use the corresponding source file and release.")
        except ObjectDoesNotExist:
            pass

    def check_related_release(self, field):
        try:
            obj = getattr(self, field)
            if obj is not None and obj.esco_release_id != self.esco_release_id:
                raise ValidationError(f"{field} must belong to the same ESCO release.")
        except ObjectDoesNotExist:
            pass


def base_constraints(prefix, distinct_row=True):
    out = [models.CheckConstraint(condition=Q(source_row__gte=2), name=f"cc_{prefix}_source_row")]
    if distinct_row:
        out += [models.UniqueConstraint(fields=["source_file", "source_row"], name=f"cc_{prefix}_file_row")]
    return out


def concept_constraints(prefix):
    return base_constraints(prefix) + [
        models.UniqueConstraint(fields=["esco_release", "uri"], name=f"cc_{prefix}_uri_unique"),
        models.CheckConstraint(condition=~Q(uri="") & ~Q(label=""), name=f"cc_{prefix}_nonempty"),
        models.CheckConstraint(condition=Q(status="released"), name=f"cc_{prefix}_released"),
    ]


class EscoConcept(EscoRecord):
    uri = models.CharField(max_length=150)
    label = models.TextField()
    description = models.TextField()
    status = models.CharField(max_length=32)
    # Complete original canonical CSV fields, including notes, labels and original date text.
    raw_fields = models.JSONField(default=dict)

    class Meta:
        abstract = True


class IscoGroup(EscoConcept):
    SOURCE_FILENAME = "ISCOGroups_en.csv"
    code = models.CharField(max_length=4)

    class Meta:
        db_table = "career_clarity_isco_groups"
        constraints = concept_constraints("isco") + [
            models.UniqueConstraint(fields=["esco_release", "code"], name="cc_isco_code_unique"),
            models.CheckConstraint(condition=Q(code__regex=r"^[0-9]{1,4}$"), name="cc_isco_code_valid"),
        ]


class EscoOccupation(EscoConcept):
    SOURCE_FILENAME = "occupations_en.csv"
    occupation_code = models.CharField(max_length=32)
    isco_group = models.ForeignKey(IscoGroup, on_delete=models.PROTECT, related_name="esco_occupations")
    modified_date = models.DateTimeField()

    class Meta:
        db_table = "career_clarity_esco_occupations"
        constraints = concept_constraints("esco_occ")

    def clean(self):
        super().clean()
        self.check_related_release("isco_group")


class EscoSkill(EscoConcept):
    SOURCE_FILENAME = "skills_en.csv"
    skill_type = models.CharField(max_length=32, null=True, blank=True)
    reuse_level = models.CharField(max_length=32, null=True, blank=True)
    modified_date = models.DateTimeField()

    class Meta:
        db_table = "career_clarity_esco_skills"
        constraints = concept_constraints("esco_skill") + [
            models.CheckConstraint(condition=Q(skill_type__isnull=True) | Q(skill_type__in=["knowledge", "skill/competence"]), name="cc_esco_skill_type"),
            models.CheckConstraint(condition=Q(reuse_level__isnull=True) | Q(reuse_level__in=["cross-sector", "occupation-specific", "sector-specific", "transversal"]), name="cc_esco_skill_reuse"),
        ]


class EscoSkillAlias(EscoRecord):
    SOURCE_FILENAME = "skills_en.csv"
    skill = models.ForeignKey(EscoSkill, on_delete=models.PROTECT, related_name="aliases")
    alias_text = models.CharField(max_length=255)
    alias_kind = models.CharField(max_length=12, choices=[("alternate", "Alternate"), ("hidden", "Hidden")])

    class Meta:
        db_table = "career_clarity_esco_skill_aliases"
        constraints = base_constraints("esco_alias", distinct_row=False) + [
            models.UniqueConstraint(fields=["skill", "alias_kind", "alias_text"], name="cc_esco_alias_unique"),
            models.CheckConstraint(condition=Q(alias_kind__in=["alternate", "hidden"]) & ~Q(alias_text=""), name="cc_esco_alias_valid"),
        ]

    def clean(self):
        super().clean()
        self.check_related_release("skill")


class EscoOccupationSkill(EscoRecord):
    SOURCE_FILENAME = "occupationSkillRelations_en.csv"
    occupation = models.ForeignKey(EscoOccupation, on_delete=models.PROTECT, related_name="skill_links")
    skill = models.ForeignKey(EscoSkill, on_delete=models.PROTECT, related_name="occupation_links")
    relation_type = models.CharField(max_length=12, choices=[("essential", "Essential"), ("optional", "Optional")])
    source_skill_type = models.CharField(max_length=32, null=True, blank=True)
    source_occupation_label = models.TextField()
    source_skill_label = models.TextField()

    class Meta:
        db_table = "career_clarity_esco_occupation_skills"
        constraints = base_constraints("esco_link") + [
            models.UniqueConstraint(fields=["occupation", "skill"], name="cc_esco_link_unique"),
            models.CheckConstraint(condition=Q(relation_type__in=["essential", "optional"]), name="cc_esco_link_relation"),
            models.CheckConstraint(condition=Q(source_skill_type__isnull=True) | Q(source_skill_type__in=["knowledge", "skill/competence"]), name="cc_esco_link_skill_type"),
        ]

    def clean(self):
        super().clean()
        self.check_related_release("occupation")
        self.check_related_release("skill")
        try:
            if self.skill_id and self.source_skill_type != self.skill.skill_type:
                raise ValidationError("Source skill type must agree with the master.")
            if self.occupation_id and self.source_occupation_label != self.occupation.label:
                raise ValidationError("Source occupation label must agree with the master.")
            if self.skill_id and self.source_skill_label != self.skill.label:
                raise ValidationError("Source skill label must agree with the master.")
        except ObjectDoesNotExist:
            pass
