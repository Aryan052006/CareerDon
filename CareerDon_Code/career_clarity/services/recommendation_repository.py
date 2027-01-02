"""Read-only, local-development adapter for the exact previously audited archive.

Never connect this adapter to HTTP or real users. No product snapshot activation.
"""
import hashlib
import json
from pathlib import Path
from ..models import (
    SourceFile, Occupation, OccupationInterestRating, OccupationJobZone,
    AssessmentAttempt, AssessmentResult,
)
from .onet_candidates import development_release, list_candidate_profiles
from .onet_import import ImportRejected
from .interest_matcher import candidate_fingerprint, recommend_from_pairs, browse_profiles
from .riasec_attempts import checked_bank, stored_pairs
from .riasec_definition import (
    BANK_NAME, BANK_HASH, PDF_HASH, INSTRUMENT, VERSION, SCORING,
    demo_pairs, score_riasec, response_hash,
)

# Hashes/counts/sizes measured directly from the supplied O*NET 31.1 archive.
REFERENCE_FILES = {
    "occupation_data.csv": ("a09eae1d6609686e44e05b7290993a1c8b523d8ca224bc0eedc194c855c3ee02",1016,268030),
    "career_interest_types.csv": ("19f452d51b81a4d59389b500f85baf252563858f596124fe446dd436a9f41206",8307,1136078),
    "job_zones.csv": ("093f01891ac2e602a8cc6c859ecb619b5bc00eb50cd3f3c1134c05b704481944",923,59908),
}
REFERENCE_FINGERPRINT = "ee81a8d4b02b98b4d89285fc459865eb20401b68ca5f78c1a0870010a98e1fe1"
REFERENCE_PROFILE_COUNT = 1016


def checked_reference():
    release = development_release()
    sources = {}
    for f in SourceFile.objects.filter(release=release,file_name__in=REFERENCE_FILES):
        if f.file_name in sources:
            raise ImportRejected("Ambiguous O*NET reference file manifest.")
        if (f.sha256,f.observed_row_count,f.file_size_bytes) != REFERENCE_FILES[f.file_name]:
            raise ImportRejected(f"Changed reference manifest: {f.file_name}. Run Stage 2G audit.")
        sources[f.file_name] = f
    if set(sources) != set(REFERENCE_FILES):
        raise ImportRejected("Missing O*NET reference manifest. Complete Stage 2 first.")
    q = Occupation.objects.filter(onet_release=release)
    if q.exclude(source_file_id=sources["occupation_data.csv"].pk).exists():
        raise ImportRejected("Occupation master provenance mismatch.")
    if OccupationInterestRating.objects.filter(occupation__onet_release=release).exclude(
            source_file_id=sources["career_interest_types.csv"].pk).exists():
        raise ImportRejected("OI rating provenance mismatch.")
    if OccupationJobZone.objects.filter(occupation__onet_release=release).exclude(
            source_file_id=sources["job_zones.csv"].pk).exists():
        raise ImportRejected("Job Zone provenance mismatch.")
    profiles = list_candidate_profiles(release)
    digest = candidate_fingerprint(profiles)
    if len(profiles) != REFERENCE_PROFILE_COUNT or digest != REFERENCE_FINGERPRINT:
        raise ImportRejected("O*NET reference profile content differs from the audited archive. Run Stage 2G audit; do not overwrite data.")
    metadata = {
        "source_key":release.source_key,"release_id":str(release.pk),
        "source_version":release.claimed_version,"geographic_context":release.geographic_context,
        "approval_state":release.approval_state,
        "knowledge_snapshot_id":None,"snapshot_state":"internal_staged_reference",
        "candidate_fingerprint":digest,
        "files":{name:{"sha256":f.sha256,"file_id":f.pk,"row_count":f.observed_row_count}
                 for name,f in sorted(sources.items())},
    }
    return profiles,metadata


