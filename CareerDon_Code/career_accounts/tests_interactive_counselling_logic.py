"""Pure unittest tests, including legitimate bank fixtures and synthetic roles."""
from decimal import Decimal
from unittest import TestCase
from career_clarity.services.interest_matcher import CandidateProfile,candidate_fingerprint
from .interactive_demo_logic import (question_banks,initial_answers,compute,selected_card,report_for,
    profile_document,seal_catalog,validate_catalog,validated_answers)
from .source_review_logic import digest

def demo_fixture():
    profiles=[
        CandidateProfile("15-2051.00","Synthetic role A",tuple(map(Decimal,(2,6,3,2,2,5))),"rankable",3),
        CandidateProfile("15-1254.00","Synthetic role B",tuple(map(Decimal,(5,2,6,3,5,2))),"rankable",3),
        CandidateProfile("15-1234.00","Synthetic role without profile",None,"missing",None),
    ]
    focus=[{"key":digest("test"),"label":"Testing"}]
    roles=[profile_document(p,focus if p.interest_vector else []) for p in profiles]
    doc=seal_catalog(roles,"0"*64)
    doc["candidate_sha256"]=candidate_fingerprint(profiles)
    doc["report_sha256"]=digest({k:v for k,v in doc.items() if k!="report_sha256"})
    return doc,profiles

class InteractiveDemoLogicTests(TestCase):
    def setUp(self):
        self.doc,self.profiles=demo_fixture()
        self.banks=question_banks()
        self.answers=initial_answers()
    def test_question_counts_real_wording_no_keys(self):
        self.assertEqual([len(q) for q in self.banks.values()],[30,50,24,12])
        for questions in self.banks.values():
            self.assertEqual(len({q["prompt"] for q in questions}),len(questions))
            for q in questions:
                self.assertEqual(set(q),{"number","prompt","options"})
                for o in q["options"]:
                    self.assertEqual(set(o),{"value","label"})
    def test_catalog_pin_and_tamper(self):
        pin=self.doc["candidate_sha256"]
        self.assertEqual(validate_catalog(self.doc,count=3,rankable=2,expected_pin=pin),self.profiles)
        self.doc["roles"][0]["title"]="Changed"
        with self.assertRaises(ValueError):
            validate_catalog(self.doc,count=3,rankable=2,expected_pin=pin)
        self.doc["report_sha256"]=digest({k:v for k,v in self.doc.items() if k!="report_sha256"})
        with self.assertRaises(ValueError):
            validate_catalog(self.doc,count=3,rankable=2,expected_pin=pin)
    def calculate(self):
        return compute(self.answers,self.banks,self.profiles,self.doc["roles"])
    def test_dynamic_results_and_no_optional_weight(self):
        initial=self.calculate()
        self.assertEqual(initial["cards"][0]["title"],"Synthetic role A")
        for key in ("personality","reasoning","preferences"):
            self.answers[key]={n:"" for n in self.answers[key]}
        self.assertEqual(self.calculate()["cards"],initial["cards"])
        vector=[4,0,4,1,4,0]
        self.answers["interests"]={str(n):str(vector[(n-1)%6]) for n in range(1,31)}
        self.assertEqual(self.calculate()["cards"][0]["title"],"Synthetic role B")
    def test_flat_and_incomplete(self):
        self.answers["interests"]={str(n):"2" for n in range(1,31)}
        self.assertEqual(self.calculate()["cards"],[])
        self.answers["interests"]["1"]=""
        self.assertEqual(self.calculate()["status"],"needs_completion")
    def test_invalid_response_and_plan(self):
        card=selected_card(self.calculate(),"1")
        key=card["role"]["focus"][0]["key"]
        self.assertEqual(report_for(card,{key:"unknown"})["goals"],0)
        self.assertEqual(report_for(card,{key:"learning_goal"})["goals"],1)
        with self.assertRaises(ValueError):
            report_for(card,{key:"expert"})
        with self.assertRaises(ValueError):
            selected_card(self.calculate(),"999")
        self.answers["interests"]["1"]="99"
        with self.assertRaises(ValueError):
            validated_answers(self.answers,self.banks)
