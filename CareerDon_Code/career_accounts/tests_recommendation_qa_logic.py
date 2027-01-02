import unittest
from career_clarity.services.riasec_definition import demo_pairs
from .recommendation_qa_catalog import FIXTURES, BY_ID, FIXTURE_VERSION
from .recommendation_qa_logic import qa_match, example_pairs, browse_fixtures, fixture_view


class RecommendationQALogicTests(unittest.TestCase):
    def test_fixed_example_golden_result(self):
        output = qa_match(example_pairs("complete"))
        self.assertEqual(output["status"], "matched")
        self.assertEqual([d["score"] for d in output["dimensions"]], [8,18,10,6,7,16])
        self.assertEqual((output["candidate_count"], output["rankable_count"], output["evaluated"]), (14,12,12))
        self.assertEqual(output["match_count"], 7)
        self.assertEqual(output["fit_counts"], {"Best":5,"Good":1,"Okay":1})
        self.assertEqual(output["excluded"], 5)

    def test_actual_algorithm_rank_tie(self):
        results = qa_match(example_pairs("complete"))["matches"]
        self.assertEqual([m["id"] for m in results[:2]], ["QA-01", "QA-11"])
        self.assertEqual(results[0]["tie_count"],2)
        self.assertEqual(results[0]["display_r"],results[1]["display_r"])
        self.assertEqual([m["rank"] for m in results],list(range(1,8)))

    def test_filters_do_not_rerank(self):
        full = qa_match(example_pairs("complete"))
        only = qa_match(example_pairs("complete"), "Good")
        self.assertEqual(only["matches"],[m for m in full["matches"] if m["fit"]=="Good"])
        self.assertEqual(only["match_count"],full["match_count"])
        self.assertEqual(only["candidate_hash"],full["candidate_hash"])

    def test_flat_profile_returns_no_rank(self):
        output=qa_match(example_pairs("flat"))
        self.assertEqual(output["status"],"needs_interest_review")
        self.assertEqual(output["evaluated"],0)
        self.assertIsNone(output["match_count"])
        self.assertEqual(output["matches"],[])

    def test_incomplete_profile_returns_no_rank(self):
        output=qa_match(example_pairs("incomplete"))
        self.assertEqual(output["status"],"needs_completion")
        self.assertEqual(output["answered"],29)
        self.assertIsNone(output["dimensions"][-1]["score"])
        self.assertEqual(output["matches"],[])

    def test_missing_and_flat_records_are_never_ranked(self):
        result=qa_match(example_pairs("complete"))
        self.assertEqual((result["missing"],result["flat"]),(1,1))
        self.assertNotIn("QA-13",[m["id"] for m in result["matches"]])
        self.assertNotIn("QA-14",[m["id"] for m in result["matches"]])

    def test_fixture_directory_keeps_unrankable_records(self):
        rows=browse_fixtures()
        self.assertEqual(len(rows),len(FIXTURES))
        self.assertEqual(browse_fixtures("qa-13")[0]["status"],"missing")
        self.assertEqual(browse_fixtures("QA-14")[0]["status"],"flat")
        self.assertEqual(browse_fixtures("unknown-role"),[])

    def test_search_is_case_insensitive(self):
        self.assertEqual(browse_fixtures("analysis"),browse_fixtures(" AnALYSiS "))
        self.assertTrue(browse_fixtures("analysis"))

    def test_detail_missing_rating_not_zero(self):
        item=fixture_view(BY_ID["QA-13"])
        self.assertTrue(all(row["value"] is None for row in item["ratings"]))

    def test_output_only_contains_qa_identifiers(self):
        output=qa_match(demo_pairs())
        self.assertTrue(output["fictional_only"])
        self.assertFalse(output["personal_matching_allowed"])
        self.assertEqual(output["fixture_version"],FIXTURE_VERSION)
        self.assertTrue(all(m["id"].startswith("QA-") and "onet_code" not in m for m in output["matches"]))
        self.assertNotIn("interest_profile",output)

    def test_invalid_input_rejected(self):
        with self.assertRaises(ValueError): example_pairs("anything")
        with self.assertRaises(ValueError): qa_match(example_pairs("complete"),"invalid")
        with self.assertRaises(ValueError): browse_fixtures("x"*101)

    def test_fixture_fingerprint_deterministic(self):
        a=qa_match(example_pairs("complete"))
        b=qa_match(example_pairs("flat"))
        self.assertEqual(a["candidate_hash"],b["candidate_hash"])
        self.assertEqual(len(a["candidate_hash"]),64)
