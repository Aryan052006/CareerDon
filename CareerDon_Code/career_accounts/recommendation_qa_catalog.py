"""Invented QA records only. None is an O*NET/ESCO/NCO occupation or rating.

The matcher requires a SOC-shaped internal key; we use a non-occupational 00
prefix purely to exercise it. Only QA-nn public identifiers are rendered.
"""
from dataclasses import dataclass
from decimal import Decimal
from career_clarity.services.onet_candidate_types import CandidateProfile

FIXTURE_VERSION = "careerdon-fictional-careers-v1"


@dataclass(frozen=True)
class Fixture:
    id: str
    title: str
    area: str
    description: str
    vector: tuple | None
    status: str = "rankable"

    @property
    def internal_code(self):
        return f"00-{int(self.id.split('-')[1]):04d}.00"

    def candidate(self):
        vector = tuple(Decimal(v) for v in self.vector) if self.vector is not None else None
        return CandidateProfile(self.internal_code, self.title, vector, self.status, None)


# Original sample cases deliberately cover non-flat, missing, flat and ties.
FIXTURES = (
    Fixture("QA-01", "Sample Data Analysis Role", "Analysis", "Invented case for exploring pattern-based matching with analytical and structured tasks.", (3,7,3,2,2,6)),
    Fixture("QA-02", "Sample Research Role", "Research", "Invented case for testing high investigative interest.", (3,7,4,3,2,5)),
    Fixture("QA-03", "Sample Systems Support Role", "Technology", "Invented case combining practical, analytical and structured work.", (6,6,2,3,2,5)),
    Fixture("QA-04", "Sample Design Role", "Design", "Invented case for creative work with varied activities.", (4,3,7,3,4,2)),
    Fixture("QA-05", "Sample Learning Support Role", "Education", "Invented case for socially oriented activity.", (2,4,4,7,3,3)),
    Fixture("QA-06", "Sample Operations Role", "Operations", "Invented case combining organization and coordination.", (4,5,3,3,5,7)),
    Fixture("QA-07", "Sample Business Development Role", "Business", "Invented case for enterprising and interpersonal work.", (2,3,4,5,7,4)),
    Fixture("QA-08", "Sample Prototype Workshop Role", "Practical work", "Invented case for practical and technical activity.", (7,5,4,2,2,3)),
    Fixture("QA-09", "Sample Documentation Role", "Communication", "Invented case combining structured information and creative expression.", (2,5,6,3,2,7)),
    Fixture("QA-10", "Sample Community Project Role", "Community", "Invented case combining social and enterprising activity.", (3,3,4,7,6,3)),
    Fixture("QA-11", "Sample Records Analysis Role", "Analysis", "Invented matching-tie case with the same ratings as QA-01.", (3,7,3,2,2,6)),
    Fixture("QA-12", "Sample Data Quality Role", "Analysis", "Invented case combining investigative and conventional activities.", (2,6,2,2,3,7)),
    Fixture("QA-13", "Sample Unprofiled Role", "Quality checks", "Invented record with deliberately missing interest ratings.", None, "missing"),
    Fixture("QA-14", "Sample Constant Profile", "Quality checks", "Invented record with six equal ratings, so correlation is undefined.", (4,4,4,4,4,4), "flat"),
)

BY_ID = {f.id: f for f in FIXTURES}
BY_CODE = {f.internal_code: f for f in FIXTURES}
