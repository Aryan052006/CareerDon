import unittest
from career_clarity.services import riasec_definition as r, ipip_definition as i
from career_clarity.services import cdra_definition as c, work_preferences_definition as w
from .assessment_demo_logic import (
    COUNTS, DemoRejected, Question, fingerprint, normalize_responses, update_response,
    resolve_pairs, progress, public_summary,
)


def questions(n, codes):
    return tuple(Question(x, "Fictional", tuple(codes)) for x in range(1,n+1))


class AssessmentDemoLogicTests(unittest.TestCase):
    def test_all_item_counts(self):
        self.assertEqual(sum(COUNTS.values()), 116)

    def test_response_validation(self):
        qs = questions(2, [("v0", "Zero", 0), ("v1", "One", 1)])
        self.assertEqual(normalize_responses({"1": "v0"}, qs), {"1": "v0"})
        for invalid in ({"0": "v0"}, {"3": "v1"}, {"1": "invalid"}, {"1": 0}, [], {1: "v0"}):
            with self.assertRaises(DemoRejected):
                normalize_responses(invalid, qs)

    def test_save_revise_clear(self):
        qs = questions(2, [("v0", "Zero", 0), ("v1", "One", 1)])
        saved = update_response({}, qs, 1, "v0")
        self.assertEqual(update_response(saved, qs, 1, None), saved)
        self.assertEqual(update_response(saved, qs, 1, "v1"), {"1": "v1"})
        self.assertEqual(update_response(saved, qs, 1, None, clear=True), {})
        self.assertEqual(saved, {"1": "v0"})

    def test_zero_is_not_missing(self):
        qs = questions(2, [("v0", "Zero", 0)])
        self.assertEqual(resolve_pairs({"1": "v0"}, qs, numeric=True), [(1, 0), (2, None)])
        self.assertEqual(progress({"1": "v0"}, qs, "onet_mini_ip")["missing"], [2])

    def test_unsure_not_scorable(self):
        qs = questions(2, [("v1", "One", 1), ("unsure", "Not sure", None)])
        p = progress({"1": "unsure", "2": "v1"}, qs, "careerdon_work_preferences")
        self.assertEqual((p["selected"], p["answered"], p["missing"]), (2, 1, [1]))

    def test_hash_is_order_independent(self):
        self.assertEqual(fingerprint({"1":"v0","2":"v1"}), fingerprint({"2":"v1","1":"v0"}))
        self.assertNotEqual(fingerprint({"1":"v0"}), fingerprint({"1":"v1"}))

    def test_riasec_original_scoring(self):
        qs = questions(30, [(f"v{x}", label, x) for x,label in enumerate(r.OPTIONS)])
        saved = {str(n): f"v{val}" for n,val in r.demo_pairs()}
        s = r.score_riasec(resolve_pairs(saved, qs, numeric=True))
        self.assertEqual(s["vector"], [8,18,10,6,7,16])
        p = public_summary(s, r.DIMENSIONS)
        self.assertFalse(p["eligible_for_personal_matching"])
        self.assertNotIn("ready_for_matching", p)

    def test_ipip_original_scoring(self):
        qs = questions(50, [(f"v{x}", label, x) for x,label in enumerate(i.OPTIONS,1)])
        saved = {str(n):f"v{v}" for n,v in i.demo_pairs()}
        pairs = resolve_pairs(saved,qs,numeric=True)
        s = i.score_ipip(pairs)
        self.assertTrue(s["complete"])
        self.assertEqual(s, i.score_ipip(i.demo_pairs()))
        self.assertEqual(len(public_summary(s,i.DIMENSIONS)["dimensions"]),5)

    def test_cdra_original_scoring(self):
        bank=c.read_bank()
        qs=questions(24, [(code, code, None) for code in c.CODES])
        s=c.score_cdra(resolve_pairs({str(n):"A" for n in range(1,25)},qs,numeric=False),bank)
        self.assertTrue(s["complete"])
        self.assertEqual(s["total_correct"],6)

    def test_work_preferences_original_scoring(self):
        qs=questions(12,w.OPTIONS)
        s=w.score_work_preferences(resolve_pairs({str(n):"v3" for n in range(1,13)},qs,numeric=False))
        self.assertTrue(s["complete"])
        self.assertTrue(all(x==6 for x in s["raw_scores"].values()))
        self.assertFalse(public_summary(s,w.DIMENSIONS)["eligible_for_personal_matching"])
