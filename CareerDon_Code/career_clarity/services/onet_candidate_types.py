"""Pure candidate representation: OI is not a student score or a fit percentage."""
from dataclasses import dataclass
from decimal import Decimal

RIASEC_ORDER = "RIASEC"


@dataclass(frozen=True)
class CandidateProfile:
    code: str
    title: str
    interest_vector: tuple[Decimal, ...] | None
    interest_status: str
    job_zone: int | None


def classify_interests(ratings):
    """A complete nonconstant six-dimensional source vector is technically rankable."""
    if not ratings:
        return None, "missing"
    if set(ratings) != set(RIASEC_ORDER):
        return None, "incomplete"
    vector = tuple(ratings[dimension] for dimension in RIASEC_ORDER)
    if any(not isinstance(v, Decimal) or not v.is_finite() or not 1 <= v <= 7 for v in vector):
        return None, "invalid"
    return vector, "flat" if len(set(vector)) == 1 else "rankable"
