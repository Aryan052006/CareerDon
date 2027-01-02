from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from .assessment_demo_logic import COUNTS, DemoRejected, Question
from .assessment_journey_logic import (
    NOTICE, ORDER, make_entry, response_codes, bundle_pins, validate_state, advance, verify_finalize,
)


class JourneyLogicTests(TestCase):
    def setUp(self):
        self.bundle = {}
        for key,total in COUNTS.items():
            bank = SimpleNamespace(instrument=key, version_id="synthetic",version_tag="test",
                scoring_version="test-scoring",fingerprint="a"*64,
                questions=tuple(Question(i,"Fictional",(("v1","One",1),("v2","Two",2)))
                                for i in range(1,total+1)),
                score=lambda r: {"complete":True,"scoring_version":"test-scoring",
                    "scoring_status":"test","answered_count":len(r),"dimensions":[],
                    "fictional_qa_only":True,"eligible_for_personal_matching":False})
            pairs=[(i,1 if key in ("onet_mini_ip","ipip_50") else "v1") for i in range(1,total+1)]
            self.bundle[key]=make_entry(bank,pairs)
        self.state=dict(case_key="baseline",notice_version=NOTICE,consent_event_id=1,
            pins=bundle_pins(self.bundle),results={},status="in_progress",revision=0)

    def step(self, key=None, revision=None):
        count=len(self.state["results"])
        self.state["results"]=advance(self.state,self.bundle,consent_event_id=1,
            revision=self.state["revision"] if revision is None else revision,
            step=ORDER[count] if key is None else key)
        self.state["revision"] += 1

    def complete(self):
        for _ in ORDER:
            self.step()

    def test_four_ordered_steps_and_finalization(self):
        self.complete()
        self.assertTrue(verify_finalize(self.state,self.bundle,consent_event_id=1,revision=4))
        self.state.update(status="completed",revision=5)
        self.assertEqual(validate_state(self.state,self.bundle,consent_event_id=1),4)

    def test_stale_revision(self):
        self.step()
        with self.assertRaises(DemoRejected):
            self.step(revision=0)

    def test_cannot_skip_step(self):
        with self.assertRaises(DemoRejected):
            self.step(key=ORDER[2])

    def test_cannot_finalize_early(self):
        with self.assertRaises(DemoRejected):
            verify_finalize(self.state,self.bundle,consent_event_id=1,revision=0)

    def test_cannot_modify_finalized_journey(self):
        self.complete()
        self.state.update(status="completed",revision=5)
        with self.assertRaises(DemoRejected):
            advance(self.state,self.bundle,consent_event_id=1,revision=5,step=ORDER[0])

    def test_changed_consent_pin(self):
        with self.assertRaises(DemoRejected):
            validate_state(self.state,self.bundle,consent_event_id=2)

    def test_changed_bank_pin(self):
        updated=deepcopy(self.bundle)
        updated[ORDER[0]]["pin"]["bank_fingerprint"]="b"*64
        with self.assertRaises(DemoRejected):
            validate_state(self.state,updated,consent_event_id=1)

    def test_corrupt_summary_rejected(self):
        self.step()
        # Copy rather than mutate the fixture itself.
        self.state["results"]=deepcopy(self.state["results"])
        self.state["results"][ORDER[0]]["summary"]["eligible_for_personal_matching"]=True
        with self.assertRaises(DemoRejected):
            validate_state(self.state,self.bundle,consent_event_id=1)

    def test_malformed_lifecycle(self):
        self.state["revision"]=4
        with self.assertRaises(DemoRejected):
            validate_state(self.state,self.bundle,consent_event_id=1)

    def test_pin_requires_four_banks(self):
        del self.bundle[ORDER[1]]
        with self.assertRaises(DemoRejected):
            bundle_pins(self.bundle)

    def test_response_options_and_missing(self):
        bank=SimpleNamespace(instrument="onet_mini_ip",
            questions=tuple(Question(n,"Test",(("v0","Zero",0),("v1","One",1)))
                            for n in range(1,31)))
        pairs=[(n,0) for n in range(1,31)]
        self.assertEqual(response_codes(bank,pairs)["1"],"v0")
        with self.assertRaises(DemoRejected):
            response_codes(bank,pairs[:-1])
        pairs[-1]=(30,9)
        with self.assertRaises(DemoRejected):
            response_codes(bank,pairs)

    def test_no_personal_result_flag(self):
        for entry in self.bundle.values():
            self.assertFalse(entry["result"]["summary"]["eligible_for_personal_matching"])
            self.assertTrue(entry["result"]["summary"]["fictional_qa_only"])
            self.assertNotIn("responses",entry)


class ActualDefinitionTests(TestCase):
    """Test both fixed cases with the actual earlier pure scoring definitions."""
    def check_case(self, case):
        from career_clarity.services import (
            riasec_definition as ri, ipip_definition as ip, cdra_definition as cd,
            work_preferences_definition as wp,
        )
        from .assessment_journey_fixtures import fixture_pairs
        from .assessment_demo_logic import resolve_pairs, public_summary
        fixtures=fixture_pairs(case)
        definitions=[(ri,ri.score_riasec,tuple((f"v{i}",str(i),i) for i in range(5))),
                    (ip,ip.score_ipip,tuple((f"v{i}",str(i),i) for i in range(1,6))),
                    (cd,cd.score_cdra,tuple((c,c,None) for c in cd.CODES)),
                    (wp,wp.score_work_preferences,wp.OPTIONS)]
        results={}
        for key,(definition,scorer,options) in zip(ORDER,definitions):
            questions=tuple(Question(i,"Fictional test",options) for i in range(1,COUNTS[key]+1))
            def score(responses):
                pairs=resolve_pairs(responses,questions,numeric=key in ORDER[:2])
                return public_summary(scorer(pairs),definition.DIMENSIONS)
            bank=SimpleNamespace(instrument=key,version_id="test",version_tag=definition.VERSION,
                scoring_version=definition.SCORING,fingerprint="a"*64,questions=questions,score=score)
            results[key]=make_entry(bank,fixtures[key])["result"]["summary"]
        return results

    def test_baseline_real_scoring_definitions(self):
        data=self.check_case("baseline")
        observed=[[d["raw"] for d in data[key]["dimensions"]] for key in ORDER]
        self.assertEqual(observed,[[8,18,10,6,7,16],[34,40,42,30,38],[5,6,4,3],[9,8,7,10,8,9]])

    def test_flat_real_scoring_definitions(self):
        data=self.check_case("flat_interest")
        self.assertEqual([d["raw"] for d in data[ORDER[0]]["dimensions"]],[10]*6)
        self.assertEqual(data[ORDER[0]]["scoring_status"],"needs_interest_review")
        self.assertFalse(data[ORDER[0]]["eligible_for_personal_matching"])
