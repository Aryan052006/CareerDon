"""Versioned, non-serving occupational attributes for Stage 2E/F."""
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.db.models import F, Q

from .onet_profile_models import ProfileRecord, OccupationRecord, MONTH_VALIDATOR

RATING_KINDS = ("essential_skills", "transferable_skills", "abilities", "knowledge")
CATEGORY_KINDS = ("education", "training_and_experience")


def file_constraints(prefix):
    return [
        models.UniqueConstraint(fields=["source_file", "source_row"], name=f"cc_{prefix}_file_row_unique"),
        models.CheckConstraint(condition=Q(source_row__gte=2), name=f"cc_{prefix}_source_row"),
    ]


class ElementScaleRecord(ProfileRecord):
    element = models.ForeignKey("career_clarity.OnetElement", on_delete=models.PROTECT,
                                related_name="%(class)s_records")
    scale = models.ForeignKey("career_clarity.OnetScale", on_delete=models.PROTECT,
                              related_name="%(class)s_records")

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        try:
            if self.element_id and self.scale_id:
                if self.element.onet_release_id != self.scale.onet_release_id:
                    raise ValidationError("Element and scale releases must agree.")
                self.check_source(self.element.onet_release_id, self.source_filename)
        except ObjectDoesNotExist:
            pass


class OnetCategory(ElementScaleRecord):
    rating_kind = models.CharField(max_length=32, choices=[(x, x) for x in CATEGORY_KINDS])
    category_code = models.PositiveSmallIntegerField()
    description = models.TextField()

    @property
    def source_filename(self):
        return f"{self.rating_kind}_categories.csv"

    class Meta:
        db_table = "career_clarity_category_reference"
        constraints = file_constraints("cat_ref") + [
            models.UniqueConstraint(fields=["rating_kind", "element", "scale", "category_code"],
                                    name="cc_category_natural_unique"),
            models.CheckConstraint(condition=Q(rating_kind__in=CATEGORY_KINDS), name="cc_category_kind_valid"),
        ]


class OnetLevelAnchor(ElementScaleRecord):
    source_filename = "level_scale_anchors.csv"
    anchor_value = models.PositiveSmallIntegerField()
    description = models.TextField()

    class Meta:
        db_table = "career_clarity_onet_level_anchors"
        constraints = file_constraints("anchor") + [
            models.UniqueConstraint(fields=["element", "scale", "anchor_value"], name="cc_anchor_natural_unique"),
            models.CheckConstraint(condition=Q(anchor_value__lte=7), name="cc_anchor_range"),
        ]

    def clean(self):
        super().clean()
        try:
            if self.scale_id and self.scale.scale_id != "LV":
                raise ValidationError("Level anchor requires LV scale.")
        except ObjectDoesNotExist:
            pass


class RatingBase(OccupationRecord):
    element = models.ForeignKey("career_clarity.OnetElement", on_delete=models.PROTECT,
                                related_name="%(class)s_records")
    scale = models.ForeignKey("career_clarity.OnetScale", on_delete=models.PROTECT,
                              related_name="%(class)s_records")
    rating_kind = models.CharField(max_length=32)
    value = models.DecimalField(max_digits=8, decimal_places=2)
    sample_size = models.PositiveIntegerField(null=True, blank=True)
    standard_error = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    lower_ci = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    upper_ci = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    recommend_suppress = models.BooleanField(null=True, blank=True)

    @property
    def SOURCE_FILENAME(self):
        return f"{self.rating_kind}.csv"

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        try:
            if self.occupation_id and self.element_id and self.scale_id:
                release = self.occupation.onet_release_id
                if self.element.onet_release_id != release or self.scale.onet_release_id != release:
                    raise ValidationError("Rating references must belong to one release.")
                if self.value is not None and not self.scale.minimum <= self.value <= self.scale.maximum:
                    raise ValidationError("Rating value is outside the registered scale.")
        except ObjectDoesNotExist:
            pass


