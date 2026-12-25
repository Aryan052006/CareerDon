"""Internal synthetic-only IPIP adapter on the shared Stage 6 assessment schema."""
from django.db import transaction
from django.utils import timezone
from ..models import (AssessmentDimension,AssessmentItem,AssessmentOption,AssessmentScoringKey,
                      AssessmentAttempt,AssessmentResponse,AssessmentResult,AssessmentDimensionScore)
from .onet_import import ImportRejected
from .ipip_import import get_version
from .ipip_definition import ORDER,DIMENSIONS,OPTIONS,SCORING,item_key,score_ipip,response_hash,demo_pairs
from .riasec_attempts import checked_attempt,stored_pairs


def checked_bank():
    v=get_version()
    dimensions=list(AssessmentDimension.objects.filter(version=v).order_by("position"))
    if [(d.code,d.name,d.position,d.item_count,d.minimum,d.maximum) for d in dimensions]!=[(d,DIMENSIONS[d],n,10,10,50) for n,d in enumerate(ORDER,1)]:
        raise ImportRejected("IPIP dimension definition changed.")
    items=list(AssessmentItem.objects.filter(version=v).select_related("dimension").order_by("item_number"))
    if [(r.item_number,r.dimension.code,r.dimension.version_id) for r in items]!=[(n,item_key(n)[0],v.pk) for n in range(1,51)]:
        raise ImportRejected("IPIP items or dimension links changed.")
    keys={pk:(m,p) for pk,m,p in AssessmentScoringKey.objects.filter(item__version=v).values_list("item_id","method","parameters")}
    expected={}
    for r in items:
        _,local,method=item_key(r.item_number)
        expected[r.pk]=(method,{"local_item_id":local,**({"reverse_constant":6} if method=="reverse" else {})})
    if keys!=expected:raise ImportRejected("IPIP scoring key changed.")
    opt_by_number={i.item_number:{} for i in items}
    for opt in AssessmentOption.objects.filter(item__version=v).select_related("item").order_by("position"):
        opt_by_number[opt.item.item_number][opt.option_code]=opt
    for opts in opt_by_number.values():
        if [(o.option_code,o.label,o.position,o.raw_value) for o in sorted(opts.values(),key=lambda o:o.position)]!=[(f"v{p}",label,p,p) for p,label in enumerate(OPTIONS,1)]:
            raise ImportRejected("IPIP option definition changed.")
    return v,{d.code:d for d in dimensions},{i.item_number:i for i in items},opt_by_number


def preview_demo(mode="complete"):
    _,_,_,options=checked_bank()
    return score_ipip([(n,options[n][f"v{val}"].raw_value) for n,val in demo_pairs(mode)])


@transaction.atomic
def start_synthetic_ipip_attempt():
    v,_,_,_=checked_bank()
    return AssessmentAttempt.objects.create(version=v,mode="synthetic")


@transaction.atomic
def save_synthetic_ipip_responses(attempt_id,selections):
    v,_,items,options=checked_bank();a=checked_attempt(attempt_id,v)
    if a.status!="in_progress":raise ImportRejected("Finalized attempt is locked.")
    seen=set()
    for n,code in selections:
        if type(n) is not int or n not in items or n in seen:raise ImportRejected("Unknown or duplicate item number.")
        seen.add(n)
        if code is not None and (type(code) is not str or code not in options[n]):raise ImportRejected("Unknown IPIP option ID; do not submit numeric scores.")
        opt=None if code is None else options[n][code]
        AssessmentResponse.objects.update_or_create(attempt=a,item=items[n],defaults=dict(option=opt,state="answered" if opt is not None else "skipped"))
    return a


@transaction.atomic
def finalize_synthetic_ipip_attempt(attempt_id):
    v,dims,_,_=checked_bank();a=checked_attempt(attempt_id,v)
    pairs=stored_pairs(a,v);summary=score_ipip(pairs);digest=response_hash(pairs)
    result=AssessmentResult.objects.filter(attempt=a).first()
    if result:
        actual=dict(result.dimension_scores.values_list("dimension__code","raw_score"))
        meta=list(result.dimension_scores.values_list("dimension__version_id","answered_count"))
        if (a.status!="scored" or not summary["complete"] or result.input_hash!=digest or result.summary!=summary or result.status!=summary["status"] or result.scoring_version!=SCORING or actual!=summary["raw_scores"] or len(meta)!=5 or any(x!=(v.pk,10) for x in meta)):
            raise ImportRejected("Stored synthetic IPIP result differs; no overwrite.")
        return result,summary
    if a.status!="in_progress":raise ImportRejected("Invalid attempt state.")
    # Complete domains may be previewed; finalization waits for all 50 items so Stage 6
    # non-null dimension-score rows remain compatible, without changing schema.
    if not summary["complete"]:return None,summary
    result=AssessmentResult.objects.create(attempt=a,scoring_version=SCORING,input_hash=digest,status=summary["status"],summary=summary)
    AssessmentDimensionScore.objects.bulk_create([AssessmentDimensionScore(result=result,dimension=dims[d],answered_count=10,raw_score=summary["raw_scores"][d]) for d in ORDER])
    a.status="scored";a.scored_at=timezone.now();a.save(update_fields=["status","scored_at"])
    return result,summary
