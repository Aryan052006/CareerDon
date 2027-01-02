"""Pure tests with invented reference rows and the existing actual scorers."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from .assessment_demo_logic import COUNTS, Question, public_summary, resolve_pairs, EXTERNAL, DemoRejected
from .assessment_journey_logic import make_entry
from .assessment_journey_fixtures import fixture_pairs
from .integrated_counselling_logic import DEFS, CREDIT_NAMES, assemble, projection
from .tests_real_counselling_logic import report_fixture
from .reference_lifecycle_logic import audit_pin
from .source_review_logic import digest


def seal(d):
    d["report_sha256"]=digest({k:v for k,v in d.items() if k!="report_sha256"})
    return d


def fixture():
    bundles={case:{} for case in ("baseline","flat_interest")}
    metadata={}
    for key,d in DEFS.items():
        if key in EXTERNAL:
            vals=range(0,5) if key=="onet_mini_ip" else range(1,6)
            options=tuple((f"v{i}",f"Fixture {i}",i) for i in vals)
        elif key=="careerdon_cdra":
            options=tuple((c,f"Fixture {c}",None) for c in d.CODES)
        else:
            options=d.OPTIONS
        scorer={"onet_mini_ip":"score_riasec","ipip_50":"score_ipip","careerdon_cdra":"score_cdra",
                "careerdon_work_preferences":"score_work_preferences"}[key]
        questions=tuple(Question(n,"Invented fixture",options) for n in range(1,COUNTS[key]+1))
        bank=SimpleNamespace(instrument=key,questions=questions,version_id=key+"-fixture",version_tag=d.VERSION,
                             fingerprint="d"*64,scoring_version=d.SCORING)
        bank.score=lambda responses,d=d,scorer=scorer,key=key,questions=questions:public_summary(
            getattr(d,scorer)(resolve_pairs(responses,questions,numeric=key in EXTERNAL)),d.DIMENSIONS)
        for case in bundles:
            bundles[case][key]=make_entry(bank,fixture_pairs(case)[key])
        metadata[key]=dict(key=key,technical_check="passed",blockers=[],review_state="internal",source_approval="research_only",
                           item_count=COUNTS[key],version_id=bank.version_id,version=d.VERSION,bank_fingerprint=bank.fingerprint,
                           scoring_version=d.SCORING,release_id=key+"-release",source_bank_sha256=getattr(d,"BANK_HASH","d"*64),source_original_sha256=getattr(d,"PDF_HASH","e"*64),publisher="Fixture publisher",source_version="Fixture",source_url="",license_url="")
    ref=report_fixture()
    pins={"fixture":{"release_id":"fixture"}}
    checklist={key:dict(publisher="Fixture publisher",version="Fixture version",source_url="",
                        registered_terms_url="") for key in CREDIT_NAMES}
    audit=seal(dict(schema="fixture-audit",recorded_at="2026-12-28T12:00:00+00:00",source_pins=pins,
                    audits={"onet_database":{"release_id":"fixture"}},attribution_checklist=checklist,
                    core_reference_approvals_present=False,content_technical_qa="PASS",personal_serving_authorized=False))
    ref["audit_content_sha256"]=audit_pin(audit)
    ri=DEFS["onet_mini_ip"]
    m=metadata["onet_mini_ip"]
    ref["source"].update(audit_source_pins=pins,below_threshold=714,assessment_source=dict(
        instrument_key="onet_mini_ip",instrument_version_id=m["version_id"],instrument_release_id=m["release_id"],
        version_tag=m["version"],scoring_version=m["scoring_version"],bank_sha256=ri.BANK_HASH,
        source_pdf_sha256=ri.PDF_HASH,input_hash=ri.response_hash(ri.demo_pairs()),response_mode="fixed_synthetic_demo",
        attempt_id=None,result_id=None))
    seal(ref)
    return assemble(bundles["baseline"],bundles["flat_interest"],metadata,ref,audit,{})


class IntegratedCounsellingLogicTests(TestCase):
    def setUp(self):
        self.report=fixture()
    def test_full_scoring_and_roles(self):
        data=projection(self.report)
        self.assertEqual(data["total_items"],116)
        self.assertEqual([r["rank"] for r in data["roles"]],[1,2,3])
        self.assertEqual(data["sections"][2]["correct"],18)
        self.assertEqual([r["raw"] for r in data["sections"][0]["dimensions"]],[8,18,10,6,7,16])
    def test_projection_excludes_diagnostics_and_keys(self):
        data=projection(self.report)
        visible=str({k:v for k,v in data.items() if k!="credits"})
        for value in ("display_r","pearson_r","onet_code","bank_fingerprint","source_version","fixture_input_sha256","logical_row"):
            self.assertNotIn(value,visible)
        self.assertEqual(len(data["credits"]),8)
    def test_tampered_outer_hash_rejected(self):
        self.report["reference"]["roles"][0]["match"]["title"]="Tampered"
        with self.assertRaises(DemoRejected): projection(self.report)
    def test_tampered_score_even_if_rehashed_rejected(self):
        self.report["baseline_bundle"]["onet_mini_ip"]["result"]["summary"]["dimensions"][0]["raw"]=9
        seal(self.report)
        with self.assertRaises(DemoRejected): projection(self.report)
    def test_wrong_interest_rank_link_rejected(self):
        self.report["reference"]["source"]["interest_vector"]=[10]*6
        seal(self.report["reference"]);seal(self.report)
        with self.assertRaises(DemoRejected): projection(self.report)
    def test_reference_pin_change_rejected(self):
        self.report["reference"]["audit_content_sha256"]="f"*64
        seal(self.report["reference"]);seal(self.report)
        with self.assertRaises(DemoRejected): projection(self.report)
    def test_unknown_not_learning_deficit(self):
        native=self.report["reference"]["roles"][0]["native_focus"]
        native["learning_actions"].append(deepcopy(native["clarification_actions"][0]))
        seal(self.report["reference"]);seal(self.report)
        with self.assertRaises(DemoRejected): projection(self.report)
    def test_personal_flag_rejected(self):
        self.report["actual_participant"]=True
        seal(self.report)
        with self.assertRaises(DemoRejected): projection(self.report)
    def test_edge_case_no_ranking(self):
        self.report["edge_cases"]["ranked_results"]=1
        seal(self.report)
        with self.assertRaises(DemoRejected): projection(self.report)

    def test_matching_must_use_fixed_bank_not_participant(self):
        self.report["reference"]["source"]["assessment_source"]["attempt_id"]="participant"
        seal(self.report["reference"]);seal(self.report)
        with self.assertRaises(DemoRejected): projection(self.report)
