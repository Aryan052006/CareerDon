from unittest import TestCase
from .skill_qa_catalog import ROLE_SKILLS, UNAVAILABLE, rows_for, role_hash
from .skill_qa_logic import comparison, task_plan, normalized, checked_actions, with_checklist
from .assessment_demo_logic import DemoRejected

D={"SK-01":"has_skill","SK-02":"has_skill","SK-03":"wants_to_learn","SK-04":"unsure"}
F=["SK-06","SK-01"]

class SkillQALogicTests(TestCase):
    def test_fixture_catalog(self):
        self.assertEqual((len(ROLE_SKILLS),len(UNAVAILABLE)),(12,2))
        for role in ROLE_SKILLS:
            rows=rows_for(role)
            self.assertEqual(len({s.id for s,_ in rows}),7)
            self.assertEqual([r for _,r in rows].count("essential"),5)

    def test_role_pinning(self):
        self.assertEqual(role_hash("QA-01"),role_hash("QA-01"))
        self.assertNotEqual(role_hash("QA-01"),role_hash("QA-11"))
        self.assertEqual(len(role_hash("QA-01")),64)

    def test_defaults_unknown(self):
        r=comparison("QA-01",{},[])
        self.assertEqual((r["essential"],r["supported"],r["needs"],r["unknown"]),(5,0,0,5))

    def test_partition(self):
        r=comparison("QA-01",D,F)
        self.assertEqual((r["essential"],r["supported"],r["needs"],r["unknown"]),(5,2,1,2))
        self.assertEqual(r["optional_counts"]["unknown"],2)
        self.assertEqual(r["essential_rows"][3]["reason"],"Explicitly unsure")

    def test_optional_excluded_from_essential(self):
        r=comparison("QA-01",dict(D,**{"SK-06":"wants_to_learn"}),[])
        self.assertEqual(r["needs"],1)
        self.assertEqual(r["optional_counts"]["explicit_learning_need"],1)

    def test_invalid_input(self):
        for d,f in [({"SK-40":"has_skill"},[]),({"SK-01":"mastered"},[]),(D,["SK-40"]),(D,["SK-01","SK-01"]),(D,"SK-01")]:
            with self.subTest(d=d,f=f), self.assertRaises(DemoRejected):
                normalized("QA-01",d,f)

    def test_focus_canonical(self):
        self.assertEqual(normalized("QA-01",D,F)[1],["SK-01","SK-06"])

    def test_plan_for_mixed_evidence(self):
        p=task_plan("QA-01",D,F)
        self.assertEqual(p["task_count"],5)
        self.assertEqual([x["id"] for x in p["phases"]],
                         ["clarify_essential","learn_essential","explore_optional","document_supported"])
        self.assertEqual(task_plan("QA-01",D,[])["task_count"],3)
        self.assertEqual(p["phases"][1]["actions"][0]["id"],"SK-03:develop_skill")

    def test_unknown_not_learning_deficit(self):
        p=task_plan("QA-01",{},[])
        self.assertEqual(p["task_count"],5)
        self.assertEqual([x["id"] for x in p["phases"]],["clarify_essential"])

    def test_unavailable_mapping(self):
        for role in UNAVAILABLE:
            r=comparison(role,{},[])
            self.assertFalse(r["available"])
            self.assertIsNone(r["essential"])
            p=task_plan(role,{},[])
            self.assertFalse(p["available"])
            self.assertEqual(p["phases"],[])

    def test_checklist(self):
        p=task_plan("QA-01",D,F)
        a="SK-03:develop_skill"
        self.assertEqual(with_checklist(p,[a])["reviewed_count"],1)
        self.assertTrue(with_checklist(p,[a])["phases"][1]["actions"][0]["reviewed"])
        for ids in [[a,a],["unrecognized"],a]:
            with self.assertRaises(DemoRejected):
                checked_actions(p,ids)

    def test_no_real_claims_or_uris(self):
        for r in [comparison("QA-01",D,F),task_plan("QA-01",D,F)]:
            self.assertTrue(r["fictional_only"])
            self.assertFalse(r["actual_esco_mapping"])
            self.assertFalse(r["used_for_interest_rank"])
            self.assertNotIn("http://",str(r))
