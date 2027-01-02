from types import SimpleNamespace
from unittest import TestCase
from .assessment_demo_logic import DemoRejected,fingerprint
from .assessment_delivery_logic import (
    ITEMS,TOTAL,KEY,BANK_VERSION,SCORING_VERSION,NOTICE_VERSION,BANK_FINGERPRINT,
    checked_responses,score,input_digest,validate_attempt,parse_revision,transition,release_status,
)

class DeliveryLogicTests(TestCase):
    def setUp(self):
        self.attempt=SimpleNamespace(instrument_key=KEY,mode="rehearsal",bank_version=BANK_VERSION,
            scoring_version=SCORING_VERSION,notice_version=NOTICE_VERSION,bank_fingerprint=BANK_FINGERPRINT,
            consent_event_id=1,position=1,revision=0,status="in_progress",finished_at=None,
            result={},input_hash="")
        self.values={i:"interested" if i<=3 else "unsure" if i<=5 else "not_interested" for i in range(1,TOTAL+1)}

    def test_distinct_original_rehearsal_prompts(self):
        self.assertEqual(len(set(ITEMS)),6)
        self.assertEqual(len(BANK_FINGERPRINT),64)

    def test_normalized_response_validation(self):
        for pairs in ([(1,"unsure"),(1,"unsure")],[(0,"unsure")],[(7,"unsure")],[(1,"fake")],[(True,"unsure")]):
            with self.assertRaises(DemoRejected):
                checked_responses(pairs)

    def test_save_and_navigation(self):
        values,pos=transition({},1,"interested","next")
        self.assertEqual((values,pos),({1:"interested"},2))
        values,pos=transition(values,2,"unsure","previous")
        self.assertEqual((values,pos),({1:"interested",2:"unsure"},1))
        self.assertEqual(transition(values,1,None,"next")[0],values)

    def test_clear_and_invalid_action(self):
        self.assertEqual(transition({1:"interested"},1,"unsure","clear"),({},1))
        with self.assertRaises(DemoRejected):
            transition({},1,None,"submit")
        with self.assertRaises(DemoRejected):
            transition({},1,"invalid","next")

    def test_complete_counts_never_personal(self):
        result=score(self.values)
        self.assertEqual(result["counts"],{"interested":3,"unsure":2,"not_interested":1})
        self.assertFalse(result["career_matching_allowed"])
        self.assertFalse(result["personal_scoring"])
        self.assertTrue(result["fictional_only"])

    def test_incomplete_submission(self):
        with self.assertRaises(DemoRejected):
            score({1:"unsure"})

    def test_current_state_and_consent(self):
        self.assertEqual(validate_attempt(self.attempt,{},1),{})
        with self.assertRaises(DemoRejected):
            validate_attempt(self.attempt,{},2)

    def test_bank_or_mode_tamper(self):
        for field,value in (("bank_fingerprint","a"*64),("mode","personal"),("instrument_key","onet_mini_ip")):
            original=getattr(self.attempt,field)
            setattr(self.attempt,field,value)
            with self.assertRaises(DemoRejected):
                validate_attempt(self.attempt,{},1)
            setattr(self.attempt,field,original)

    def test_completed_result_verified(self):
        self.attempt.status="completed"
        self.attempt.finished_at="fixture"
        self.attempt.revision=7
        self.attempt.result=score(self.values)
        self.attempt.input_hash=input_digest(self.values)
        self.assertEqual(validate_attempt(self.attempt,self.values,1),self.values)
        self.values[1]="unsure"
        with self.assertRaises(DemoRejected):
            validate_attempt(self.attempt,self.values,1)

    def test_in_progress_with_result_rejected(self):
        self.attempt.result={"fake":True}
        with self.assertRaises(DemoRejected):
            validate_attempt(self.attempt,{},1)

    def test_revision_parser(self):
        self.assertEqual(parse_revision("12"),12)
        for value in ("-1"," 1","1.0","²","1"*11,None):
            with self.assertRaises(DemoRejected):
                parse_revision(value)

    def test_draft_never_grants_personal_release(self):
        row={"key":"onet_mini_ip","technical_check":"passed","bank_fingerprint":"a"*64,"blockers":[]}
        draft={"state":"draft","bank_fingerprint":"a"*64,"metadata_fingerprint":fingerprint(row)}
        decision=release_status(row,draft)
        self.assertFalse(decision["personal_enabled"])
        draft["state"]="approved"
        self.assertFalse(release_status(row,draft)["personal_enabled"])

    def test_stale_or_unprepared_draft(self):
        row={"key":"ipip_50","technical_check":"passed","bank_fingerprint":"a"*64,"blockers":[]}
        self.assertIn("No current version-specific delivery draft.",release_status(row,None)["blockers"])
        self.assertIn("Delivery draft does not match this exact bank.",release_status(row,{
            "state":"draft","bank_fingerprint":"a"*64,"metadata_fingerprint":"c"*64})["blockers"])
