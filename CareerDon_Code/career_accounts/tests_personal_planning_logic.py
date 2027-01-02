"""Synthetic test-only skill rows and review decisions; not real participant evidence."""
from copy import deepcopy
from datetime import date,timedelta
from unittest import TestCase
from .personal_planning_logic import (
    CHECKS,packet_for,checked_record,verify_record,role_pin,derive_focus,normalize_choices,plan_summary)
from .source_review_logic import digest

def rating(element,label,value,*,scale="IM",suppress=False,relevance=None,kind="essential_skills",row=2):
    return dict(kind=kind,element_id=element,element=label,scale_id=scale,
        scale_min="1" if scale=="IM" else "0",scale_max="5" if scale=="IM" else "7",
        value=str(value),recommend_suppress=suppress,not_relevant=relevance,
        provenance=dict(file=kind+".csv",sha256="1"*64,logical_row=row),source_date="12/2026")

def skill_fixture():
    return [
        rating("1","Fixture reading",4,row=2),
        rating("2","Fixture programming",3.5,kind="transferable_skills",row=3),
        rating("3","Fixture writing",3,row=4),
        rating("4","Low priority",2,row=5),
        rating("5","Suppressed",5,suppress=True,row=6),
        rating("6","Unknown quality",5,suppress=None,row=7),
        rating("7","Not relevant",5,relevance=True,row=8),
        rating("1","Fixture reading",6,scale="LV",relevance=False,row=9),
    ]

def approved_fixture(expected,now):
    p=deepcopy(expected)
    p["review"].update(decision="authorize_local_career_planning",reviewer="TEST ONLY",reference="TEST fixture",
        expiry_date=(now+timedelta(days=1)).isoformat(),evidence_sha256="d"*64,
        attribution="Planning fixture attribution",attribution_placement="inline_required",retention_contact="Test only")
    p["review"]["checks"]={k:dict(decision="supported",notes="Synthetic test-only fixture.") for k in CHECKS}
    return p

class PersonalPlanningLogicTests(TestCase):
    def setUp(self):
        self.rows=skill_fixture()
        self.now=date(2026,12,28)
        self.match=dict(expiry="2027-01-02",authorization_digest="5"*64)
        self.expected=packet_for(self.match,{"99-0001.00":role_pin("99-0001.00",self.rows)})
        self.review=approved_fixture(self.expected,self.now)
        self.focus=derive_focus(self.rows)

    def test_exact_focus_and_quality_exclusions(self):
        self.assertEqual([r["label"] for r in self.focus],["Fixture reading","Fixture programming","Fixture writing"])
        self.assertEqual(set(self.focus[0]),{"key","label"})

    def test_fingerprint_order_independent_but_bound_to_all_rows(self):
        pin=role_pin("99-0001.00",self.rows)
        self.assertEqual(pin,role_pin("99-0001.00",list(reversed(self.rows))))
        altered=deepcopy(self.rows);altered[4]["recommend_suppress"]=False
        self.assertNotEqual(pin,role_pin("99-0001.00",altered))
        self.assertNotEqual(pin,role_pin("99-0002.00",self.rows))

    def test_duplicate_invalid_provenance_and_bad_scale_rejected(self):
        with self.assertRaises(ValueError):derive_focus(self.rows+[self.rows[0]])
        for key,value in (("provenance",{}),("value","nan"),("scale_min","0"),("not_relevant","false")):
            rows=deepcopy(self.rows);rows[0][key]=value
            with self.assertRaises(ValueError):derive_focus(rows)

    def test_partition_and_no_unknown_deficit(self):
        choices=dict(zip((r["key"] for r in self.focus),("experience","learning_goal","unknown")))
        data=plan_summary(self.focus,choices)
        self.assertEqual((data["experience"],data["goals"],data["unknown"]),(1,1,1))
        self.assertEqual([r["label"] for r in data["learning"]],["Fixture programming"])
        self.assertEqual([r["label"] for r in data["clarify"]],["Fixture writing"])
        self.assertNotIn("score",data)

    def test_unknown_default_never_generates_learning_goals(self):
        data=plan_summary(self.focus,{r["key"]:"unknown" for r in self.focus})
        self.assertEqual(data["unknown"],3)
        self.assertEqual(data["learning"],[])

    def test_missing_extra_and_invalid_choices_rejected(self):
        valid={r["key"]:"unknown" for r in self.focus}
        for choices in ({},dict(valid,forged="experience"),{**valid,self.focus[0]["key"]:"expert"}):
            with self.assertRaises(ValueError):normalize_choices(self.focus,choices)
        self.assertEqual(normalize_choices(self.focus,valid),valid)

    def test_current_record_verifies(self):
        record,end=checked_record(self.review,self.expected,self.now,"d"*64)
        self.assertEqual(verify_record(record,digest(record),self.match,self.now,end)["decision"],"authorize_local_career_planning")

    def test_unreviewed_wrong_evidence_or_denied_check(self):
        with self.assertRaises(ValueError):checked_record(self.expected,self.expected,self.now,"d"*64)
        with self.assertRaises(ValueError):checked_record(self.review,self.expected,self.now,"e"*64)
        p=deepcopy(self.review);p["review"]["checks"][CHECKS[0]]["decision"]="not_reviewed"
        with self.assertRaises(ValueError):checked_record(p,self.expected,self.now,"d"*64)

    def test_changed_scope_or_parent_and_expiry_blocks(self):
        record,end=checked_record(self.review,self.expected,self.now,"d"*64)
        with self.assertRaises(ValueError):verify_record(record,digest(record),{**self.match,"expiry":"2027-01-01"},self.now,end)
        with self.assertRaises(ValueError):verify_record(record,digest(record),self.match,end+timedelta(days=1),end)
        record["scope"]="Changed"
        with self.assertRaises(ValueError):verify_record(record,digest(record),self.match,self.now,end)

    def test_expiry_cannot_exceed_parent(self):
        self.review["review"]["expiry_date"]="2027-01-03"
        with self.assertRaises(ValueError):checked_record(self.review,self.expected,self.now,"d"*64)
