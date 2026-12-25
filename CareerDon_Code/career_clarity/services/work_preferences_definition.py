"""Original English work preferences draft; descriptive, not a validated test."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from .onet_parser import FileManifest, SourceValidationError, manifest

INSTRUMENT = "careerdon_work_preferences"
VERSION = "0.1"
SCORING = "work-preferences-pair-mean-v1"
PARSER = "work-preferences-original-bank-v1"
ORDER = ("achievement", "working_conditions", "recognition", "relationships", "support", "independence")
DIMENSIONS = dict(zip(ORDER, ("Achievement", "Working Conditions", "Recognition",
                             "Relationships", "Support", "Independence")))
PREFIXES = ("A", "W", "R", "L", "S", "I")
STEM = "When choosing your next job, how important is each of the following to you?"
OPTIONS = tuple((f"v{i}", label, i) for i, label in enumerate(
    ("Not important", "Slightly important", "Moderately important", "Very important", "Essential"), 1
)) + (("unsure", "Not sure", None),)
OPTION_VALUES = {code: value for code, _, value in OPTIONS}
BANK_NAME = "work_preferences_v01.json"
BANK_HASH = "481cc8e830e3d4f9052053226f0ecf75b785e40b84b1a3a92ad7a71ee07fa3e9"
COLUMNS = ("item_number", "local_item_id", "dimension", "prompt")


@dataclass(frozen=True)
class PreferenceItem:
    number: int
    local_id: str
    dimension: str
    prompt: str


@dataclass(frozen=True)
class PreferenceBank:
    file: FileManifest
    items: tuple[PreferenceItem, ...]


def item_identity(number):
    if type(number) is not int or not 1 <= number <= 12:
        raise ValueError("Unknown work preference item number.")
    group = (number - 1) // 2
    return ORDER[group], f"WV-{PREFIXES[group]}{(number - 1) % 2 + 1}"


def read_bank(path=None):
    path = Path(path) if path is not None else Path(__file__).resolve().parents[1] / "data" / BANK_NAME
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SourceValidationError("Cannot read bundled original work preferences bank.") from exc
    info = manifest(BANK_NAME, raw, row_count=12, columns=COLUMNS)
    if info.sha256 != BANK_HASH:
        raise SourceValidationError("Work preferences SHA-256 differs; do not modify the versioned bank.")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise SourceValidationError("Invalid work preferences bank JSON.") from exc
    expected = dict(instrument_key=INSTRUMENT, version_tag=VERSION, language="en",
                    scoring_version=SCORING, stem=STEM,
                    scale=[dict(option_code=c, label=l, raw_value=v) for c, l, v in OPTIONS])
    if (not isinstance(doc, dict) or any(doc.get(k) != v for k,v in expected.items())
        or not isinstance(doc.get("items"), list) or len(doc["items"]) != 12):
        raise SourceValidationError("Work preferences version, stem, response scale or count mismatch.")
    rows = []
    for n, r in enumerate(doc["items"], 1):
        dim, local = item_identity(n)
        if (not isinstance(r, dict) or set(r) != set(COLUMNS) or
            type(r["item_number"]) is not int or r["item_number"] != n or
            r["dimension"] != dim or r["local_item_id"] != local or
            not isinstance(r["prompt"], str) or not r["prompt"].strip()):
            raise SourceValidationError(f"Invalid work preference item {n}.")
        rows.append(PreferenceItem(n, local, dim, r["prompt"]))
    if len({row.prompt for row in rows}) != 12:
        raise SourceValidationError("Duplicate work preference prompt.")
    return PreferenceBank(info, tuple(rows))


def validate_pairs(pairs):
    values = {}
    for n, code in pairs:
        item_identity(n)
        if n in values:
            raise ValueError("Duplicate work preference response item.")
        if code is not None and (type(code) is not str or code not in OPTION_VALUES):
            raise ValueError("Select option ID v1–v5, unsure, or null; do not submit numeric scores.")
        values[n] = code
    return values


def score_work_preferences(pairs):
    values = validate_pairs(pairs)
    answered = dict.fromkeys(ORDER, 0)
    sums = dict.fromkeys(ORDER, 0)
    unsure = dict.fromkeys(ORDER, 0)
    for n, code in values.items():
        dim, _ = item_identity(n)
        if code == "unsure":
            unsure[dim] += 1
        elif code is not None:
            answered[dim] += 1
            sums[dim] += OPTION_VALUES[code]
    raw = {d: sums[d] if answered[d] == 2 else None for d in ORDER}
    means = {d: raw[d] / 2 if raw[d] is not None else None for d in ORDER}
    complete = sum(answered.values()) == 12
    flat = len(set(means.values())) == 1 if complete else None
    return {
        "scoring_version": SCORING, "order": list(ORDER),
        "raw_scores": raw,  # integer pair sums for existing database field (2–10)
        "means": means,     # canonical feature: original 1–5 scale
        "percent_of_range": {d: (means[d]-1)*25 if means[d] is not None else None for d in ORDER},
        "answered_counts": answered, "unsure_counts": unsure,
        "skipped_or_unanswered_counts": {d: 2-answered[d]-unsure[d] for d in ORDER},
        "missing_counts": {d: 2-answered[d] for d in ORDER},
        "answered_count": sum(answered.values()), "missing_count": 12-sum(answered.values()),
        "complete": complete, "status": "complete" if complete else "needs_completion",
        "flat": flat, "priority_reflection_suggested": flat is True,
        "context_only": True, "ready_for_matching": False,
        "interpretation": "Original descriptive job preferences only; not occupational work-value ratings, a validated test, a percentile, or a ranking weight.",
    }


def response_hash(pairs):
    values = validate_pairs(pairs)
    # Explicit unsure is distinguishable from skipped/absent in canonical inputs.
    return hashlib.sha256(json.dumps([INSTRUMENT, VERSION, SCORING, BANK_HASH,
        [values.get(n) for n in range(1, 13)]], separators=(",", ":")).encode()).hexdigest()


def demo_pairs(mode="complete"):
    if mode not in ("complete", "incomplete", "all_essential", "all_not_important", "flat"):
        raise ValueError("Unknown work preferences demo mode.")
    vals = ("v4","v5","v4","v4","v3","v4","v5","v5","v4","v4","v5","v4")
    if mode == "all_essential":
        vals = ("v5",)*12
    elif mode == "all_not_important":
        vals = ("v1",)*12
    elif mode == "flat":
        vals = ("v3",)*12
    elif mode == "incomplete":
        vals = vals[:9]+(None, vals[10], "unsure")
    return list(enumerate(vals, 1))
