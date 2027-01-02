from copy import deepcopy
from datetime import date,timedelta
from unittest import TestCase
from .source_review_logic import CORE,CATALOG,SCOPE as REFERENCE_SCOPE,digest
from .knowledge_qa_logic import assemble_report,source_pins
from .reference_lifecycle_logic import audit_pin
from .personal_matching_logic import active_snapshot_pin,packet_for,checked_record,verify_record,career_cards,CHECKS
from career_clarity.services.onet_candidate_types import CandidateProfile
from career_clarity.services.riasec_definition import demo_pairs

def reference_fixture():
    rows={k:dict(release_id="fixture-"+k,version=v,region=region,manifest_files=count,
        manifest_sha256="a"*64,registry_sha256="b"*64,blockers=[],files=[{"parser_version":"fixture-parser"}],
        approval="permitted_for_product" if k in CORE else "research_only",review_pin_valid=k in CORE,
        publisher="Test",source_url="https://example.invalid",license_url="") for k,(v,region,role,count) in CATALOG.items()}
    audits={k:{"technical":"PASS","release_id":rows[k]["release_id"]} for k in CATALOG}
    report=assemble_report(rows,audits,recorded_at="fixture",snapshot_id="fixture-snapshot")
    review=dict(qa_decision="pass_reference_qa",activation_decision="activate_reference_only",qa_reviewer="TEST",
                activation_reviewer="TEST",review_reference="TEST",limitations="TEST",evidence_sha256="c"*64)
    qa=dict(stage="26",scope=REFERENCE_SCOPE,qa_executed=True,personal_serving_authorized=False,nco_included=False,
            content_audit=report,audit_content_sha256=audit_pin(report),review=review,source_pins=source_pins(rows,core_only=True))
    s=dict(id="fixture-snapshot",version="fixture",active=True,qa_status="passed",qa_report=qa,
           memberships={r:rows[k]["release_id"] for k,(_,_,r,_) in CORE.items()},
           parser_versions={r:["fixture-parser"] for _,_,r,_ in CORE.values()})
    return s,rows

def approved_fixture(expected,now):
    p=deepcopy(expected)
    p["review"].update(decision="authorize_local_interest_matching",reviewer="TEST fixture",reference="TEST ONLY",
                       expiry_date=(now+timedelta(days=1)).isoformat(),evidence_sha256="d"*64,
                       attribution="Test required attribution",attribution_placement="inline_required",retention_contact="TEST contact")
    p["review"]["checks"]={k:{"decision":"supported","notes":"Synthetic test fixture ONLY."} for k in CHECKS}
    return p

class PersonalMatchingLogicTests(TestCase):
    def setUp(self):
        self.now=date(2026,12,28);self.s,self.rows=reference_fixture()
        self.expected=packet_for(active_snapshot_pin(self.s,self.rows),dict(expiry="2027-01-01",release_id="pilot"),"e"*64)
        self.packet=approved_fixture(self.expected,self.now)
    def test_current_snapshot_and_review(self):
        record,expiry=checked_record(self.packet,self.expected,self.now,"d"*64)
        self.assertEqual(verify_record(record,digest(record),self.expected,self.now,expiry)["decision"],"authorize_local_interest_matching")
        self.assertFalse(record["public_deployment"])
    def test_reference_only_not_personal_authorization(self):
        with self.assertRaises(ValueError):checked_record(self.expected,self.expected,self.now,"d"*64)
    def test_inactive_or_stale_snapshot_blocks(self):
        for field,value in (("active",False),("qa_status","draft"),("memberships",{})):
            with self.subTest(field=field),self.assertRaises(ValueError):active_snapshot_pin({**self.s,field:value},self.rows)
        self.rows["esco"]["registry_sha256"]="f"*64
        with self.assertRaises(ValueError):active_snapshot_pin(self.s,self.rows)
    def test_bad_audit_digest_blocks(self):
        self.s["qa_report"]["content_audit"]["audits"]["onet_database"]["technical"]="FAIL"
        with self.assertRaises(ValueError):active_snapshot_pin(self.s,self.rows)
    def test_source_missing_approval_blocks(self):
        self.rows["onet_database"]["review_pin_valid"]=False
        with self.assertRaises(ValueError):active_snapshot_pin(self.s,self.rows)
    def test_expiry_scope_and_evidence_checks(self):
        for field,value in (("expiry_date","2027-01-03"),("attribution_placement","not_reviewed"),("evidence_sha256","e"*64)):
            p=deepcopy(self.packet);p["review"][field]=value
            with self.assertRaises(ValueError):checked_record(p,self.expected,self.now,"d"*64)
        p=deepcopy(self.packet);p["review"]["checks"][CHECKS[0]]["decision"]="not_reviewed"
        with self.assertRaises(ValueError):checked_record(p,self.expected,self.now,"d"*64)
    def test_changed_pilot_and_candidate_block(self):
        for field,value in (("pilot",{"release_id":"other"}),("candidate_sha256","f"*64)):
            expected={**self.expected,field:value}
            with self.assertRaises(ValueError):checked_record(self.packet,expected,self.now,"d"*64)
    def test_scope_and_authorization_integrity(self):
        record,expiry=checked_record(self.packet,self.expected,self.now,"d"*64)
        with self.assertRaises(ValueError):verify_record(record,"f"*64,self.expected,self.now,expiry)
        with self.assertRaises(ValueError):verify_record(record,digest(record),self.expected,expiry+timedelta(days=1),expiry)
    def test_actual_scorer_match_projection(self):
        profile=CandidateProfile("99-0001.00","Fixture career",(2,6,3,1,2,5),"rankable",2)
        r=career_cards(demo_pairs("complete"),[profile])
        self.assertEqual(r["status"],"matched")
        self.assertEqual(r["cards"][0]["title"],"Fixture career")
        for text in ("99-0001.00","pearson","display_r","rank","fit_category","occupation_interest_vector"):
            self.assertNotIn(text,str(r))
    def test_flat_incomplete_missing_and_negative_never_force_match(self):
        p=CandidateProfile("99-0001.00","Fixture career",(2,6,3,1,2,5),"rankable",2)
        for mode in ("flat","incomplete"):
            self.assertEqual(career_cards(demo_pairs(mode),[p])["cards"],[])
        missing=CandidateProfile("99-0002.00","Missing",None,"missing",None)
        self.assertEqual(career_cards(demo_pairs("complete"),[missing])["cards"],[])
        opposite=CandidateProfile("99-0003.00","Opposite",(6,1,5,7,6,2),"rankable",None)
        self.assertEqual(career_cards(demo_pairs("complete"),[opposite])["cards"],[])
