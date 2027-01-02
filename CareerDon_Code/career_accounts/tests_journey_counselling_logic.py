from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from career_clarity.services import (
    riasec_definition as ri, ipip_definition as ip, cdra_definition as cd,
    work_preferences_definition as wp,
)
from .assessment_demo_logic import COUNTS, DemoRejected, Question, resolve_pairs, public_summary
from .assessment_journey_fixtures import fixture_pairs
from .assessment_journey_logic import NOTICE, ORDER, make_entry, bundle_pins
from .journey_counselling_logic import make_preview


def completed_case(case="baseline"):
    bundle = {}
    fixtures = fixture_pairs(case)
    definitions = [
        (ri, ri.score_riasec, tuple((f"v{i}", str(i), i) for i in range(5))),
        (ip, ip.score_ipip, tuple((f"v{i}", str(i), i) for i in range(1, 6))),
        (cd, cd.score_cdra, tuple((c,c,None) for c in cd.CODES)),
        (wp, wp.score_work_preferences, wp.OPTIONS),
    ]
    for key, (definition, scorer, options) in zip(ORDER, definitions):
        questions = tuple(Question(i, "Fictional test", options) for i in range(1, COUNTS[key]+1))
        def score(responses):
            pairs = resolve_pairs(responses, questions, numeric=key in ORDER[:2])
            return public_summary(scorer(pairs), definition.DIMENSIONS)
        bank = SimpleNamespace(instrument=key, version_id="test", version_tag=definition.VERSION,
            scoring_version=definition.SCORING, fingerprint="a"*64, questions=questions, score=score)
        bundle[key] = make_entry(bank, fixtures[key])
    state = dict(case_key=case, notice_version=NOTICE, consent_event_id=1,
        pins=bundle_pins(bundle), results=deepcopy({k:v["result"] for k,v in bundle.items()}),
        status="completed", revision=5)
    return state, bundle


class JourneyCounsellingTests(TestCase):
    def setUp(self):
        self.state, self.bundle = completed_case()

    def preview(self, role=None, *, consent=1, journey_id="fictional-id"):
        return make_preview(self.state, self.bundle, consent_event_id=consent,
                            journey_id=journey_id, selected_role=role)

    def test_baseline(self):
        data, digest = self.preview()
        self.assertEqual(data["completed"],4)
        self.assertEqual(data["total_items"],sum(COUNTS.values()))
        self.assertEqual(data["matches"]["match_count"],7)
        self.assertEqual(data["matches"]["rankable_count"],12)
        self.assertEqual(len(data["roles"]),7)
        self.assertTrue(data["fictional_only"])
        self.assertFalse(data["personal_matching_allowed"])
        self.assertIsNone(data["selected_role"])
        self.assertIsNone(data["plan"])
        self.assertEqual(len(digest),64)

    def test_selected_role_partition_and_tasks(self):
        data,_ = self.preview("QA-01")
        p = data["plan"]
        self.assertEqual([p[k] for k in ("essential","supported","needs","unknown","optional")],[5,2,1,2,2])
        self.assertEqual(p["task_count"],5)
        self.assertEqual(p["reviewed_count"],0)
        self.assertEqual(len(p["rows"]),7)
        self.assertEqual(sum(len(phase["actions"]) for phase in p["phases"]),5)

    def test_flat_does_not_rank(self):
        self.state,self.bundle = completed_case("flat_interest")
        data,_ = self.preview()
        self.assertEqual(data["matches"]["status"],"needs_interest_review")
        self.assertFalse(data["roles"])
        self.assertIsNone(data["plan"])
        with self.assertRaises(DemoRejected):
            self.preview("QA-01")

    def test_invalid_roles(self):
        for role in ("QA-13","QA-14","", "real-role", 1, "x"*17):
            with self.subTest(role=role), self.assertRaises(DemoRejected):
                self.preview(role)

    def test_unfinalized(self):
        self.state.update(status="in_progress",revision=4)
        with self.assertRaises(DemoRejected):
            self.preview()

    def test_stale_consent(self):
        with self.assertRaises(DemoRejected):
            self.preview(consent=2)

    def test_wrong_revision(self):
        self.state["revision"]=4
        with self.assertRaises(DemoRejected):
            self.preview()

    def test_changed_bank(self):
        self.bundle=deepcopy(self.bundle)
        self.bundle[ORDER[1]]["pin"]["bank_fingerprint"]="d"*64
        with self.assertRaises(DemoRejected):
            self.preview()

    def test_tampered_saved_summary(self):
        self.state["results"][ORDER[0]]["summary"]["dimensions"][0]["raw"]=0
        with self.assertRaises(DemoRejected):
            self.preview()

    def test_even_matching_tamper_not_accepted_for_interest_vector(self):
        self.state["results"][ORDER[0]]["summary"]["dimensions"][0]["raw"]=0
        self.bundle[ORDER[0]]["result"]=deepcopy(self.state["results"][ORDER[0]])
        with self.assertRaises(DemoRejected):
            self.preview()

    def test_digest_reproducible_and_bound_to_role_and_journey(self):
        _, digest=self.preview()
        self.assertEqual(digest,self.preview()[1])
        self.assertNotEqual(digest,self.preview("QA-01")[1])
        self.assertNotEqual(digest,self.preview(journey_id="new-id")[1])
        self.state,self.bundle=completed_case("flat_interest")
        self.assertNotEqual(digest,self.preview()[1])

    def test_skills_and_other_summaries_do_not_change_interest_rank(self):
        data,_=self.preview()
        selected,_=self.preview("QA-01")
        self.assertEqual(data["roles"],selected["roles"])
        other=repr(selected)
        self.assertNotIn("data.europa.eu",other)
        self.assertNotIn("fictional-id",other)
        self.assertNotIn("consent_event_id",other)
        self.assertNotIn("bank_fingerprint",other)
