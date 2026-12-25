"""Synthetic-only adapter. No user identity, real participants, API, or ranking."""
from django.db import transaction
from django.utils import timezone
from ..models import (
    AssessmentVersion, AssessmentDimension, AssessmentItem, AssessmentOption,
    AssessmentAttempt, AssessmentResponse, AssessmentResult, AssessmentDimensionScore,
)
from .onet_import import ImportRejected
from .work_preferences_import import audit_bank
from .work_preferences_definition import (
    read_bank, validate_pairs, demo_pairs, score_work_preferences, response_hash, SCORING, ORDER,
)
from .riasec_attempts import checked_attempt


def checked_bank():
    bank = read_bank()
    verified = audit_bank(bank)
    v = AssessmentVersion.objects.get(pk=verified["version_id"])
    dims = {r.code: r for r in AssessmentDimension.objects.filter(version=v)}
    items = {r.item_number: r for r in AssessmentItem.objects.filter(version=v)}
    options = {n: {} for n in items}
    for r in AssessmentOption.objects.filter(item__version=v).select_related("item"):
        options[r.item.item_number][r.option_code] = r
    return bank, v, dims, items, options


def preview_demo(mode="complete"):
    bank, _, _, _, options = checked_bank()
    pairs = [(n, options[n][code].option_code if code is not None else None)
             for n, code in demo_pairs(mode)]
    return score_work_preferences(pairs)


@transaction.atomic
def start_synthetic_work_preferences_attempt():
    _, v, _, _, _ = checked_bank()
    return AssessmentAttempt.objects.create(version=v, mode="synthetic")


@transaction.atomic
def save_synthetic_work_preferences_responses(attempt_id, selections):
    _, v, _, items, options = checked_bank()
    a = checked_attempt(attempt_id, v)
    if a.status != "in_progress":
        raise ImportRejected("Finalized attempt is locked.")
    try:
        values = validate_pairs(selections)
    except (ValueError, TypeError) as exc:
        raise ImportRejected(str(exc)) from exc
    for n, code in values.items():
        opt = options[n][code] if code is not None else None
        AssessmentResponse.objects.update_or_create(
            attempt=a, item=items[n], defaults=dict(option=opt, state="answered" if opt else "skipped"))
    return a


def stored_pairs(a, v):
    pairs = []
    for response in AssessmentResponse.objects.filter(attempt=a).select_related("item", "option"):
        if (response.item.version_id != v.pk or
            (response.option_id is not None and response.option.item_id != response.item_id) or
            (response.state, response.option_id is not None) not in (("answered", True), ("skipped", False))):
            raise ImportRejected("Cross-version, cross-item or invalid stored work preference response.")
        pairs.append((response.item.item_number, response.option.option_code if response.option_id else None))
    try:
        validate_pairs(pairs)
    except ValueError as exc:
        raise ImportRejected(str(exc)) from exc
    return pairs


@transaction.atomic
def finalize_synthetic_work_preferences_attempt(attempt_id):
    bank, v, dims, _, _ = checked_bank()
    a = checked_attempt(attempt_id, v)
    pairs = stored_pairs(a, v)
    summary = score_work_preferences(pairs)
    digest = response_hash(pairs)
    result = AssessmentResult.objects.filter(attempt=a).first()
    if result:
        actual = dict(result.dimension_scores.values_list("dimension__code", "raw_score"))
        meta = list(result.dimension_scores.values_list("dimension__version_id", "answered_count"))
        if (a.status != "scored" or not summary["complete"] or result.input_hash != digest or
            result.summary != summary or result.status != summary["status"] or result.scoring_version != SCORING or
            actual != summary["raw_scores"] or len(meta) != 6 or any(x != (v.pk, 2) for x in meta)):
            raise ImportRejected("Stored synthetic work preference result differs; no overwrite.")
        return result, summary
    if a.status != "in_progress":
        raise ImportRejected("Invalid attempt state.")
    # Retain Stage 6 non-null dimension score model, preview incomplete domains without final persistence.
    if not summary["complete"]:
        return None, summary
    result = AssessmentResult.objects.create(attempt=a, scoring_version=SCORING,
        input_hash=digest, status=summary["status"], summary=summary)
    AssessmentDimensionScore.objects.bulk_create([
        AssessmentDimensionScore(result=result, dimension=dims[d], answered_count=2,
                                 raw_score=summary["raw_scores"][d]) for d in ORDER])
    a.status = "scored"
    a.scored_at = timezone.now()
    a.save(update_fields=["status", "scored_at"])
    return result, summary
