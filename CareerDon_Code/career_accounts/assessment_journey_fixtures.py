"""Pure, server-defined fictional inputs; never accept participant responses."""
from career_clarity.services import (
    riasec_definition as ri, ipip_definition as ip, cdra_definition as cd,
    work_preferences_definition as wp,
)
from .assessment_demo_logic import DemoRejected
from .assessment_journey_logic import CASES, ORDER


def fixture_pairs(case_key):
    if case_key not in CASES:
        raise DemoRejected("Unknown fictional scenario.")
    if case_key == "baseline":
        return dict(zip(ORDER, (ri.demo_pairs(), ip.demo_pairs(), cd.demo_pairs(), wp.demo_pairs())))
    return dict(zip(ORDER, (ri.demo_pairs("flat"), ip.demo_pairs("neutral"),
                          cd.demo_pairs("all_wrong"), wp.demo_pairs("flat"))))
