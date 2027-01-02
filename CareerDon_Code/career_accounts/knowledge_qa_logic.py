"""Pure local input discovery and pinned reference QA report assembly."""
from pathlib import Path
from .source_review_logic import CATALOG, CORE, SCOPE, SHA, digest

SCHEMA = "careerdon-knowledge-content-qa-v1"
ESCO_FILES = ("ISCOGroups_en.csv", "occupations_en.csv", "skills_en.csv",
              "occupationSkillRelations_en.csv", "dictionary_en.csv")
ONET_MARKERS = ("Read Me.txt", "occupation_data.csv", "content_model_reference.csv",
                "career_interest_types.csv", "essential_skills.csv")
CROSSWALK_FILE = "ONET_(Occupations)_0_updated.csv"
NCO_FILES = tuple(f"National_Classification_of_Occupations_Vol_{v}-2015.pdf"
                  for v in ("I", "II-A", "II-B"))
ESCO_ZIP = "ESCO dataset - v1.2.1 - classification - en - csv.zip"


def unique(paths, label, option):
    choices = sorted({p.resolve() for p in paths}, key=str)
    if len(choices) != 1:
        raise ValueError(f"{label}: found {len(choices)} possible sources. Specify {option} explicitly.")
    return choices[0]


def discover(root, markers, label, option):
    # The existing parsers still check every required file and actual content.
    return unique((p.parent for p in root.rglob(markers[0])
                   if p.is_file() and all((p.parent / name).is_file() for name in markers)),
                  label, option)


def resolve_inputs(root, *, onet_dir=None, esco_source=None, crosswalk_file=None,
                   nco_dir=None, nco_index):
    root = Path(root)
    if not root.is_dir():
        raise ValueError("Dataset root does not exist.")
    onet = Path(onet_dir) if onet_dir else discover(root, ONET_MARKERS, "O*NET", "--onet-dir")
    if esco_source:
        esco = Path(esco_source)
    else:
        dirs = {p.parent.resolve() for p in root.rglob(ESCO_FILES[0])
                if p.is_file() and all((p.parent / name).is_file() for name in ESCO_FILES)}
        # An extracted complete directory takes precedence over its original ZIP.
        esco = unique(dirs or (p for p in root.rglob(ESCO_ZIP) if p.is_file()),
                      "ESCO", "--esco-source")
    crosswalk = Path(crosswalk_file) if crosswalk_file else unique(
        (p for p in root.rglob(CROSSWALK_FILE) if p.is_file()), "Crosswalk", "--crosswalk-file")
    nco = Path(nco_dir) if nco_dir else discover(root, NCO_FILES, "NCO", "--nco-dir")
    index = Path(nco_index)
    for label, path, valid in (
        ("O*NET", onet, onet.is_dir()), ("ESCO", esco, esco.is_dir() or esco.is_file()),
        ("Crosswalk", crosswalk, crosswalk.is_file()), ("NCO", nco, nco.is_dir()),
        ("NCO index", index, index.is_file())):
        if not valid:
            raise ValueError(f"{label}: required input not found: {path}")
    return dict(onet_dir=onet, esco_source=esco, crosswalk_file=crosswalk,
                nco_dir=nco, nco_index=index)


def source_pins(rows, *, core_only=False):
    keys = CORE if core_only else CATALOG
    pins = {}
    for key, (_, _, role, count) in keys.items():
        row = rows.get(key)
        if not row or row.get("blockers") or row.get("manifest_files") != count:
            raise ValueError(f"{key}: source registry metadata missing or blocked.")
        if not row.get("release_id"):
            raise ValueError(f"{key}: release ID missing.")
        for field in ("manifest_sha256", "registry_sha256"):
            if not SHA.fullmatch(str(row.get(field, ""))):
                raise ValueError(f"{key}: malformed {field}.")
        pins[role] = {f: row[f] for f in ("release_id", "manifest_sha256", "registry_sha256")}
    return pins


def match_draft(rows, snapshot):
    """Compare concrete membership, exact current source pins and draft status."""
    if (snapshot.get("qa_status") != "draft" or snapshot.get("activated")
            or snapshot.get("superseded")):
        raise ValueError("Only an inactive, unsuperseded QA draft can be audited as a draft.")
    expected = source_pins(rows, core_only=True)
    qa = snapshot.get("qa_report")
    if not isinstance(qa, dict) or qa.get("stage") != "20A" or qa.get("scope") != SCOPE:
        raise ValueError("Not a Stage 20A reference draft.")
    if qa.get("source_pins") != expected:
        raise ValueError("Snapshot source pins differ from current registry; separate lifecycle review required.")
    memberships = snapshot.get("memberships")
    if memberships != {role: pin["release_id"] for role, pin in expected.items()}:
        raise ValueError("Snapshot role membership differs from exact core releases.")
    versions = {CORE[key][2]: sorted({f["parser_version"] for f in rows[key]["files"]})
                for key in CORE}
    if snapshot.get("parser_versions") != versions:
        raise ValueError("Draft parser versions differ from pinned source manifests.")
    for key in CORE:
        if rows[key]["approval"] != "permitted_for_product" or not rows[key]["review_pin_valid"]:
            raise ValueError(f"{key}: manifest-specific reference approval absent.")


def assemble_report(rows, audits, *, recorded_at, snapshot_id=None):
    pins = source_pins(rows)
    if set(audits) != set(CATALOG):
        raise ValueError("All four technical audits must complete.")
    for key, (_, _, role, _) in CATALOG.items():
        result = audits[key]
        if result.get("technical") != "PASS" or result.get("release_id") != pins[role]["release_id"]:
            raise ValueError(f"{key}: failed technical audit or wrong release.")
    core_approved = all(rows[k].get("approval") == "permitted_for_product"
                        and rows[k].get("review_pin_valid") for k in CORE)
    attribution = {}
    for key, row in rows.items():
        attribution[key] = {
            "publisher": row["publisher"], "source": key, "version": row["version"],
            "geographic_context": row["region"], "source_url": row["source_url"],
            "registered_terms_url": row["license_url"],
            "approval": row["approval"], "manifest_specific_review": row["review_pin_valid"],
            "display_state": "internal_reference_only",
            "requires_final_attribution_review": True,
        }
    body = {
        "schema": SCHEMA, "recorded_at": recorded_at, "snapshot_id": snapshot_id,
        "audit_mode": "inactive_draft" if snapshot_id else "preapproval_reference",
        "content_technical_qa": "PASS",
        "source_pins": pins, "audits": audits, "attribution_checklist": attribution,
        "core_reference_approvals_present": core_approved,
        "snapshot_database_status_changed": False,
        "personal_serving_authorized": False,
        "activation_authorized": False,
        "limitations": [
            "Content was compared against original source inputs and database rows at audit time only.",
            "A digest is an integrity checksum, not a signature or proof of authority.",
            "Crosswalk identifier compatibility does not establish semantic/qualification equivalence.",
            "NCO is a research-only code/page evidence index, not an Indian job-market or equivalence dataset.",
            "No assessment authorization, psychometric validation, privacy/security review or deployment sign-off is implied.",
            "Final credits, scope and lifecycle/activation require independent review; repeat content QA before any later lifecycle change.",
        ],
    }
    return {**body, "report_sha256": digest(body)}
