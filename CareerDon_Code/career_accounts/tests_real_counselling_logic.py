from copy import deepcopy
from decimal import Decimal
from unittest import TestCase

from .real_counselling_logic import (
    FIXTURE, index_skill_ratings, fixed_inventory, focus_report, make_report, esco_context,
)
from .real_counselling_html import render_report
from .source_review_logic import digest


def row(label, eid, value, *, scale="IM", kind="essential_skills", suppress=False, relevant=None):
    return dict(kind=kind, element_id=eid, element=label, scale_id=scale,
                value=Decimal(str(value)), scale_min=(1 if scale == "IM" else 0),
                scale_max=(5 if scale == "IM" else 7), recommend_suppress=suppress,
                not_relevant=relevant, source_date="12/2026",
                provenance={"file":f"{kind}.csv", "sha256":"a"*64, "logical_row":2})


def profile(code="99-0001.00", title="Invented fixture"):
    ratings = [
        row("Critical Thinking", "a", 4.2),
        row("Complex Problem Solving", "b", 3.8, kind="transferable_skills"),
        row("Mathematics", "c", 4.1),
        row("Programming", "d", 3.9, kind="transferable_skills"),
        row("Reading", "e", 3),
        row("Writing", "f", 3.6),
        row("Listening", "g", 4.3),
        row("Other skill", "h", 3.1),
        row("Below threshold", "i", 2.99),
        row("Suppressed", "j", 5, suppress=True),
        row("Uncertain suppression", "k", 5, suppress=None),
        row("Not relevant", "l", 4, relevant=True),
        row("Missing importance", "m", 4, scale="LV", relevant=False),
        row("Critical Thinking", "a", 5.1, scale="LV", relevant=False),
        row("Programming", "d", 6, scale="LV", kind="transferable_skills", relevant=None),
        row("Mathematics", "knowledge-id", 4, kind="knowledge"),
    ]
    return dict(code=code, title=title, release_id="fixture", interest_status="rankable",
                description="Fixture description <not markup>", provenance={"file":"occupation_data.csv",
                    "sha256":"b"*64, "logical_row":3}, ratings=ratings)


def blocked():
    return (dict(mapping_state="pending_review", status="unavailable", essential_count=None,
                 essential_skills=[], optional_skills=[]), dict(task_count=0))


def report_fixture():
    profiles = {f"99-000{i}.00":profile(f"99-000{i}.00", f"Fixture <{i}>") for i in range(1,4)}
    rows = [dict(rank=i, title=p["title"], onet_code=p["code"], display_r="0.9000",
                 fit_category="Best", job_zone_us_reference=4, pearson_r=0.9)
            for i,p in enumerate(profiles.values(), 1)]
    source = dict(release_id="fixture", source_version="31.1", catalog_count=1016,
                  rankable_count=923, qualifying_matches=209, interest_vector=[8,18,10,6,7,16],
                  approval_state="pending")
    return make_report("c"*64, rows, profiles, {c:blocked() for c in profiles}, source)


