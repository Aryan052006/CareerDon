from copy import deepcopy
from datetime import date, timedelta
from types import SimpleNamespace
from unittest import TestCase
from .assessment_demo_logic import Question, fingerprint, DemoRejected
from .assessment_review_logic import packet_for, CHECKS
from .interest_pilot_logic import (KEY,SCOPE,NOTICE_VERSION,prepare_packet,
    validate_authorization,verify_release,score_interest,attempt_hash,verify_attempt)
from career_clarity.services.riasec_definition import score_riasec, DIMENSIONS

def fixtures():
    row=dict(key=KEY,technical_check="passed",blockers=[],version_id="test-version",version="fixture",
             scoring_version="fixture-scoring",bank_fingerprint="a"*64)
    draft=SimpleNamespace(pk="test-draft",state="draft",bank_version_id=row["version_id"],
             bank_version_tag=row["version"],scoring_version=row["scoring_version"],
             bank_fingerprint=row["bank_fingerprint"],metadata_fingerprint=fingerprint(row))
    from .assessment_demo_logic import COUNTS
    r=packet_for({k:row if k==KEY else {"key":k} for k in COUNTS})
    review=r["instruments"][0]["review"]
    review.update(reviewer="Synthetic test",review_reference="TEST only",reviewed_on=date.today().isoformat(),
                  evidence_sha256="b"*64)
    for c in CHECKS:
        review["checks"][c]={"decision":"supported","notes":"Synthetic unit test fixture only."}
    p=prepare_packet(row,draft)
    p["authorization"].update(decision="authorize_local_research_pilot",reviewer="Synthetic test",
        reference="TEST only",expiry_date=(date.today()+timedelta(days=10)).isoformat(),
        review_evidence_sha256="b"*64,authorization_evidence_sha256="c"*64,
        attribution="Synthetic test credit",attribution_placement="separate_credits",
        retention_contact="Synthetic test contact")
    return row,draft,r,p

def bank_fixture():
    return SimpleNamespace(questions=tuple(Question(n,"Invented fixture wording",tuple((f"v{i}",f"Fixture choice {i}",i) for i in range(5)))
        for n in range(1,31)),scorer=score_riasec,dimensions=DIMENSIONS,fingerprint="a"*64)

class InterestPilotLogicTests(TestCase):
    def setUp(self):
        self.row,self.draft,self.review,self.packet=fixtures()
    def validate(self):
        return validate_authorization(self.packet,self.row,self.draft,self.review,"b"*64,"c"*64,date.today())
    def test_current_draft(self):
        self.assertEqual(prepare_packet(self.row,self.draft)["scope"],SCOPE)
    def test_stale_draft(self):
        self.draft.metadata_fingerprint="e"*64
        with self.assertRaises(DemoRejected): self.validate()
    def test_blank_packet_blocks(self):
        self.packet=prepare_packet(self.row,self.draft)
        with self.assertRaises(DemoRejected): self.validate()
    def test_incomplete_stage23_review_blocks(self):
        self.review["instruments"][0]["review"]["checks"]["measurement_and_use"]={"decision":"blocked","notes":"Test only"}
        with self.assertRaises(DemoRejected): self.validate()
    def test_evidence_hash_mismatch(self):
        self.packet["authorization"]["authorization_evidence_sha256"]="d"*64
        with self.assertRaises(DemoRejected): self.validate()
    def test_wrong_notice_pin(self):
        self.packet["notice_version"]="other"
        with self.assertRaises(DemoRejected): self.validate()
    def test_expiry_bound(self):
        self.packet["authorization"]["expiry_date"]=(date.today()+timedelta(days=31)).isoformat()
        with self.assertRaises(DemoRejected): self.validate()
    def test_no_credit_rule_blocks(self):
        self.packet["authorization"]["attribution_placement"]="not_reviewed"
        with self.assertRaises(DemoRejected): self.validate()
    def test_explicit_scope_only(self):
        self.packet["personal_matching_authorized"]=True
        with self.assertRaises(DemoRejected): self.validate()
    def test_authorization_record_verification(self):
        record,expiry=self.validate()
        release=SimpleNamespace(revoked_at=None,expires_on=expiry,authorization=record,authorization_digest=fingerprint(record))
        self.assertEqual(verify_release(release,self.row,self.draft,date.today())["decision"],"authorize_local_research_pilot")
        release.revoked_at=True
        with self.assertRaises(DemoRejected): verify_release(release,self.row,self.draft,date.today())
    def test_expired_release_blocks(self):
        record,expiry=self.validate()
        release=SimpleNamespace(revoked_at=None,expires_on=expiry,authorization=record,authorization_digest=fingerprint(record))
        with self.assertRaises(DemoRejected): verify_release(release,self.row,self.draft,expiry+timedelta(days=1))
    def test_changed_authorization_digest_blocks(self):
        record,expiry=self.validate()
        release=SimpleNamespace(revoked_at=None,expires_on=expiry,authorization=record,authorization_digest="e"*64)
        with self.assertRaises(DemoRejected): verify_release(release,self.row,self.draft,date.today())
    def test_actual_raw_scorer_flat_no_match_claim(self):
        r=score_interest(bank_fixture(),{str(n):"v2" for n in range(1,31)})
        self.assertEqual([d["raw"] for d in r["dimensions"]],[10]*6)
        self.assertTrue(r["all_interests_equal"])
        self.assertFalse(r["personal_matching_authorized"])
        self.assertNotIn("pearson_r",str(r))
    def test_missing_response_blocks(self):
        with self.assertRaises(DemoRejected): score_interest(bank_fixture(),{"1":"v0"})
    def test_invalid_option_blocks(self):
        with self.assertRaises(DemoRejected): score_interest(bank_fixture(),{str(n):"bogus" for n in range(1,31)})
    def test_completed_attempt_verification(self):
        bank=bank_fixture()
        responses={str(n):"v2" for n in range(1,31)}
        a=SimpleNamespace(invitation=SimpleNamespace(release_id="test-release"),notice_version=NOTICE_VERSION,
            bank_fingerprint=bank.fingerprint,position=30,revision=1,status="completed",responses=responses,
            result=score_interest(bank,responses),finished_at=True)
        a.input_hash=attempt_hash(a,bank)
        self.assertEqual(verify_attempt(a,bank),responses)
        a.result["dimensions"][0]["raw"]=0
        with self.assertRaises(DemoRejected): verify_attempt(a,bank)
