from types import SimpleNamespace
from datetime import datetime, timezone
from unittest import TestCase
from .tests_interest_pilot_logic import bank_fixture as interest_fixture
from .tests_extended_pilot_logic import bank_fixture as extended_fixture
from .assessment_demo_logic import COUNTS, DemoRejected
from . import self_service_logic as logic

def bank_for(key):
    bank=interest_fixture() if key=="onet_mini_ip" else extended_fixture(key)
    bank.instrument=key; bank.version_id="version-1"
    if key=="onet_mini_ip": bank.scoring_version="fixture-interest-scoring"
    return bank

def choices(bank):
    return {str(q.number):next(o[0] for o in q.options if o[0]!="unsure") for q in bank.questions}

def record(bank):
    return SimpleNamespace(pk="test-attempt",user_id="test-owner",instrument=bank.instrument,bank_version_id=bank.version_id,
       scoring_version=bank.scoring_version,bank_fingerprint=bank.fingerprint,notice_version=logic.NOTICE_VERSION,
       consented_at=datetime.now(timezone.utc),position=1,revision=0,responses={},result={},input_hash="",status="in_progress",finished_at=None)

class SelfServiceLogicTests(TestCase):
    def test_current_exact_bank_and_options(self):
        for key in COUNTS:
            bank=bank_for(key)
            meta=dict(key=key,technical_check="passed",blockers=[],item_count=COUNTS[key],version_id=bank.version_id,
                      bank_fingerprint=bank.fingerprint,scoring_version=bank.scoring_version)
            items=[dict(number=q.number,prompt="Exact test prompt",options=[o[1] for o in q.options]) for q in bank.questions]
            self.assertEqual(len(logic.validate_bank(key,bank,meta,items)),COUNTS[key])
            items[0]["options"].reverse()
            with self.assertRaises(DemoRejected): logic.validate_bank(key,bank,meta,items)
    def test_real_scorers_and_saved_result_integrity(self):
        for key in COUNTS:
            bank=bank_for(key); a=record(bank)
            self.assertEqual(logic.verify(a,bank),{})
            a.responses=choices(bank)
            a.result=logic.score(bank,a.responses)
            self.assertEqual(a.result["answered_count"],COUNTS[key])
            a.input_hash=logic.digest(a,bank); a.status="completed"; a.revision=1; a.finished_at=datetime.now(timezone.utc)
            self.assertEqual(logic.verify(a,bank),a.responses)
            a.result["dimensions"][0]["raw"]+=1
            with self.assertRaises(DemoRejected):logic.verify(a,bank)
    def test_incomplete_all_banks(self):
        for key in COUNTS:
            with self.assertRaises(DemoRejected):logic.score(bank_for(key),{})
    def test_stale_version_or_consent_or_in_progress_result(self):
        for attr,value in [("bank_version_id","wrong"),("bank_fingerprint","wrong"),("scoring_version","wrong"),("notice_version","wrong"),("result",{"spoof":True})]:
            bank=bank_for("onet_mini_ip");a=record(bank);setattr(a,attr,value)
            with self.assertRaises(DemoRejected):logic.verify(a,bank)
    def test_digest_owner_bound(self):
        bank=bank_for("onet_mini_ip");a=record(bank);old=logic.digest(a,bank)
        a.user_id="different-owner"
        self.assertNotEqual(old,logic.digest(a,bank))