def checked_mini_ip():
    v,dims,items,options = checked_bank()
    # The old Stage 6 check verifies dimensions and scoring; also validate exact bank wording.
    try:
        raw = (Path(__file__).resolve().parents[1]/"data"/BANK_NAME).read_bytes()
        if hashlib.sha256(raw).hexdigest() != BANK_HASH:
            raise ImportRejected("Bundled Mini-IP bank hash mismatch.")
        bank = json.loads(raw.decode("utf-8"))
    except (OSError,ValueError) as exc:
        if isinstance(exc,ImportRejected):
            raise
        raise ImportRejected("Cannot read pinned Mini-IP bank.") from exc
    actual = [(n,r.dimension.code,r.prompt,r.printed_page) for n,r in sorted(items.items())]
    expected = [(r["item_number"],r["dimension"],r["prompt"],r["printed_page"]) for r in bank["items"]]
    if actual != expected:
        raise ImportRejected("Stored Mini-IP prompt or source page differs from the pinned bank.")
    metadata = {
        "instrument_key":INSTRUMENT,"version_tag":VERSION,"scoring_version":SCORING,
        "instrument_version_id":str(v.pk),"instrument_release_id":str(v.source_release_id),
        "approval_state":v.source_release.approval_state,
        "bank_sha256":BANK_HASH,"source_pdf_sha256":PDF_HASH,
    }
    return v,dims,items,options,metadata


def _build(pairs, metadata, *, limit, offset):
    profiles,reference = checked_reference()
    result = recommend_from_pairs(pairs, profiles, limit=limit, offset=offset)
    result.update(assessment_source=metadata, occupation_source=reference)
    return result


def recommend_demo(mode="complete", *, limit=10, offset=0):
    if mode not in ("complete","incomplete","flat"):
        raise ValueError("Unknown synthetic demo mode.")
    _,_,_,options,metadata = checked_mini_ip()
    pairs = [(n,options[n][f"v{val}"].raw_value) for n,val in demo_pairs(mode)]
    metadata.update(attempt_id=None,result_id=None,input_hash=response_hash(pairs),
                    response_mode="fixed_synthetic_demo")
    return _build(pairs,metadata,limit=limit,offset=offset)


def recommend_from_synthetic_attempt(attempt_id, *, limit=10, offset=0):
    """Read-only bridge for Stage 6 saved synthetic attempts, not actual user IDs.

    Caller runs in a consistent read-only transaction. Recompute from stored option
    selections, verify the finalized result, and reject unfinalized complete attempts.
    """
    v,_,_,_,metadata = checked_mini_ip()
    try:
        a = AssessmentAttempt.objects.get(pk=attempt_id,version=v,mode="synthetic")
    except AssessmentAttempt.DoesNotExist as exc:
        raise ImportRejected("Synthetic Mini-IP attempt not found for this version.") from exc
    pairs = stored_pairs(a,v)
    summary = score_riasec(pairs)
    digest = response_hash(pairs)
    stored = AssessmentResult.objects.filter(attempt=a).first()
    if a.status == "scored":
        if stored is None:
            raise ImportRejected("Finalized synthetic attempt has no result.")
        actual = dict(stored.dimension_scores.values_list("dimension__code","raw_score"))
        meta = list(stored.dimension_scores.values_list("dimension__version_id","answered_count"))
        if (not summary["complete"] or stored.input_hash!=digest or stored.summary!=summary
            or stored.status!=summary["status"] or stored.scoring_version!=SCORING
            or actual!=summary["raw_scores"] or len(meta)!=6 or any(row!=(v.pk,5) for row in meta)):
            raise ImportRejected("Stored synthetic Mini-IP result differs from recomputed responses.")
    elif a.status == "in_progress":
        if stored is not None or summary["complete"]:
            raise ImportRejected("Complete synthetic attempt must be finalized and verified before ranking.")
    else:
        raise ImportRejected("Unexpected synthetic attempt state.")
    metadata.update(attempt_id=str(a.pk),result_id=str(stored.pk) if stored else None,
                    input_hash=digest,response_mode="stored_synthetic_attempt")
    return _build(pairs,metadata,limit=limit,offset=offset)


def browse_reference(query="", *, limit=10, offset=0):
    profiles,metadata = checked_reference()
    result = browse_profiles(profiles,query,limit=limit,offset=offset)
    result["occupation_source"] = metadata
    return result
