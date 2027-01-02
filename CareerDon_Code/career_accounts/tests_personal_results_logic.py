"""No real participant data: synthetic responses passed through the existing scorers."""
from copy import deepcopy
from unittest import TestCase
from .assessment_demo_logic import DemoRejected
from .interest_pilot_logic import score_interest
from .extended_pilot_logic import score_pilot
from .tests_interest_pilot_logic import bank_fixture as interest_bank
from .tests_extended_pilot_logic import bank_fixture as extended_bank
from .personal_results_logic import project_summary
from career_clarity.services.cdra_definition import demo_pairs


def sample(key):
    if key=="onet_mini_ip":
        bank=interest_bank()
        result=score_interest(bank,{str(n):"v2" for n in range(1,31)})
    else:
        bank=extended_bank(key)
        values=({str(n):v for n,v in demo_pairs("all_correct")} if key=="careerdon_cdra"
                else {str(q.number):"v5" if key=="ipip_50" else "v3" for q in bank.questions})
        result=score_pilot(bank,values)
    return bank,result


class PersonalResultProjectionTests(TestCase):
    def project(self,key):
        bank,result=sample(key)
        return project_summary(key,result,bank.dimensions.values())

    def test_interest_range_and_flat_case(self):
        r=self.project("onet_mini_ip")
        self.assertEqual((r["minimum"],r["maximum"]),(0,20))
        self.assertEqual([x["raw"] for x in r["rows"]],[10]*6)
        self.assertIn("All totals are equal",r["note"])

    def test_interest_ties_not_arbitrarily_ranked(self):
        bank=interest_bank()
        values={str(n):"v2" for n in range(1,31)}
        # Pick two equal leading totals by using the first item in two dimensions.
        # Find the mapping as actually defined in the scorer via scores, not guess its order.
        indexes=[]
        for n in range(1,31):
            candidate={**values,str(n):"v4"}
            raws=[r["raw"] for r in score_interest(bank,candidate)["dimensions"]]
            if raws.index(12) not in [i for _,i in indexes]:
                indexes.append((n,raws.index(12)))
            if len(indexes)==2:break
        for n,_ in indexes:values[str(n)]="v4"
        r=project_summary("onet_mini_ip",score_interest(bank,values),bank.dimensions.values())
        self.assertIn("(tie)",r["note"])
        for _,i in indexes:self.assertIn(r["rows"][i]["label"],r["note"])

    def test_personality_real_reverse_scoring_raw_ranges(self):
        r=self.project("ipip_50")
        self.assertEqual([x["raw"] for x in r["rows"]],[30,34,34,18,38])
        self.assertEqual((r["minimum"],r["maximum"]),(10,50))
        self.assertEqual(r["note"],"")

    def test_reasoning_counts_and_total(self):
        r=self.project("careerdon_cdra")
        self.assertEqual(r["practice_total"],24)
        self.assertTrue(r["is_practice"])
        self.assertEqual([x["raw"] for x in r["rows"]],[6]*4)

    def test_preferences_means_and_ranges(self):
        r=self.project("careerdon_work_preferences")
        self.assertEqual((r["minimum"],r["maximum"]),(2,10))
        self.assertEqual([x["mean"] for x in r["rows"]],[3]*6)
        self.assertTrue(all(x["has_mean"] for x in r["rows"]))

    def test_invalid_scope_incomplete_and_bad_type_rejected(self):
        bank,result=sample("ipip_50")
        for field,value in (("personal_matching_authorized",True),("answered_count",49),("answered_count",50.0)):
            with self.subTest(field=field,value=value),self.assertRaises(DemoRejected):
                project_summary("ipip_50",{**result,field:value},bank.dimensions.values())
        for bad in (True,9,51,30.0):
            r=deepcopy(result);r["dimensions"][0]["raw"]=bad
            with self.assertRaises(DemoRejected):project_summary("ipip_50",r,bank.dimensions.values())

    def test_dimension_order_and_count_rejected(self):
        bank,result=sample("onet_mini_ip")
        for rows in (result["dimensions"][::-1],result["dimensions"][:-1]):
            with self.assertRaises(DemoRejected):
                project_summary("onet_mini_ip",{**result,"dimensions":rows},bank.dimensions.values())

    def test_bad_derived_totals_means_and_flat_flags_rejected(self):
        for key,field,value in (("careerdon_cdra","total_correct",23),
                                ("onet_mini_ip","all_interests_equal",False),
                                ("careerdon_work_preferences","flat",False)):
            bank,result=sample(key)
            with self.assertRaises(DemoRejected):
                project_summary(key,{**result,field:value},bank.dimensions.values())
        bank,result=sample("careerdon_work_preferences")
        result["dimensions"][0]["mean"]=5
        with self.assertRaises(DemoRejected):project_summary("careerdon_work_preferences",result,bank.dimensions.values())

    def test_projection_never_returns_record_or_technical_metadata(self):
        bank,result=sample("ipip_50")
        # The DB layer would reject tampering; the projection is also allowlisted.
        result["input_hash"]="private-test-hash"
        result["dimensions"][0]["response"]="private-test-response"
        out=project_summary("ipip_50",result,bank.dimensions.values())
        self.assertNotIn("private-test",str(out))
        self.assertNotIn("personal_matching_authorized",out)
