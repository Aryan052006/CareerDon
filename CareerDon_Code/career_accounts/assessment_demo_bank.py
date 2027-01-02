"""Read-only validation of earlier banks and pure scoring adapters.

No CLI attempt service is used to start, save or finalize an attempt. Reuse only
the existing read-only bank integrity checks and pure definition functions.
External item text is verified server-side but not delivered to this QA UI.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from career_clarity.services import (
    riasec_attempts, riasec_definition, ipip_attempts, ipip_definition,
    cdra_attempts, cdra_definition, work_preferences_attempts, work_preferences_definition,
)
from .assessment_demo_logic import (
    COUNTS, EXTERNAL, DemoRejected, Question, fingerprint, resolve_pairs, public_summary,
)


@dataclass(frozen=True)
class Bank:
    instrument: str
    version_id: object
    version_tag: str
    scoring_version: str
    fingerprint: str
    questions: tuple
    dimensions: dict
    scorer: object

    def score(self, responses):
        pairs = resolve_pairs(responses, self.questions, numeric=self.instrument in EXTERNAL)
        summary = self.scorer(pairs)
        return public_summary(summary, self.dimensions)


def _verify_external_text(definition, items):
    raw = (Path(definition.__file__).resolve().parents[1] / "data" / definition.BANK_NAME).read_bytes()
    if hashlib.sha256(raw).hexdigest() != definition.BANK_HASH:
        raise DemoRejected("The pinned assessment bank file has changed.")
    rows = json.loads(raw.decode("utf-8"))["items"]
    expected = [(r["item_number"], r["prompt"]) for r in rows]
    if [(n, items[n].prompt) for n in sorted(items)] != expected:
        raise DemoRejected("The registered assessment bank wording has changed.")
    if definition is riasec_definition and any(items[r["item_number"]].printed_page != r["printed_page"] for r in rows):
        raise DemoRejected("The registered source-page metadata has changed.")


def load_bank(key):
    if key not in COUNTS:
        raise DemoRejected("Unknown assessment.")
    try:
        if key == "onet_mini_ip":
            v, dims, items, options = riasec_attempts.checked_bank()
            definition, scorer = riasec_definition, riasec_definition.score_riasec
            _verify_external_text(definition, items)
        elif key == "ipip_50":
            v, dims, items, options = ipip_attempts.checked_bank()
            definition, scorer = ipip_definition, ipip_definition.score_ipip
            _verify_external_text(definition, items)
        elif key == "careerdon_cdra":
            bank, v, dims, items, options = cdra_attempts.checked_bank()
            definition = cdra_definition
            scorer = lambda pairs: cdra_definition.score_cdra(pairs, bank)
        else:
            _, v, dims, items, options = work_preferences_attempts.checked_bank()
            definition, scorer = work_preferences_definition, work_preferences_definition.score_work_preferences
        if (v.instrument_key != key or v.version_tag != definition.VERSION or
                v.scoring_version != definition.SCORING or v.review_state != "internal" or
                v.source_release.approval_state != "research_only"):
            raise DemoRejected("This bank is not enabled for internal QA.")
        if sorted(items) != list(range(1, COUNTS[key] + 1)):
            raise DemoRejected("The bank is incomplete.")
        rows = []
        questions = []
        for n in sorted(items):
            opts = tuple((o.option_code, o.label, o.raw_value)
                         for o in sorted(options[n].values(), key=lambda o: o.position))
            if not opts:
                raise DemoRejected("Missing options.")
            item = items[n]
            rows.append((n, item.prompt, opts))
            if key in EXTERNAL:
                prompt = f"Fictional response test — item {n}. Source question wording is withheld pending release review."
            elif key == "careerdon_work_preferences":
                prompt = "For the fictional test persona: " + item.prompt
            else:
                prompt = item.prompt
            questions.append(Question(n, prompt, opts))
        digest = fingerprint({"key": key, "version": str(v.pk), "scoring": v.scoring_version,
                              "source_bank": v.source_bank.sha256, "source_original": v.source_pdf.sha256,
                              "items": rows})
        return Bank(key, v.pk, v.version_tag, v.scoring_version, digest, tuple(questions), definition.DIMENSIONS, scorer)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        # These are controlled integrity/availability failures; no bank details returned to UI.
        if isinstance(exc, DemoRejected):
            raise
        raise DemoRejected("Bank unavailable or integrity check failed. Run the earlier bank audit.") from exc
