from copy import deepcopy
from unittest import TestCase
from .services.learning_pathway import build_pathway, fixture_pathway, pathway_summary
from .services.skill_gap import Declaration, analyze_skills, fixture_report, unavailable
from .tests_skill_gap import REL, skill


def analyze(req, declarations=()):
    return analyze_skills(req, declarations, esco_release_id=REL, mapping_state="reviewed_exact")


def phases(plan):
    return {p["phase_id"]: p["action_count"] for p in plan["phases"]}


def actions(plan):
    return [a for p in plan["phases"] for a in p["actions"]]


class LearningPathwayTests(TestCase):
    def test_fixture_partition(self):
        p = fixture_pathway()
        self.assertEqual(phases(p), {"clarify_essential":2,"learn_essential":1})
        self.assertEqual(p["task_count"],3)
        self.assertEqual(p["unselected_optional_unknown_count"],2)
        self.assertEqual(p["skill_evidence_summary"]["supported_count"],2)

    def test_pending_has_no_action(self):
        p = build_pathway(unavailable("pending_review"))
        self.assertEqual(p["learning_plan_status"],"skill_mapping_unavailable")
        self.assertIsNone(p["skill_evidence_summary"]["essential_count"])
        self.assertEqual(p["phases"],[])

    def test_all_unreviewed_states_fail_closed(self):
        for state in ("ambiguous","invalid","rejected","no_exact"):
            with self.subTest(state=state):
                p=build_pathway(unavailable(state))
                self.assertEqual(p["task_count"],0)
                self.assertEqual(p["pathway_status"],"unknown")

    def test_unknown_is_assessment_not_learning(self):
        p=build_pathway(analyze([skill(1),skill(2)]))
        self.assertEqual(phases(p),{"clarify_essential":2})
        self.assertTrue(all(a["action"]=="clarify_skill_evidence" for a in actions(p)))

    def test_explicit_learning_needs_are_actionable(self):
        p=build_pathway(analyze([skill(1)],[Declaration(REL,skill(1).uri,"wants_to_learn")]))
        self.assertEqual(phases(p),{"learn_essential":1})
        self.assertEqual(actions(p)[0]["action"],"develop_skill")

    def test_conflict_stays_unknown(self):
        u=skill(1).uri
        p=build_pathway(analyze([skill(1)],[Declaration(REL,u,"has_skill","self_report"),
                                                  Declaration(REL,u,"wants_to_learn")]))
        self.assertEqual(actions(p)[0]["evidence_reason"],"conflicting_declarations")
        self.assertEqual(actions(p)[0]["action"],"clarify_skill_evidence")

    def test_selected_unknown_optional_stays_optional(self):
        u=skill(2,"optional").uri
        p=build_pathway(analyze([skill(1),skill(2,"optional")]),focus_uris=[u])
        self.assertEqual(phases(p),{"clarify_essential":1,"explore_optional":1})
        self.assertEqual(actions(p)[1]["relation"],"optional")
        self.assertEqual(actions(p)[1]["action"],"clarify_skill_evidence")

    def test_explicit_optional_need_not_promoted(self):
        p=build_pathway(analyze([skill(1),skill(2,"optional")],
                         [Declaration(REL,skill(2).uri,"wants_to_learn")]))
        self.assertEqual(phases(p),{"clarify_essential":1,"explore_optional":1})
        self.assertEqual(p["skill_evidence_summary"]["learning_need_count"],0)

    def test_focus_priority_within_phase(self):
        p=build_pathway(analyze([skill(1),skill(2),skill(3)]),focus_uris=[skill(3).uri,skill(2).uri])
        self.assertEqual([a["skill_uri"] for a in actions(p)],[skill(3).uri,skill(2).uri,skill(1).uri])
        self.assertTrue(actions(p)[0]["user_selected_focus"])

    def test_supported_only_if_selected(self):
        d=[Declaration(REL,skill(1).uri,"has_skill","self_report")]
        gap=analyze([skill(1)],d)
        self.assertEqual(build_pathway(gap)["learning_plan_status"],"no_learning_actions_identified")
        p=build_pathway(gap,focus_uris=[skill(1).uri])
        self.assertEqual(phases(p),{"document_supported":1})
        self.assertFalse(actions(p)[0]["evidence_verified"])

    def test_nonmember_focus_rejected(self):
        with self.assertRaisesRegex(ValueError,"reviewed requirement set"):
            build_pathway(analyze([skill(1)]),focus_uris=[skill(2).uri])

    def test_invalid_or_duplicate_focus_rejected(self):
        for focus in (["Python"],[skill(1).uri]*2,skill(1).uri):
            with self.subTest(focus=focus), self.assertRaises(ValueError):
                build_pathway(analyze([skill(1)]),focus_uris=focus)

    def test_focus_deferred_when_unreviewed(self):
        p=build_pathway(unavailable("pending_review"),focus_uris=[skill(1).uri])
        self.assertEqual(p["focus_validation_status"],"deferred_unreviewed_mapping")
        self.assertEqual(p["task_count"],0)

    def test_no_essential_requirements_does_not_create_rate(self):
        p=build_pathway(analyze([skill(1,"optional")],
                          [Declaration(REL,skill(1).uri,"wants_to_learn")]))
        self.assertIsNone(p["skill_evidence_summary"]["essential_count"])
        self.assertIsNone(p["skill_evidence_summary"]["documented_overlap"])
        self.assertEqual(phases(p),{"explore_optional":1})

    def test_invalid_partition_rejected(self):
        r=fixture_report()
        r["unknown_count"]=0
        with self.assertRaisesRegex(ValueError,"does not reconcile"):
            build_pathway(r)

    def test_duplicate_skill_rejected(self):
        r=fixture_report()
        r["essential_skills"].append(deepcopy(r["essential_skills"][0]))
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            build_pathway(r)

    def test_tampered_unreviewed_report_rejected(self):
        r=unavailable("pending_review")
        r["essential_skills"]=fixture_report()["essential_skills"]
        with self.assertRaisesRegex(ValueError,"Unreviewed"):
            build_pathway(r)

    def test_nonexplicit_learning_reason_rejected(self):
        r=fixture_report()
        row=next(x for x in r["essential_skills"] if x["state"]=="explicit_learning_need")
        row["reason"]="not_assessed"
        with self.assertRaisesRegex(ValueError,"explicitly declared"):
            build_pathway(r)

    def test_determinism_and_no_mutation(self):
        r=fixture_report()
        before=deepcopy(r)
        p=build_pathway(r)
        self.assertEqual(p,build_pathway(r))
        self.assertEqual(r,before)
        summary=pathway_summary(p)
        self.assertEqual(summary["task_count"],p["task_count"])
        self.assertEqual(summary["phases"][0]["remaining_actions"],1)
        self.assertIn("actions",p["phases"][0])
        self.assertNotIn("actions",summary["phases"][0])

    def test_no_claimed_courses_time_or_indian_eligibility(self):
        p=fixture_pathway()
        self.assertEqual(p["pathway_status"],"unknown")
        self.assertEqual(p["indian_qualification_status"],"unknown")
        self.assertEqual(p["local_prerequisite_evidence"],[])
        self.assertIsNone(p["estimated_total_duration"])
        self.assertTrue(all(a["prerequisite_status"]=="unknown" and a["recommended_courses"]==[]
                            and a["estimated_duration"] is None for a in actions(p)))

    def test_rank_unchanged_policy_and_synthetic_label(self):
        p=fixture_pathway()
        self.assertFalse(p["used_for_interest_rank"])
        self.assertFalse(p["actual_participant"])
        self.assertFalse(p["actual_esco_mapping"])

    def test_real_size_synthetic_partition(self):
        from .services.skill_gap import synthetic_declarations
        req=[skill(i) for i in range(1,64)]+[skill(i,"optional") for i in range(64,98)]
        p=build_pathway(analyze(req,synthetic_declarations(req,REL)))
        self.assertEqual(phases(p),{"clarify_essential":43,"learn_essential":8})
        self.assertEqual(p["task_count"],51)
        self.assertEqual(p["unselected_optional_unknown_count"],34)