def rating_constraints(prefix, kinds):
    return file_constraints(prefix) + [
        models.CheckConstraint(condition=Q(rating_kind__in=kinds), name=f"cc_{prefix}_kind_valid"),
        models.CheckConstraint(condition=Q(standard_error__isnull=True) | Q(standard_error__gte=0),
                               name=f"cc_{prefix}_se_nonnegative"),
        models.CheckConstraint(condition=Q(lower_ci__isnull=True) | Q(upper_ci__isnull=True) |
                               Q(lower_ci__lte=F("upper_ci")), name=f"cc_{prefix}_ci_order"),
    ]


class OccupationRating(RatingBase):
    not_relevant = models.BooleanField(null=True, blank=True)

    class Meta:
        db_table = "career_clarity_occupation_ratings"
        constraints = rating_constraints("rating", RATING_KINDS) + [
            models.UniqueConstraint(fields=["occupation", "rating_kind", "element", "scale"],
                                    name="cc_rating_natural_unique"),
            models.CheckConstraint(condition=Q(value__gte=0, value__lte=7),
                                   name="cc_rating_outer_range"),
        ]

    def clean(self):
        super().clean()
        try:
            if self.scale_id and self.scale.scale_id not in ("IM", "LV"):
                raise ValidationError("Use importance or level scale for this rating.")
        except ObjectDoesNotExist:
            pass


class OccupationCategoryRating(RatingBase):
    category = models.ForeignKey(OnetCategory, on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="ratings")

    class Meta:
        db_table = "career_clarity_occupation_category_ratings"
        constraints = rating_constraints("cat_rating", CATEGORY_KINDS) + [
            models.UniqueConstraint(fields=["occupation", "rating_kind", "element", "scale", "category"],
                                    nulls_distinct=False, name="cc_cat_rating_natural_unique"),
            models.CheckConstraint(condition=Q(value__gte=0, value__lte=100), name="cc_cat_rating_percent_range"),
        ]

    def clean(self):
        super().clean()
        try:
            if self.category_id and (self.category.element_id != self.element_id
                                     or self.category.scale_id != self.scale_id
                                     or self.category.rating_kind != self.rating_kind):
                raise ValidationError("Category must match the rating kind, element and scale.")
        except ObjectDoesNotExist:
            pass


class OccupationSoftwareExample(ProfileRecord):
    occupation = models.ForeignKey("career_clarity.Occupation", on_delete=models.PROTECT,
                                   related_name="software_examples")
    element = models.ForeignKey("career_clarity.OnetElement", on_delete=models.PROTECT,
                                related_name="software_examples")
    workplace_example = models.CharField(max_length=200)
    hot_technology = models.BooleanField(null=True, blank=True)
    in_demand = models.BooleanField(null=True, blank=True)

    class Meta:
        db_table = "career_clarity_occupation_software_examples"
        constraints = file_constraints("software") + [
            models.UniqueConstraint(fields=["occupation", "element", "workplace_example"],
                                    name="cc_software_natural_unique"),
            models.CheckConstraint(condition=~Q(workplace_example=""), name="cc_software_nonempty"),
        ]

    def clean(self):
        super().clean()
        try:
            if self.occupation_id and self.element_id:
                if self.occupation.onet_release_id != self.element.onet_release_id:
                    raise ValidationError("Software element must come from the occupation release.")
                self.check_source(self.occupation.onet_release_id, "software_skills.csv")
        except ObjectDoesNotExist:
            pass


class OccupationSurveyMetadata(ProfileRecord):
    occupation = models.ForeignKey("career_clarity.Occupation", on_delete=models.PROTECT,
                                   related_name="survey_metadata")
    item = models.TextField()
    response = models.TextField(blank=True, default="")
    sample_size = models.PositiveIntegerField(null=True, blank=True)
    percent = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    raw_date = models.CharField(max_length=7, validators=[MONTH_VALIDATOR])

    class Meta:
        db_table = "career_clarity_occupation_survey_metadata"
        constraints = file_constraints("survey_metadata") + [
            models.CheckConstraint(condition=Q(percent__isnull=True) | Q(percent__gte=0, percent__lte=100),
                                   name="cc_survey_percent_range"),
        ]

    def clean(self):
        super().clean()
        try:
            if self.occupation_id:
                self.check_source(self.occupation.onet_release_id, "occupation_level_metadata.csv")
        except ObjectDoesNotExist:
            pass
