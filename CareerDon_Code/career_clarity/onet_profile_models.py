"""Version-scoped O*NET interests and preparation context."""
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q

DIMENSIONS = "RIASEC"
DIMENSION_ELEMENTS = dict(zip(DIMENSIONS, ("1.B.1." + c for c in "abcdef")))
HIGH_POINT_ELEMENTS = {1: "1.B.1.g", 2: "1.B.1.h", 3: "1.B.1.i"}
MONTH_VALIDATOR = RegexValidator(r"^(0?[1-9]|1[0-2])/[0-9]{4}$")


class ProfileRecord(models.Model):
    id = models.BigAutoField(primary_key=True)
    source_file = models.ForeignKey("career_clarity.SourceFile", on_delete=models.PROTECT,
                                    related_name="%(class)s_records")
    source_row = models.PositiveBigIntegerField(validators=[MinValueValidator(2)])

    class Meta:
        abstract = True

    def check_source(self, release_id, filename):
        if self.source_file_id:
            try:
                source = self.source_file
            except ObjectDoesNotExist:
                return  # ForeignKey field validation reports the missing ID.
            if source.release_id != release_id or source.file_name != filename:
                raise ValidationError({"source_file": "Use the source file for the same release."})


class OccupationRecord(ProfileRecord):
    occupation = models.ForeignKey("career_clarity.Occupation", on_delete=models.PROTECT,
                                   related_name="%(class)s_records")
    raw_date = models.CharField(max_length=7, validators=[MONTH_VALIDATOR])
    domain_source = models.TextField()

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        if not self.domain_source.strip():
            raise ValidationError({"domain_source": "Source must not be blank."})
        try:
            if self.occupation_id:
                self.check_source(self.occupation.onet_release_id, self.SOURCE_FILENAME)
        except ObjectDoesNotExist:
            pass


class InterestRecord(OccupationRecord):
    SOURCE_FILENAME = "career_interest_types.csv"
    element = models.ForeignKey("career_clarity.OnetElement", on_delete=models.PROTECT,
                                related_name="%(class)s_records")
    scale = models.ForeignKey("career_clarity.OnetScale", on_delete=models.PROTECT,
                              related_name="%(class)s_records")

    class Meta:
        abstract = True

    def check_interest(self, element_key, scale_key, value):
        if not (self.occupation_id and self.element_id and self.scale_id):
            return
        try:
            release_id = self.occupation.onet_release_id
            if (self.element.onet_release_id != release_id or self.scale.onet_release_id != release_id
                    or self.element.element_id != element_key or self.scale.scale_id != scale_key):
                raise ValidationError("Interest element and scale must match the occupation release and dimension.")
            if value is not None and not self.scale.minimum <= value <= self.scale.maximum:
                raise ValidationError("Interest value outside the source scale.")
        except ObjectDoesNotExist:
            pass


class OccupationInterestRating(InterestRecord):
    dimension = models.CharField(max_length=1, choices=[(x, x) for x in DIMENSIONS])
    value = models.DecimalField(max_digits=3, decimal_places=2)

    class Meta:
        db_table = "career_clarity_occupation_interest_ratings"
        constraints = [
            models.UniqueConstraint(fields=["occupation", "dimension"], name="cc_oi_occupation_dim_unique"),
            models.UniqueConstraint(fields=["source_file", "source_row"], name="cc_oi_file_row_unique"),
            models.CheckConstraint(condition=Q(dimension__in=list(DIMENSIONS)), name="cc_oi_dimension_valid"),
            models.CheckConstraint(condition=Q(value__gte=1, value__lte=7), name="cc_oi_valid_value"),
            models.CheckConstraint(condition=Q(source_row__gte=2), name="cc_oi_source_row"),
        ]

    def clean(self):
        super().clean()
        self.check_interest(DIMENSION_ELEMENTS.get(self.dimension), "OI", self.value)


class InterestHighPoint(InterestRecord):
    ordinal = models.PositiveSmallIntegerField(choices=[(n, str(n)) for n in (1, 2, 3)])
    high_point_code = models.PositiveSmallIntegerField()

    class Meta:
        db_table = "career_clarity_interest_high_points"
        constraints = [
            models.UniqueConstraint(fields=["occupation", "ordinal"], name="cc_ih_occupation_ordinal_unique"),
            models.UniqueConstraint(fields=["source_file", "source_row"], name="cc_ih_file_row_unique"),
            models.CheckConstraint(condition=Q(ordinal__in=[1, 2, 3]), name="cc_ih_ordinal_valid"),
            models.CheckConstraint(condition=Q(high_point_code__gte=0, high_point_code__lte=6), name="cc_ih_code_valid"),
            models.CheckConstraint(condition=Q(source_row__gte=2), name="cc_ih_source_row"),
        ]

    def clean(self):
        super().clean()
        self.check_interest(HIGH_POINT_ELEMENTS.get(self.ordinal), "IH", self.high_point_code)


class JobZoneReference(ProfileRecord):
    onet_release = models.ForeignKey("career_clarity.SourceRelease", on_delete=models.PROTECT,
                                    related_name="job_zone_definitions")
    zone = models.PositiveSmallIntegerField()
    name = models.TextField()
    experience = models.TextField()
    education = models.TextField()
    job_training = models.TextField()
    examples = models.TextField()
    svp_range = models.TextField()

    class Meta:
        db_table = "career_clarity_job_zone_reference"
        constraints = [
            models.UniqueConstraint(fields=["onet_release", "zone"], name="cc_zone_release_unique"),
            models.UniqueConstraint(fields=["source_file", "source_row"], name="cc_zone_file_row_unique"),
            models.CheckConstraint(condition=Q(zone__in=[2, 3, 4, 5]), name="cc_zone_valid"),
            models.CheckConstraint(condition=Q(source_row__gte=2), name="cc_zone_source_row"),
        ]

    def clean(self):
        super().clean()
        if self.onet_release_id:
            self.check_source(self.onet_release_id, "job_zone_reference.csv")
            try:
                if self.onet_release.source_key != "onet_database":
                    raise ValidationError("Job Zone definition requires O*NET release.")
            except ObjectDoesNotExist:
                pass


class OccupationJobZone(OccupationRecord):
    SOURCE_FILENAME = "job_zones.csv"
    zone = models.ForeignKey(JobZoneReference, on_delete=models.PROTECT, related_name="occupations")

    class Meta:
        db_table = "career_clarity_occupation_job_zones"
        constraints = [
            models.UniqueConstraint(fields=["occupation"], name="cc_occ_zone_unique"),
            models.UniqueConstraint(fields=["source_file", "source_row"], name="cc_occ_zone_file_row_unique"),
            models.CheckConstraint(condition=Q(source_row__gte=2), name="cc_occ_zone_source_row"),
        ]

    def clean(self):
        super().clean()
        try:
            if self.occupation_id and self.zone_id and self.zone.onet_release_id != self.occupation.onet_release_id:
                raise ValidationError({"zone": "Job Zone must come from the same release."})
        except ObjectDoesNotExist:
            pass
