from copy import deepcopy
from unittest import TestCase
from .assessment_demo_logic import DemoRejected
from .assessment_journey_logic import ORDER
from .psychometric_dashboard_logic import make_dashboard,section_for
from .tests_journey_counselling_logic import completed_case
from .report_qa_logic import assessment_row

class DashboardLogicTests(TestCase):
    def setUp(self):
        self.state,self.bundle=completed_case()

    def dashboard(self,consent=1,journey_id="test-journey"):
        return make_dashboard(self.state,self.bundle,consent_event_id=consent,journey_id=journey_id)

    def test_baseline_vectors_and_ranges(self):
        data,digest=self.dashboard()
        self.assertEqual(data["completed"],4)
        self.assertEqual(data["total_items"],116)
        self.assertEqual([[r["raw"] for r in s["rows"]] for s in data["sections"]],
            [[8,18,10,6,7,16],[34,40,42,30,38],[5,6,4,3],[9,8,7,10,8,9]])
        self.assertEqual([(s["minimum"],s["maximum"]) for s in data["sections"]],
                         [(0,20),(10,50),(0,6),(2,10)])
        self.assertEqual(len(digest),64)

    def test_interest_top_dimension(self):
        s=self.dashboard()[0]["sections"][0]
        self.assertEqual(s["highest"],["Investigative"])
        self.assertEqual(s["highest_raw"],18)
        self.assertFalse(s["flat"])

    def test_big_five_exact_direction_and_label(self):
        s=self.dashboard()[0]["sections"][1]
        self.assertEqual([r["name"] for r in s["rows"]],
            ["Extraversion","Agreeableness","Conscientiousness","Emotional Stability","Intellect/Imagination"])
        self.assertEqual(s["rows"][3]["raw"],30)
        self.assertEqual(s["minimum"],10)

    def test_reasoning_total_and_preference_means(self):
        s=self.dashboard()[0]["sections"]
        self.assertEqual(s[2]["total_correct"],18)
        self.assertEqual([r["mean"] for r in s[3]["rows"]],["4.5","4.0","3.5","5.0","4.0","4.5"])

    def test_baseline_match_and_independent_scores(self):
        data,_=self.dashboard()
        self.assertEqual(data["sample_matches"]["match_count"],7)
        self.assertEqual(data["sample_matches"]["rankable_count"],12)
        self.assertEqual(len(data["sample_roles"]),7)
        self.assertTrue(data["uses_riasec_only_for_sample_ranking"])
        self.assertFalse(data["personal_matching_allowed"])
        self.assertTrue(data["fictional_only"])

    def test_flat_no_rank(self):
        self.state,self.bundle=completed_case("flat_interest")
        data,_=self.dashboard()
        s=data["sections"][0]
        self.assertEqual([r["raw"] for r in s["rows"]],[10]*6)
        self.assertTrue(s["flat"])
        self.assertFalse(s["highest"])
        self.assertIsNone(s["highest_raw"])
        self.assertEqual(data["sample_roles"],[])
        self.assertEqual(data["sample_matches"]["status"],"needs_interest_review")

    def test_tied_interest_max_preserved(self):
        summary=deepcopy(self.state["results"][ORDER[0]]["summary"])
        summary["dimensions"][-1]["raw"]=18
        s=section_for(ORDER[0],summary,assessment_row(ORDER[0],"completed",summary))
        self.assertEqual(s["highest"],["Investigative","Conventional"])
        self.assertTrue(s["tied_highest"])

    def test_invalid_dimension_name_order_rejected(self):
        summary=deepcopy(self.state["results"][ORDER[1]]["summary"])
        summary["dimensions"][3]["name"]="Neuroticism"
        with self.assertRaises(DemoRejected):
            section_for(ORDER[1],summary,assessment_row(ORDER[1],"completed",summary))

    def test_unfinalized_or_changed_consent(self):
        with self.assertRaises(DemoRejected):
            self.dashboard(consent=2)
        self.state.update(status="in_progress",revision=4)
        with self.assertRaises(DemoRejected):
            self.dashboard()

    def test_modified_raw_score_and_bank_rejected(self):
        self.state["results"][ORDER[0]]["summary"]["dimensions"][0]["raw"]=20
        with self.assertRaises(DemoRejected):
            self.dashboard()
        self.state,self.bundle=completed_case()
        self.bundle=deepcopy(self.bundle)
        self.bundle[ORDER[0]]["pin"]["bank_fingerprint"]="b"*64
        with self.assertRaises(DemoRejected):
            self.dashboard()

    def test_digest_reproducibility_and_scope(self):
        data,digest=self.dashboard()
        self.assertEqual(digest,self.dashboard()[1])
        self.assertNotEqual(digest,self.dashboard(journey_id="another-journey")[1])
        for forbidden in ("test-journey","fixture_input_sha256","bank_fingerprint","consent_event_id","option_code","data.europa.eu"):
            self.assertNotIn(forbidden,repr(data))
        self.state,self.bundle=completed_case("flat_interest")
        self.assertNotEqual(digest,self.dashboard()[1])

    def test_raw_scale_extremes_and_invalid_scale(self):
        summary=deepcopy(self.state["results"][ORDER[1]]["summary"])
        summary["dimensions"][0]["raw"]=10
        summary["dimensions"][1]["raw"]=50
        s=section_for(ORDER[1],summary,assessment_row(ORDER[1],"completed",summary))
        self.assertEqual([r["raw"] for r in s["rows"]][:2],[10,50])
        summary["dimensions"][0]["raw"]=9
        with self.assertRaises(DemoRejected):
            assessment_row(ORDER[1],"completed",summary)
