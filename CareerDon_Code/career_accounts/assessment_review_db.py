"""Inspect locally registered instrument data only; no participant data or writes."""
from career_clarity.models import AssessmentVersion, AssessmentItem
from .assessment_demo_bank import load_bank
from .assessment_demo_logic import COUNTS, DemoRejected, fingerprint
from .assessment_review_logic import TITLES, public_items, SHA
from .readiness_db import bank_check


def inspect(key, *, include_items=False):
    if key not in COUNTS:
        raise DemoRejected("Unknown instrument.")
    try:
        bank=load_bank(key)
        bank_check(key)
        v=AssessmentVersion.objects.select_related("source_release","source_pdf","source_bank").get(pk=bank.version_id)
        source=v.source_release
        if (v.review_state!="internal" or source.approval_state!="research_only" or
            v.source_bank.release_id!=source.pk or v.source_pdf.release_id!=source.pk):
            raise DemoRejected("Instrument review state or provenance changed.")
        if not all(SHA.fullmatch(h) for h in (v.source_bank.sha256,v.source_pdf.sha256,bank.fingerprint)):
            raise DemoRejected("Invalid manifest hash.")
        items=list(AssessmentItem.objects.filter(version=v).order_by("item_number").prefetch_related("options"))
        rows=[(i.item_number,i.prompt,tuple((o.option_code,o.label,o.raw_value)
                   for o in sorted(i.options.all(),key=lambda o:o.position))) for i in items]
        # Detect changed prompt/options between bank verification and review projection.
        current=fingerprint({"key":key,"version":str(v.pk),"scoring":v.scoring_version,
            "source_bank":v.source_bank.sha256,"source_original":v.source_pdf.sha256,"items":rows})
        if current!=bank.fingerprint:
            raise DemoRejected("Instrument changed during inspection.")
        display=public_items(rows,COUNTS[key])
        dims=list(v.dimensions.order_by("position").values("code","name","item_count","minimum","maximum"))
        files=[{"id":str(f.pk),"name":f.file_name,"sha256":f.sha256}
               for f in source.files.order_by("file_id")]
        if any(not SHA.fullmatch(f["sha256"]) for f in files):
            raise DemoRejected("Invalid source file hash.")
        metadata={"key":key,"title":TITLES[key],"version_id":str(v.pk),"version":v.version_tag,
            "language":v.language,"scoring_version":v.scoring_version,"item_count":len(display),
            "dimension_count":len(dims),"dimensions":dims,"bank_fingerprint":current,
            "release_id":str(source.pk),"source_key":source.source_key,"source_version":source.claimed_version,
            "publisher":source.publisher,"source_url":source.source_url,"license_url":source.license_url,
            "terms_reference":source.terms_reference,
            "source_bank_sha256":v.source_bank.sha256,"source_original_sha256":v.source_pdf.sha256,
            "manifest_files":files,"review_state":v.review_state,"source_approval":source.approval_state,
            "technical_check":"passed","blockers":[]}
        return metadata,display if include_items else []
    except (AssessmentVersion.DoesNotExist, DemoRejected, ValueError, OSError, KeyError, TypeError):
        # Do not report raw prompts, private scoring keys, filesystem paths or exceptions.
        return {"key":key,"title":TITLES[key],"item_count":COUNTS[key],"technical_check":"blocked",
                "blockers":["Bank is missing or failed the registered version, source or scoring integrity check."]},[]


def catalog():
    return {key:inspect(key)[0] for key in COUNTS}
