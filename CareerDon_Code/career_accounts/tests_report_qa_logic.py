from copy import deepcopy
from unittest import TestCase
from career_clarity.services import riasec_definition as ri, ipip_definition as ip, cdra_definition as cd, work_preferences_definition as wp
from .assessment_demo_logic import public_summary, DemoRejected, COUNTS
from .recommendation_qa_logic import qa_match, example_pairs
from .skill_qa_logic import comparison, task_plan, with_checklist
from .report_qa_logic import assessment_row, match_section, skill_section, assemble

def completed():
    return assessment_row("onet_mini_ip","completed",public_summary(ri.score_riasec(ri.demo_pairs()),ri.DIMENSIONS))

def skill():
    d={"SK-01":"has_skill","SK-02":"has_skill","SK-03":"wants_to_learn","SK-04":"unsure"}
    f=["SK-01","SK-06"]
    return skill_section("QA-01",comparison("QA-01",d,f),with_checklist(task_plan("QA-01",d,f),["SK-03:develop_skill"]))

class ReportLogicTests(TestCase):
    def test_all_actual_scoring_adapters(self):
        bank=cd.read_bank()
        pairs=[("onet_mini_ip",ri.score_riasec(ri.demo_pairs()),ri.DIMENSIONS,6),
               ("ipip_50",ip.score_ipip(ip.demo_pairs()),ip.DIMENSIONS,5),
               ("careerdon_cdra",cd.score_cdra(cd.demo_pairs(bank=bank),bank),cd.DIMENSIONS,4),
               ("careerdon_work_preferences",wp.score_work_preferences(wp.demo_pairs()),wp.DIMENSIONS,6)]
        for key,result,dims,size in pairs:
            with self.subTest(key=key):
                row=assessment_row(key,"completed",public_summary(result,dims))
                self.assertEqual(len(row["dimensions"]),size)
                self.assertEqual(row["answered"],COUNTS[key])

    def test_missing_and_incomplete_no_score(self):
        for state in ["missing","in_progress","unavailable"]:
            self.assertEqual(assessment_row("onet_mini_ip",state,answered=12)["dimensions"],[])

    def test_invalid_completion(self):
        bad=public_summary(ri.score_riasec(ri.demo_pairs()),ri.DIMENSIONS)
        for mutate in [{"eligible_for_personal_matching":True},{"fictional_qa_only":False},{"complete":False},
                       {"dimensions":[{"name":"Realistic","code":"R","raw":99}]}]:
            with self.assertRaises(DemoRejected):
                assessment_row("onet_mini_ip","completed",dict(bad,**mutate))

    def test_verified_interest_benchmark(self):
        m=match_section(qa_match(example_pairs("complete")))
        self.assertEqual(m["match_count"],7)
        self.assertEqual(m["rows"][0]["id"],"QA-01")
        self.assertEqual([x["raw"] for x in completed()["dimensions"]],[8,18,10,6,7,16])

    def test_flat_interest_no_rank(self):
        m=match_section(qa_match(example_pairs("flat")))
        self.assertEqual(m["rows"],[])
        self.assertEqual(m["status"],"needs_interest_review")
        self.assertIsNone(match_section(None))

    def test_unsafe_matching_rejected(self):
        with self.assertRaises(DemoRejected):
            match_section(dict(qa_match(example_pairs("complete")),personal_matching_allowed=True))

    def test_skill_partition_and_checklist(self):
        s=skill()
        self.assertEqual((s["essential"],s["supported"],s["needs"],s["unknown"]),(5,2,1,2))
        self.assertEqual((s["reviewed_count"],s["task_count"]),(1,5))
        self.assertEqual(len(s["rows"]),7)

    def test_skill_real_claim_rejected(self):
        d=comparison("QA-01",{},[])
        d["actual_esco_mapping"]=True
        with self.assertRaises(DemoRejected):
            skill_section("QA-01",d,with_checklist(task_plan("QA-01",{},[]),[]))

    def test_empty_report_not_exportable(self):
        data,_=assemble([assessment_row(k,"missing") for k in COUNTS],None,[],0,[])
        self.assertFalse(data["can_save"])

    def test_partial_valid_report_exportable(self):
        data,_=assemble([completed()],None,[],0,[])
        self.assertTrue(data["can_save"])
        self.assertFalse(data["personal_recommendations"])
        self.assertFalse(assemble([completed()],None,[],1,[])[0]["can_save"])
        self.assertFalse(assemble([completed(),assessment_row("ipip_50","unavailable")],None,[],0,[])[0]["can_save"])

    def test_reproducibility_and_pinning(self):
        r=[completed()]
        m=match_section(qa_match(example_pairs("complete")))
        s=[skill()]
        _,digest=assemble(r,m,s,0,[["assessment","id",1]])
        self.assertEqual(digest,assemble(deepcopy(r),deepcopy(m),deepcopy(s),0,[["assessment","id",1]])[1])
        self.assertNotEqual(digest,assemble(r,m,s,0,[["assessment","id",2]])[1])
        self.assertNotEqual(digest,assemble(r,m,[],0,[["assessment","id",1]])[1])

    def test_no_internal_uri_or_raw_responses(self):
        data,_=assemble([completed()],match_section(qa_match(example_pairs("complete"))),[skill()],0,[["secret-pin"]])
        for prohibited in ("http://","secret-pin","input_hash","'responses':","onet_code","bank_fingerprint"):
            self.assertNotIn(prohibited,str(data))
