"""Synthetic-only attempt service, never accepts user identity or real participant data."""
from django.db import transaction
from django.utils import timezone
from ..models import (AssessmentDimension,AssessmentItem,AssessmentOption,AssessmentScoringKey,
                      AssessmentAttempt,AssessmentResponse,AssessmentResult,AssessmentDimensionScore)
from .onet_import import ImportRejected
from .riasec_import import get_version
from .riasec_definition import ORDER,DIMENSIONS,OPTIONS,SCORING,score_riasec,response_hash,demo_pairs


def checked_bank():
    v=get_version()
    dimensions=list(AssessmentDimension.objects.filter(version=v).order_by("position"))
    if [(d.code,d.name,d.position,d.item_count,d.minimum,d.maximum) for d in dimensions]!=[(d,DIMENSIONS[d],n,5,0,20) for n,d in enumerate(ORDER,1)]:
        raise ImportRejected("Mini-IP dimension definition changed.")
    items=list(AssessmentItem.objects.filter(version=v).select_related("dimension").order_by("item_number"))
    if [(r.item_number,r.dimension.code,r.dimension.version_id) for r in items]!=[(n,ORDER[(n-1)%6],v.pk) for n in range(1,31)]:
        raise ImportRejected("Mini-IP items or dimension links changed.")
    keys=dict(AssessmentScoringKey.objects.filter(item__version=v).values_list("item_id","method"))
    if keys!={r.pk:"direct" for r in items} or AssessmentScoringKey.objects.filter(item__version=v).exclude(parameters={}).exists():
        raise ImportRejected("Mini-IP key changed.")
    opt_by_id={}
    opt_by_number={}
    for item in items:opt_by_number[item.item_number]={}
    for opt in AssessmentOption.objects.filter(item__version=v).select_related("item").order_by("position"):
        opt_by_id[opt.pk]=opt;opt_by_number[opt.item.item_number][opt.option_code]=opt
    for opts in opt_by_number.values():
        if [(o.option_code,o.label,o.position,o.raw_value) for o in sorted(opts.values(),key=lambda o:o.position)]!=[(f"v{p}",label,p+1,p) for p,label in enumerate(OPTIONS)]:
            raise ImportRejected("Mini-IP option definition changed.")
    return v,{d.code:d for d in dimensions},{i.item_number:i for i in items},opt_by_number


def preview_demo(mode="complete"):
    _,_,_,options=checked_bank()
    # Synthetic IDs are resolved from the stored option bank, just as future forms must do.
    pairs=[(n, options[n][f"v{val}"].raw_value) for n,val in demo_pairs(mode)]
    return score_riasec(pairs)


def checked_attempt(attempt_id,v):
    try:a=AssessmentAttempt.objects.select_for_update().get(pk=attempt_id,version=v,mode="synthetic")
    except AssessmentAttempt.DoesNotExist as exc:raise ImportRejected("Synthetic attempt not found for this version.") from exc
    return a


@transaction.atomic
def start_synthetic_attempt():
    v,_,_,_=checked_bank()
    return AssessmentAttempt.objects.create(version=v,mode="synthetic")


@transaction.atomic
def save_synthetic_responses(attempt_id, selections):
    """selections = [(item_number, option_code or None)]. Only synthetic test usage."""
    v,_,items,options=checked_bank()
    a=checked_attempt(attempt_id,v)
    if a.status!="in_progress":raise ImportRejected("Finalized attempt is locked.")
    seen=set()
    for n,code in selections:
        if type(n) is not int or n not in items or n in seen:raise ImportRejected("Unknown or duplicate item number.")
        seen.add(n)
        if code is not None and (type(code) is not str or code not in options[n]):raise ImportRejected("Unknown option ID; do not submit a numeric score.")
        opt=None if code is None else options[n][code]
        AssessmentResponse.objects.update_or_create(attempt=a,item=items[n],defaults=dict(option=opt,state="answered" if opt is not None else "skipped"))
    return a


def stored_pairs(a,v):
    pairs=[]
    for r in AssessmentResponse.objects.filter(attempt=a).select_related("item","option"):
        if r.item.version_id!=v.pk or (r.option_id and r.option.item_id!=r.item_id) or (r.state=="answered")!=(r.option_id is not None):
            raise ImportRejected("Cross-version, cross-item or invalid stored response.")
        pairs.append((r.item.item_number,r.option.raw_value if r.option_id else None))
    return pairs


@transaction.atomic
def finalize_synthetic_attempt(attempt_id):
    v,dims,_,_=checked_bank()
    a=checked_attempt(attempt_id,v)
    pairs=stored_pairs(a,v)
    summary=score_riasec(pairs)
    digest=response_hash(pairs)
    result=AssessmentResult.objects.filter(attempt=a).first()
    if result:
        actual=dict(result.dimension_scores.values_list("dimension__code","raw_score"))
        meta=list(result.dimension_scores.values_list("dimension__version_id","answered_count"))
        if (a.status!="scored" or not summary["complete"] or result.input_hash!=digest or result.summary!=summary or result.status!=summary["status"] or result.scoring_version!=SCORING or actual!=summary["raw_scores"] or len(meta)!=6 or any(x!=(v.pk,5) for x in meta)):
            raise ImportRejected("Stored synthetic result differs; no overwrite.")
        return result,summary
    if a.status!="in_progress":raise ImportRejected("Invalid attempt state.")
    if not summary["complete"]:return None,summary
    result=AssessmentResult.objects.create(attempt=a,scoring_version=SCORING,input_hash=digest,status=summary["status"],summary=summary)
    AssessmentDimensionScore.objects.bulk_create([AssessmentDimensionScore(result=result,dimension=dims[d],answered_count=5,raw_score=summary["raw_scores"][d]) for d in ORDER])
    a.status="scored";a.scored_at=timezone.now();a.save(update_fields=["status","scored_at"])
    return result,summary
