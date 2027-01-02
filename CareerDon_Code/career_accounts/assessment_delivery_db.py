"""Exact-bank delivery draft registry. No ability to grant personal release."""
from django.db import transaction
from .assessment_demo_logic import COUNTS, fingerprint, DemoRejected
from .assessment_review_db import catalog
from .assessment_delivery_logic import release_status
from .assessment_delivery_models import AssessmentDeliveryDraft


def _draft(row):
    if row.get("technical_check")!="passed" or row.get("blockers"):
        return None
    return AssessmentDeliveryDraft.objects.filter(instrument_key=row["key"],
        bank_version_id=row["version_id"],metadata_fingerprint=fingerprint(row)).first()


def report(rows):
    result=[]
    for key in COUNTS:
        row=rows[key]
        draft=_draft(row)
        info={"state":draft.state,"bank_fingerprint":draft.bank_fingerprint,
              "metadata_fingerprint":draft.metadata_fingerprint,"version":draft.bank_version_tag,
              "scoring_version":draft.scoring_version} if draft else None
        result.append({"key":key,"title":row["title"],"items":row["item_count"],
            "technical":row.get("technical_check"),"has_draft":bool(draft and draft.state=="draft" and
                draft.bank_fingerprint==row.get("bank_fingerprint") and
                draft.bank_version_tag==row.get("version") and draft.scoring_version==row.get("scoring_version")),
            **release_status(row,info)})
    return result


def prepare(create=False):
    """Call from guarded management command; all four must pass before creating drafts."""
    rows=catalog()
    if create:
        if set(rows)!=set(COUNTS) or any(r.get("blockers") or r.get("technical_check")!="passed" for r in rows.values()):
            raise DemoRejected("All registered banks must pass technical inspection before creating delivery drafts.")
        with transaction.atomic():
            for key,row in rows.items():
                draft,_=AssessmentDeliveryDraft.objects.get_or_create(
                    instrument_key=key,bank_version_id=row["version_id"],metadata_fingerprint=fingerprint(row),
                    defaults={"bank_version_tag":row["version"],"bank_fingerprint":row["bank_fingerprint"],
                              "scoring_version":row["scoring_version"],"state":"draft"})
                if (draft.state!="draft" or draft.bank_fingerprint!=row["bank_fingerprint"] or
                    draft.bank_version_tag!=row["version"] or draft.scoring_version!=row["scoring_version"]):
                    raise DemoRejected("An existing draft disagrees with its pinned bank metadata.")
    return report(rows)
