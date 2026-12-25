import unittest
from decimal import Decimal
from .services.onet_candidate_types import RIASEC_ORDER, classify_interests


class CandidateTypeTests(unittest.TestCase):
    def test_fixed_order(self):
        ratings = {d: Decimal(i) for i, d in enumerate(RIASEC_ORDER, 1)}
        self.assertEqual(classify_interests(dict(reversed(list(ratings.items())))),
                         (tuple(Decimal(i) for i in range(1, 7)), "rankable"))

    def test_missing_and_partial(self):
        self.assertEqual(classify_interests({}), (None, "missing"))
        self.assertEqual(classify_interests({"R": Decimal(2)}), (None, "incomplete"))

    def test_flat_not_rankable(self):
        result = classify_interests({d: Decimal(4) for d in RIASEC_ORDER})
        self.assertEqual(result, ((Decimal(4),) * 6, "flat"))

    def test_nonfinite_and_out_of_range(self):
        for invalid in (Decimal("NaN"), Decimal(0), Decimal(8)):
            ratings = {d: Decimal(3) for d in RIASEC_ORDER}
            ratings["S"] = invalid
            self.assertEqual(classify_interests(ratings), (None, "invalid"))
