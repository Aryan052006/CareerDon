from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from .knowledge_qa_logic import (
    CATALOG, CORE, SCOPE, ONET_MARKERS, ESCO_FILES, ESCO_ZIP, CROSSWALK_FILE, NCO_FILES,
    resolve_inputs, source_pins, match_draft, assemble_report, digest,
)

class KnowledgeQALogicTests(TestCase):
    def setUp(self):
        self.rows = {}
        self.audits = {}
        for key, (version, region, role, count) in CATALOG.items():
            self.rows[key] = dict(release_id="test-" + key, version=version, region=region,
                manifest_files=count, manifest_sha256="a"*64, registry_sha256="b"*64,
                blockers=[], approval="research_only" if key=="nco" else "pending",
                review_pin_valid=False, publisher="Fictional test publisher",
                source_url="https://example.invalid/source", license_url="",
                files=[{"parser_version":"test-v1"}])
            self.audits[key] = dict(technical="PASS", release_id="test-" + key)

    def report(self):
        return assemble_report(self.rows, self.audits, recorded_at="test-time")

    def draft(self):
        for key in CORE:
            self.rows[key].update(approval="permitted_for_product", review_pin_valid=True)
        pins = source_pins(self.rows, core_only=True)
        return dict(qa_status="draft", activated=False, superseded=False,
                    qa_report={"stage":"20A","scope":SCOPE,"source_pins":pins},
                    memberships={role: pin["release_id"] for role,pin in pins.items()},
                    parser_versions={role:["test-v1"] for role in pins})

    def test_four_exact_pins(self):
        self.assertEqual(set(source_pins(self.rows)), {"onet","esco","crosswalk","nco_reference"})

    def test_technical_pass_never_authorizes_serving(self):
        report = self.report()
        self.assertEqual(report["content_technical_qa"],"PASS")
        self.assertFalse(report["core_reference_approvals_present"])
        self.assertFalse(report["activation_authorized"])
        self.assertFalse(report["personal_serving_authorized"])
        self.assertFalse(report["snapshot_database_status_changed"])
        self.assertEqual(report["audit_mode"], "preapproval_reference")

    def test_checksum(self):
        report = self.report()
        check = report.pop("report_sha256")
        self.assertEqual(check,digest(report))
        report["personal_serving_authorized"]=True
        self.assertNotEqual(check,digest(report))

    def test_all_audits_required(self):
        del self.audits["nco"]
        with self.assertRaises(ValueError):
            self.report()

    def test_failed_audit_rejected(self):
        self.audits["esco"]["technical"]="FAIL"
        with self.assertRaises(ValueError):
            self.report()

    def test_wrong_release_rejected(self):
        self.audits["onet_database"]["release_id"]="wrong"
        with self.assertRaises(ValueError):
            self.report()

    def test_bad_manifest_count_or_pin(self):
        self.rows["esco"]["manifest_files"]=0
        with self.assertRaises(ValueError):
            source_pins(self.rows)
        self.rows["esco"]["manifest_files"]=5
        self.rows["esco"]["registry_sha256"]="invalid"
        with self.assertRaises(ValueError):
            source_pins(self.rows)

    def test_metadata_blocker_rejected(self):
        self.rows["nco"]["blockers"]=["Open issue"]
        with self.assertRaises(ValueError):
            self.report()

    def test_valid_draft(self):
        match_draft(self.rows,self.draft())
        report=assemble_report(self.rows,self.audits,recorded_at="test-time",snapshot_id="test-draft")
        self.assertTrue(report["core_reference_approvals_present"])
        self.assertEqual(report["audit_mode"],"inactive_draft")
        self.assertFalse(report["activation_authorized"])
        self.assertFalse(report["personal_serving_authorized"])

    def test_stale_draft_pins(self):
        draft=self.draft()
        self.rows["esco"]["registry_sha256"]="c"*64
        with self.assertRaises(ValueError):
            match_draft(self.rows,draft)

    def test_bad_membership_or_parser_version(self):
        draft=self.draft()
        changed=deepcopy(draft)
        changed["memberships"]["nco_reference"]="test-nco"
        with self.assertRaises(ValueError):
            match_draft(self.rows,changed)
        draft["parser_versions"]["esco"]=["changed"]
        with self.assertRaises(ValueError):
            match_draft(self.rows,draft)

    def test_active_draft_rejected(self):
        draft=self.draft()
        draft["activated"]=True
        with self.assertRaises(ValueError):
            match_draft(self.rows,draft)

    def test_missing_approval_prevents_draft(self):
        draft=self.draft()
        self.rows["esco"]["review_pin_valid"]=False
        with self.assertRaises(ValueError):
            match_draft(self.rows,draft)

    def test_attribution_not_public(self):
        report=self.report()
        self.assertEqual(report["attribution_checklist"]["nco"]["approval"],"research_only")
        self.assertTrue(all(x["requires_final_attribution_review"] and
                            x["display_state"]=="internal_reference_only"
                            for x in report["attribution_checklist"].values()))

class DiscoveryTests(TestCase):
    def files(self, folder, names):
        folder.mkdir(parents=True,exist_ok=True)
        for name in names:
            (folder/name).write_bytes(b"fixture")
        return folder

    def fixture(self, root):
        self.files(root/"O_NET",ONET_MARKERS)
        self.files(root/"ESCO",ESCO_FILES)
        self.files(root/"nested"/"bridge",[CROSSWALK_FILE])
        self.files(root/"NCO_India",NCO_FILES)
        self.files(root/"index",["index.csv"])
        return root/"index"/"index.csv"

    def test_locates_nested_dataset_files(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            index=self.fixture(root)
            result=resolve_inputs(root,nco_index=index)
            self.assertEqual(result["onet_dir"],root/"O_NET")
            self.assertEqual(result["nco_dir"],root/"NCO_India")
            self.assertEqual(result["crosswalk_file"].name,CROSSWALK_FILE)

    def test_duplicate_candidates_require_selection(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            index=self.fixture(root)
            second=self.files(root/"duplicate",[CROSSWALK_FILE])
            with self.assertRaisesRegex(ValueError,"--crosswalk-file"):
                resolve_inputs(root,nco_index=index)
            result=resolve_inputs(root,nco_index=index,crosswalk_file=second/CROSSWALK_FILE)
            self.assertEqual(result["crosswalk_file"],second/CROSSWALK_FILE)

    def test_zip_fallback(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            index=self.fixture(root)
            for f in ESCO_FILES:
                (root/"ESCO"/f).unlink()
            self.files(root/"zip",[ESCO_ZIP])
            result=resolve_inputs(root,nco_index=index)
            self.assertEqual(result["esco_source"].name,ESCO_ZIP)

    def test_missing_input_fails(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            index=self.fixture(root)
            (root/"NCO_India"/NCO_FILES[1]).unlink()
            with self.assertRaisesRegex(ValueError,"--nco-dir"):
                resolve_inputs(root,nco_index=index)
