from copy import deepcopy
from unittest import TestCase
from .readiness_logic import run_core_audit,sensitivity,technical_state,release_evidence,AuditFailed,require
from .recommendation_qa_logic import qa_match,example_pairs
from .report_qa_logic import match_section

class ReadinessLogicTests(TestCase):
    def test_core_regression(self):
        r=run_core_audit()
        self.assertEqual(r["scoring_cases"],16)
        self.assertEqual(r["fictional_matches"],7)
        self.assertEqual(r["skill_partition"],[5,2,1,2])
        self.assertEqual(r["learning_actions"],5)

    def test_perturbation_reproducible_and_bounded(self):
        r=sensitivity()
        self.assertEqual(r,sensitivity())
        self.assertEqual(r["scenarios"],53)
        self.assertLessEqual(r["first_displayed_unchanged"],r["scenarios"])
        self.assertGreaterEqual(r["min_top_three_overlap"],0)
        self.assertLessEqual(r["min_top_three_overlap"],3)

    def test_fixture_sensitivity_baseline(self):
        r=sensitivity()
        self.assertEqual((r["first_displayed_unchanged"],r["same_top_three_set"],r["min_qualifying"],r["max_qualifying"]),(53,53,7,7))
        self.assertIn("not measured reliability",r["interpretation"])

    def test_flat_incomplete_not_zero_match_score(self):
        for scenario in ("flat","incomplete"):
            m=match_section(qa_match(example_pairs(scenario)))
            self.assertIsNone(m["match_count"])
            self.assertEqual(m["rows"],[])

    def test_technical_status(self):
        self.assertEqual(technical_state([]),"PARTIAL")
        self.assertEqual(technical_state([{"state":"PASS"}]),"PASS")
        self.assertEqual(technical_state([{"state":"PASS"},{"state":"SKIP"}]),"PARTIAL")
        self.assertEqual(technical_state([{"state":"PASS"},{"state":"FAIL"}]),"FAIL")

    def test_missing_metadata_blocks(self):
        r=release_evidence([],[],[])
        self.assertEqual(r["state"],"BLOCKED")
        self.assertFalse(r["personal_serving_enabled"])
        self.assertTrue(any("snapshot" in x for x in r["blockers"]))

    def test_technical_import_not_authorization(self):
        source={"title":"O*NET","registered":True,"approval":"pending","review_evidence":False}
        r=release_evidence([source],[],[{"key":"onet_mini_ip","review":"internal","source_approval":"research_only"}])
        self.assertTrue(any("O*NET" in x for x in r["blockers"]))
        self.assertTrue(any("onet_mini_ip" in x for x in r["blockers"]))

    def test_snapshot_role_and_revocation(self):
        snap={"qa":"passed","roles":[{"role":"onet","source_key":"onet_database","expected_release":False,"permitted":True},
                                       {"role":"esco","source_key":"esco","expected_release":True,"permitted":False}]}
        r=release_evidence([],[snap],[])
        self.assertTrue(any("role: onet" in b for b in r["blockers"]))
        self.assertTrue(any("role: esco" in b for b in r["blockers"]))
        self.assertTrue(any("role: crosswalk" in b for b in r["blockers"]))

    def test_hypothetical_metadata_never_enables_personal_serving(self):
        roles=[{"role":r,"source_key":k,"expected_release":True,"permitted":True}
               for r,k in [("onet","onet_database"),("esco","esco"),("crosswalk","onet_esco_crosswalk")]]
        s=[{"title":"Reference","registered":True,"approval":"permitted_for_product","review_evidence":True}]
        b=[{"key":"test","review":"product_authorized","source_approval":"permitted_for_product"}]
        r=release_evidence(s,[{"qa":"passed","roles":roles}],b)
        self.assertEqual(r["state"],"BLOCKED")
        self.assertFalse(r["personal_serving_enabled"])
        self.assertEqual(len(r["blockers"]),3)
        tampered=deepcopy(roles)
        tampered[0]["source_key"]="unrelated"
        self.assertGreater(len(release_evidence(s,[{"qa":"passed","roles":tampered}],b)["blockers"]),3)

    def test_require_works_without_assert(self):
        with self.assertRaises(AuditFailed):
            require(False,"test")