class RealCounsellingLogicTests(TestCase):
    def setUp(self):
        self.p = profile()
        self.inventory = fixed_inventory([self.p])

    def test_exact_inventory_ignores_knowledge_homonym(self):
        self.assertEqual(len(self.inventory), 4)
        self.assertEqual(self.inventory[("essential_skills","c")], "declared_learning_goal")

    def test_duplicate_same_scale_rejected(self):
        self.p["ratings"].append(deepcopy(self.p["ratings"][0]))
        with self.assertRaises(ValueError):
            index_skill_ratings(self.p)

    def test_wrong_range_rejected(self):
        self.p["ratings"][0]["scale_min"] = 0
        with self.assertRaises(ValueError):
            index_skill_ratings(self.p)

    def test_nonfinite_rating_rejected(self):
        self.p["ratings"][0]["value"] = Decimal("NaN")
        with self.assertRaises(ValueError):
            index_skill_ratings(self.p)

    def test_wrong_provenance_rejected(self):
        self.p["ratings"][0]["provenance"]["file"] = "wrong.csv"
        with self.assertRaises(ValueError):
            index_skill_ratings(self.p)

    def test_missing_fixture_label_rejected(self):
        self.p["ratings"] = [r for r in self.p["ratings"] if r["element"] != "Critical Thinking"]
        with self.assertRaises(ValueError):
            fixed_inventory([self.p])

    def test_ambiguous_fixture_id_rejected(self):
        self.p["ratings"].append(row("Critical Thinking", "other-id", 4))
        with self.assertRaises(ValueError):
            fixed_inventory([self.p])

    def test_partition_and_quality_gate(self):
        r = focus_report(self.p, self.inventory)
        self.assertEqual(r["rated_skill_elements"], 13)
        self.assertEqual(r["focus_count"], 8)
        self.assertEqual(r["counts"], {"declared_supported":2,"declared_learning_goal":2,"unknown":4})
        self.assertEqual(r["exclusions"], {"missing_importance":1,"unusable_importance":3,"below_focus_threshold":1})
        self.assertFalse(r["actual_participant"])
        self.assertFalse(r["used_for_interest_rank"])

    def test_level_is_separate_and_unknown_relevance_excluded(self):
        r = focus_report(self.p,self.inventory)
        values = {x["label"]:x for x in r["focus_skills"]}
        self.assertEqual(values["Critical Thinking"]["level"], "5.1")
        self.assertIsNone(values["Programming"]["level"])
        self.assertTrue(all(not x["evidence_verified"] for x in values.values()))

    def test_unknown_only_clarification_no_fabricated_deficit(self):
        r = focus_report(self.p,self.inventory)
        self.assertEqual(len(r["learning_actions"]), 2)
        self.assertEqual(len(r["clarification_actions"]), 3)
        self.assertEqual(r["remaining_unknown"],1)
        self.assertEqual({x["label"] for x in r["learning_actions"]},{"Programming","Mathematics"})
        self.assertTrue(all(x["action"]=="clarify_evidence" for x in r["clarification_actions"]))

    def test_no_usable_ratings_produces_no_actions(self):
        self.p["ratings"] = []
        r = focus_report(self.p,self.inventory)
        self.assertEqual(r["status"],"no_usable_focus")
        self.assertEqual(r["focus_count"],0)
        self.assertEqual(r["learning_actions"],[])

    def test_suppressed_declared_goal_does_not_generate_action(self):
        for r in self.p["ratings"]:
            if r["element"]=="Mathematics" and r["kind"]=="essential_skills":
                r["recommend_suppress"]=True
        r=focus_report(self.p,self.inventory)
        self.assertEqual([x["label"] for x in r["learning_actions"]],["Programming"])
        self.assertEqual(r["declared_outside_focus"][0]["reason"],"unusable_importance")

    def test_pending_crosswalk_enrichment_unavailable_not_zero(self):
        result=esco_context(*blocked())
        self.assertIsNone(result["essential_count"])
        self.assertEqual(result["status"],"unavailable")

    def test_pending_cannot_supply_skill_actions(self):
        gap, plan=blocked()
        plan["task_count"]=1
        with self.assertRaises(ValueError):
            esco_context(gap,plan)

    def test_reviewed_mapping_separate_reference(self):
        result=esco_context(dict(mapping_state="reviewed_exact", status="available",
            essential_count=5, optional_count=2),dict(task_count=5))
        self.assertEqual(result["evidence_mode"],"empty_fictional_evidence")
        self.assertEqual(result["essential_count"],5)

    def test_report_preserves_match_order_and_hash(self):
        r=report_fixture()
        self.assertEqual([x["match"]["rank"] for x in r["roles"]],[1,2,3])
        self.assertFalse(r["personal_serving_authorized"])
        self.assertEqual(r["report_sha256"],digest({k:v for k,v in r.items() if k!="report_sha256"}))

    def test_html_escaped_and_no_personal_claim(self):
        text=render_report(report_fixture())
        self.assertIn("Fixture &lt;1&gt;",text)
        self.assertNotIn("Fixture <1>",text)
        self.assertIn("Not a personal career report.",text)
        self.assertNotIn("<script",text)
        self.assertIn("ESCO gap unavailable",text)

    def test_html_rejects_tampered_report(self):
        r=report_fixture()
        r["roles"][0]["native_focus"]["focus_count"]=999
        with self.assertRaises(ValueError):
            render_report(r)
