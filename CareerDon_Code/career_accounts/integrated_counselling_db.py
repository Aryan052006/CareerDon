"""Local command only. No HTTP view imports this module."""
import json
from .readiness_db import read_only
from .real_counselling_db import preview_in_transaction
from .assessment_journey_bundle import build_bundle
from .assessment_review_db import catalog
from .source_review_db import dossier
from .integrated_counselling_logic import assemble


def build_demo(paths, *, progress=lambda _: None):
    with read_only():
        progress("Verifying all four fixed assessment banks and scoring 116 fictional inputs...")
        baseline=build_bundle("baseline")
        flat=build_bundle("flat_interest")
        metadata=catalog()
        reference,audit=preview_in_transaction(paths,progress=progress)
        releases,rows=dossier()
        credits={}
        for key,row in rows.items():
            if row.get("review_pin_valid"):
                credits[key]=json.loads(releases[key].terms_reference)["attribution"]
        return assemble(baseline,flat,metadata,reference,audit,credits)
