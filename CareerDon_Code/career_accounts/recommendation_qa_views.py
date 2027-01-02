"""Local-only read-only recommendation QA. Never queries real occupation rows."""
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import render
from django.views.decorators.http import require_safe
from .models import DemoAssessmentSession
from .assessment_demo_views import qa_access, _bank, _digest
from .assessment_demo_logic import DemoRejected, resolve_pairs
from .recommendation_qa_logic import qa_match, example_pairs, browse_fixtures, fixture_view, SCENARIOS, FILTERS
from .recommendation_qa_catalog import BY_ID, FIXTURE_VERSION


def _param(request, name, default, allowed=None, maxlen=100):
    values = request.GET.getlist(name)
    if len(values) > 1:
        raise ValueError("Repeated filter.")
    value = values[0] if values else default
    if len(value) > maxlen or (allowed is not None and value not in allowed):
        raise ValueError("Invalid filter.")
    return value


def _results(request, pairs, *, mode, scenario=None):
    try:
        fit = _param(request, "fit", "all", {x[0] for x in FILTERS})
    except ValueError:
        return HttpResponseBadRequest("Invalid fit filter.")
    data = qa_match(pairs, fit)
    return render(request, "career_accounts/recommendation_qa_results.html", {
        "section": "recommendations", "data": data, "mode": mode, "scenario": scenario,
        "scenarios": SCENARIOS, "filters": FILTERS,
    })


@qa_access(profile=False)
@require_safe
def example(request):
    try:
        scenario = _param(request, "scenario", "complete", {x[0] for x in SCENARIOS})
    except ValueError:
        return HttpResponseBadRequest("Invalid example scenario.")
    return _results(request, example_pairs(scenario), mode="example", scenario=scenario)


@qa_access()
@require_safe
def session(request):
    # No client-supplied account/attempt ID or vector; only the signed-in account's own fictional RIASEC test.
    s = DemoAssessmentSession.objects.select_for_update().filter(
        user=request.qa_user, instrument_key="onet_mini_ip", status="completed").first()
    if s is None:
        return render(request, "career_accounts/recommendation_qa_missing.html", {"section": "recommendations"})
    bank = _bank(s)
    summary = bank.score(s.responses)
    if (not summary["complete"] or s.input_hash != _digest(s) or s.summary != summary or
            summary["eligible_for_personal_matching"] is not False):
        raise DemoRejected("Saved fictional RIASEC test does not match its pinned responses. No comparison is shown.")
    pairs = resolve_pairs(s.responses, bank.questions, numeric=True)
    return _results(request, pairs, mode="session")


@qa_access(profile=False)
@require_safe
def browse(request):
    try:
        query = _param(request, "q", "").strip()
        results = browse_fixtures(query)
    except ValueError:
        return HttpResponseBadRequest("Invalid search.")
    return render(request, "career_accounts/recommendation_qa_browse.html", {
        "section": "careers", "query": query, "fixtures": results, "fixture_version": FIXTURE_VERSION,
    })


@qa_access(profile=False)
@require_safe
def detail(request, fixture_id):
    fixture = BY_ID.get(fixture_id)
    if fixture is None:
        raise Http404()
    return render(request, "career_accounts/recommendation_qa_detail.html", {
        "section": "careers", "fixture": fixture_view(fixture), "fixture_version": FIXTURE_VERSION,
    })
