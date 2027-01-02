"""Only built-in fictional inputs may reach the pinned scoring adapters."""
from .assessment_demo_bank import load_bank
from .assessment_demo_logic import DemoRejected
from .assessment_journey_logic import ORDER, make_entry
from .assessment_journey_fixtures import fixture_pairs


def build_bundle(case_key):
    try:
        fixtures = fixture_pairs(case_key)
        return {key: make_entry(load_bank(key), fixtures[key]) for key in ORDER}
    except (OSError, ValueError, TypeError, KeyError) as exc:
        if isinstance(exc, DemoRejected):
            raise
        raise DemoRejected("The fixed fictional case or bank is unavailable.") from exc
