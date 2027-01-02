from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from career_clarity.services.onet_candidate_types import CandidateProfile
from career_clarity.services.interest_matcher import candidate_fingerprint
from career_clarity.services.riasec_definition import demo_pairs
from .tests_self_service_logic import bank_for
from . import self_service_matching_logic as logic

def example_catalog():
    # Test-only profiles with distinct vectors. The application never loads these.
    profiles=(CandidateProfile("99-0001.00","Analysis fixture",(2,6,3,1,2,5),"rankable",4),
              CandidateProfile("99-0002.00","Opposite fixture",(6,1,5,7,6,2),"rankable",3),
              CandidateProfile("99-0003.00","Unrated fixture",None,"missing",None))
    return logic.ReferenceCatalog("TEST-ONLY",candidate_fingerprint(profiles),profiles)

class SelfServiceMatchingLogicTests(TestCase):
    def test_own_response_pattern_changes_recommendation(self):
        catalog=example_catalog();bank=bank_for("onet_mini_ip")
        values={str(n):f"v{v}" for n,v in demo_pairs()}
        first=logic.result_projection(logic.rank_from_answers(bank,values,catalog))
        opposite={str(n):f"v{4-v}" for n,v in demo_pairs()}
        second=logic.result_projection(logic.rank_from_answers(bank,opposite,catalog))
        self.assertEqual(first["cards"][0]["title"],"Analysis fixture")
        self.assertEqual(second["cards"][0]["title"],"Opposite fixture")
        for result in (first,second):
            for token in ("pearson","display_r","99-000","fit_category","occupation_interest_vector","TEST-ONLY"):
                self.assertNotIn(token,str(result))
    def test_flat_and_incomplete_no_fabricated_matches(self):
        catalog=example_catalog();bank=bank_for("onet_mini_ip")
        flat={str(q.number):"v2" for q in bank.questions}
        for values,expected in ((flat,"needs_interest_review"),({},"needs_completion")):
            data=logic.result_projection(logic.rank_from_answers(bank,values,catalog))
            self.assertEqual(data["status"],expected);self.assertFalse(data["cards"])
    def test_noninterest_bank_does_not_rank(self):
        with self.assertRaises(ValueError):
            logic.rank_from_answers(bank_for("ipip_50"),{},example_catalog())
    def test_manifest_mismatch_and_duplicate(self):
        expected={"occupation_data.csv":("b"*64,3,100)}
        rows=[("occupation_data.csv","b"*64,3,100)]
        self.assertTrue(logic.manifest_ok(rows,expected))
        for bad in ([],rows+rows,[("occupation_data.csv","a"*64,3,100)]):
            with self.assertRaises(ValueError):logic.manifest_ok(bad,expected)
    def test_rank_input_tamper_even_same_count(self):
        catalog=example_catalog()
        self.assertEqual(logic.checked_profile_content(catalog.profiles,3,2,catalog.candidate_sha),catalog.profiles)
        altered=(replace(catalog.profiles[0],title="Changed"),*catalog.profiles[1:])
        with self.assertRaises(ValueError):logic.checked_profile_content(altered,3,2,catalog.candidate_sha)
    def test_consent_pin_pins_owner_responses_and_reference(self):
        a=SimpleNamespace(pk="attempt",user_id="owner",input_hash="a"*64,bank_fingerprint="b"*64)
        cat=example_catalog();pin=logic.consent_pin(a,cat)
        a.user_id="other"
        self.assertNotEqual(pin,logic.consent_pin(a,cat));a.user_id="owner";a.input_hash="c"*64
        self.assertNotEqual(pin,logic.consent_pin(a,cat));a.input_hash="a"*64
        self.assertNotEqual(pin,logic.consent_pin(a,replace(cat,release_id="changed")))
    def test_browse_independent_sort_and_search(self):
        cat=example_catalog();d=logic.browse_projection(cat,"fixture analysis")
        self.assertEqual(d["total"],1);self.assertEqual(d["cards"][0]["title"],"Analysis fixture")
        d=logic.browse_projection(cat,"unrated")
        self.assertEqual(d["cards"][0]["themes"],[])
        self.assertEqual(logic.browse_projection(cat)["total"],3)
        self.assertEqual(logic.browse_projection(cat,"absent")["total"],0)
        with self.assertRaises(ValueError):logic.browse_projection(cat,"a"*121)
    def test_pagination(self):
        base=example_catalog().profiles[0]
        profiles=tuple(replace(base,code=f"99-{n:04d}.00",title=f"Test career {n:02d}") for n in range(1,26))
        cat=logic.ReferenceCatalog("TEST-ONLY",candidate_fingerprint(profiles),profiles)
        bank=bank_for("onet_mini_ip");values={str(n):f"v{v}" for n,v in demo_pairs()}
        page1=logic.result_projection(logic.rank_from_answers(bank,values,cat,page=1))
        page2=logic.result_projection(logic.rank_from_answers(bank,values,cat,page=2))
        page3=logic.result_projection(logic.rank_from_answers(bank,values,cat,page=3))
        self.assertEqual([len(p["cards"]) for p in (page1,page2,page3)],[10,10,5])
        self.assertEqual(page1["total"],25);self.assertTrue(page1["has_more"]);self.assertFalse(page3["has_more"])
        self.assertNotEqual(page1["cards"][0]["title"],page2["cards"][0]["title"])
        self.assertEqual([len(logic.browse_projection(cat,page=i)["cards"]) for i in (1,2,3)],[12,12,1])
