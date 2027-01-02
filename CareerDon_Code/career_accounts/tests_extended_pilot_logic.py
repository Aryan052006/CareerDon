from datetime import date, timedelta
from types import SimpleNamespace
from unittest import TestCase
from .assessment_demo_logic import Question, fingerprint, DemoRejected
from .assessment_review_logic import packet_for, CHECKS
from .extended_pilot_logic import (PILOTS,scope_for,notice_version,prepare_packet,
    validate_authorization,verify_release,score_pilot,attempt_hash,verify_attempt)
from career_clarity.services import ipip_definition, cdra_definition, work_preferences_definition

DEFS={"ipip_50":ipip_definition,"careerdon_cdra":cdra_definition,"careerdon_work_preferences":work_preferences_definition}

def fixtures(key="ipip_50"):
    row=dict(key=key,technical_check="passed",blockers=[],version_id="test-version",version="fixture",
             scoring_version=DEFS[key].SCORING,bank_fingerprint="a"*64)
    draft=SimpleNamespace(instrument_key=key,pk="test-draft",state="draft",bank_version_id=row["version_id"],
             bank_version_tag=row["version"],scoring_version=row["scoring_version"],
             bank_fingerprint=row["bank_fingerprint"],metadata_fingerprint=fingerprint(row))
    from .assessment_demo_logic import COUNTS
    r=packet_for({k:row if k==key else {"key":k} for k in COUNTS})
    review=next(x["review"] for x in r["instruments"] if x["metadata"]["key"]==key)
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

def bank_fixture(key):
    definition=DEFS[key]
    if key=="ipip_50":
        options=tuple((f"v{i}",f"Fixture choice {i}",i) for i in range(1,6))
        scorer=definition.score_ipip
    elif key=="careerdon_cdra":
        options=tuple((c,f"Fixture choice {c}",None) for c in definition.CODES)
        scorer=definition.score_cdra
    else:
        options=definition.OPTIONS
        scorer=definition.score_work_preferences
    return SimpleNamespace(instrument=key,questions=tuple(Question(n,"Invented fixture wording",options)
        for n in range(1,PILOTS[key]["total"]+1)),scorer=scorer,
        dimensions=definition.DIMENSIONS,fingerprint="a"*64,scoring_version=definition.SCORING)


class ExtendedPilotLogicTests(TestCase):
    def test_each_review_and_release(self):
        for key in PILOTS:
            with self.subTest(key=key):
                row,draft,review,packet=fixtures(key)
                record,expiry=validate_authorization(packet,row,draft,review,"b"*64,"c"*64,date.today())
                release=SimpleNamespace(instrument=key,revoked_at=None,expires_on=expiry,authorization=record,authorization_digest=fingerprint(record))
                self.assertEqual(verify_release(release,row,draft,date.today())["decision"],"authorize_local_research_pilot")
                release.revoked_at=True
                with self.assertRaises(DemoRejected): verify_release(release,row,draft,date.today())
    def test_blank_or_stale_packet_blocks(self):
        for key in PILOTS:
            row,draft,review,packet=fixtures(key)
            with self.assertRaises(DemoRejected):
                validate_authorization(prepare_packet(row,draft),row,draft,review,"b"*64,"c"*64,date.today())
            packet["notice_version"]="wrong"
            with self.assertRaises(DemoRejected):
                validate_authorization(packet,row,draft,review,"b"*64,"c"*64,date.today())
    def test_cross_instrument_draft_rejected(self):
        row,draft,_,_=fixtures()
        draft.instrument_key="careerdon_cdra"
        with self.assertRaises(DemoRejected): prepare_packet(row,draft)
    def test_personality_reverse_scoring(self):
        bank=bank_fixture("ipip_50")
        result=score_pilot(bank,{str(n):"v5" for n in range(1,51)})
        self.assertEqual([d["raw"] for d in result["dimensions"]],[30,34,34,18,38])
        self.assertFalse(result["personal_matching_authorized"])
    def test_reasoning_actual_scorer(self):
        bank=bank_fixture("careerdon_cdra")
        pairs=cdra_definition.demo_pairs("all_correct")
        result=score_pilot(bank,{str(n):v for n,v in pairs})
        self.assertEqual(result["total_correct"],24)
        self.assertEqual([d["raw"] for d in result["dimensions"]],[6]*4)
    def test_work_preferences_actual_scorer(self):
        bank=bank_fixture("careerdon_work_preferences")
        result=score_pilot(bank,{str(n):"v3" for n in range(1,13)})
        self.assertTrue(result["flat"])
        self.assertEqual([d["mean"] for d in result["dimensions"]],[3]*6)
        values={str(n):"v3" for n in range(1,13)}
        values["1"]="unsure"
        with self.assertRaises(DemoRejected): score_pilot(bank,values)
    def test_all_incomplete_and_invalid_choices_block(self):
        for key in PILOTS:
            bank=bank_fixture(key)
            for values in ({},{"1":"bad-option"}):
                with self.assertRaises(DemoRejected): score_pilot(bank,values)
    def test_tampered_completed_result(self):
        bank=bank_fixture("ipip_50")
        responses={str(n):"v3" for n in range(1,51)}
        a=SimpleNamespace(invitation=SimpleNamespace(release_id="fixture",release=SimpleNamespace(instrument=bank.instrument)),
            notice_version=notice_version(bank.instrument),bank_fingerprint=bank.fingerprint,position=50,revision=1,
            status="completed",responses=responses,result=score_pilot(bank,responses),finished_at=True)
        a.input_hash=attempt_hash(a,bank)
        self.assertEqual(verify_attempt(a,bank),responses)
        a.result["dimensions"][0]["raw"]=0
        with self.assertRaises(DemoRejected): verify_attempt(a,bank)
