"""Original internal CDRA v0.1 reasoning-practice bank and deterministic scoring."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from .onet_parser import FileManifest, SourceValidationError, manifest

INSTRUMENT = "careerdon_cdra"
VERSION = "0.1"
SCORING = "cdra-correct-option-v1"
PARSER = "cdra-original-bank-v1"
ORDER = ("N", "L", "V", "S")
DIMENSIONS = dict(zip(ORDER, (
    "Numerical reasoning", "Logical and abstract reasoning",
    "Verbal reasoning", "Spatial reasoning (limited 2D)",
)))
CODES = ("A", "B", "C", "D")
ITEMS_NAME = "cdra_v01_items.json"
KEYS_NAME = "cdra_v01_private_keys.json"
ITEMS_HASH = "0d8bb0a8af0f1b06357566ed954815b263dc9b828a424a2d3298e80a5f2ed53e"
KEYS_HASH = "577e9ca49e58fa6b69fe23fc66c4ba43b7e35a07a35c2f8d3de0789c415879b2"
ITEMS_COLUMNS = ("item_number", "local_item_id", "dimension", "prompt", "options")
KEYS_COLUMNS = ("item_number", "local_item_id", "correct_option_code", "rationale")


@dataclass(frozen=True)
class CdraItem:
    number: int
    local_id: str
    dimension: str
    prompt: str
    options: tuple[str, ...]
    correct: str
    rationale: str


@dataclass(frozen=True)
class CdraBank:
    questions: FileManifest
    private_keys: FileManifest
    items: tuple[CdraItem, ...]


def item_identity(number):
    if type(number) is not int or not 1 <= number <= 24:
        raise ValueError("Unknown CDRA item number.")
    dim = ORDER[(number - 1) // 6]
    return dim, f"CDRA-{dim}{(number - 1) % 6 + 1:02d}"


def _load(path, name, pin, columns, field):
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise SourceValidationError(f"Cannot read bundled CDRA {name}.") from exc
    meta = manifest(name, raw, row_count=24, columns=columns)
    if meta.sha256 != pin:
        raise SourceValidationError(f"CDRA {name} SHA-256 differs; do not edit the versioned bank.")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise SourceValidationError(f"Invalid CDRA {name} JSON.") from exc
    ident = dict(instrument_key=INSTRUMENT, version_tag=VERSION, language="en", scoring_version=SCORING)
    if (not isinstance(doc, dict) or any(doc.get(k) != v for k,v in ident.items())
        or not isinstance(doc.get(field), list) or len(doc[field]) != 24):
        raise SourceValidationError("Wrong CDRA version or row count.")
    return meta, doc[field]


def read_bank(items_file=None, keys_file=None):
    data = Path(__file__).resolve().parents[1] / "data"
    question_meta, rows = _load(items_file or data / ITEMS_NAME, ITEMS_NAME, ITEMS_HASH, ITEMS_COLUMNS, "items")
    key_meta, keys = _load(keys_file or data / KEYS_NAME, KEYS_NAME, KEYS_HASH, KEYS_COLUMNS, "keys")
    items = []
    for n, (row, key) in enumerate(zip(rows, keys), 1):
        dim, local = item_identity(n)
        if not isinstance(row, dict) or not isinstance(key, dict):
            raise SourceValidationError("Invalid CDRA item or key.")
        if (set(row) != set(ITEMS_COLUMNS) or set(key) != set(KEYS_COLUMNS) or
            type(row["item_number"]) is not int or type(key["item_number"]) is not int or
            row["item_number"] != n or key["item_number"] != n or row["dimension"] != dim or
            row["local_item_id"] != local or key["local_item_id"] != local):
            raise SourceValidationError(f"CDRA item/key identity mismatch at {n}.")
        options = row["options"]
        if (not isinstance(row["prompt"], str) or not row["prompt"].strip() or
            not isinstance(options, dict) or tuple(options) != CODES or
            any(not isinstance(t, str) or not t.strip() or len(t) > 250 for t in options.values()) or
            len(set(options.values())) != 4 or key["correct_option_code"] not in CODES or
            not isinstance(key["rationale"], str) or not key["rationale"].strip()):
            raise SourceValidationError(f"Invalid CDRA question/options/key at {n}.")
        items.append(CdraItem(n, local, dim, row["prompt"], tuple(options.values()),
                              key["correct_option_code"], key["rationale"]))
    if len({i.prompt for i in items}) != 24 or any(sum(i.correct == c for i in items) != 6 for c in CODES):
        raise SourceValidationError("CDRA duplicate prompt or unexpected key balance.")
    return CdraBank(question_meta, key_meta, tuple(items))


def validate_pairs(pairs):
    values = {}
    for n, code in pairs:
        item_identity(n)
        if n in values:
            raise ValueError("Duplicate CDRA response item.")
        if code is not None and (type(code) is not str or code not in CODES):
            raise ValueError("CDRA response must be option ID A–D or null; no client-supplied scores.")
        values[n] = code
    return values


def score_cdra(pairs, bank=None):
    bank = bank or read_bank()
    values = validate_pairs(pairs)
    answered = dict.fromkeys(ORDER, 0)
    correct = dict.fromkeys(ORDER, 0)
    for row in bank.items:
        choice = values.get(row.number)
        if choice is not None:
            answered[row.dimension] += 1
            correct[row.dimension] += int(choice == row.correct)
    complete = sum(answered.values()) == 24
    raw_scores = {d: correct[d] if answered[d] == 6 else None for d in ORDER}
    return {
        "scoring_version": SCORING, "order": list(ORDER),
        "raw_scores": raw_scores,
        "percent_correct": {d: round(raw_scores[d] * 100 / 6, 2) if raw_scores[d] is not None else None for d in ORDER},
        "correct_observed": correct, "answered_counts": answered,
        "missing_counts": {d: 6 - answered[d] for d in ORDER},
        "answered_count": sum(answered.values()), "missing_count": 24 - sum(answered.values()),
        "total_correct": sum(correct.values()) if complete else None,
        "complete": complete, "status": "complete" if complete else "needs_completion",
        "practice_only": True, "ready_for_matching": False,
        "interpretation": "Descriptive original reasoning practice only; no IQ, norms, ability screening or career-ranking weight.",
    }


def response_hash(pairs):
    values = validate_pairs(pairs)
    return hashlib.sha256(json.dumps([INSTRUMENT, VERSION, SCORING, ITEMS_HASH, KEYS_HASH,
        [values.get(n) for n in range(1, 25)]], separators=(",", ":")).encode()).hexdigest()


def demo_pairs(mode="complete", bank=None):
    if mode not in ("complete", "incomplete", "all_correct", "all_wrong"):
        raise ValueError("Unknown CDRA demo mode.")
    bank = bank or read_bank()
    targets = dict(zip(ORDER, (5, 6, 4, 3)))
    if mode == "all_correct":
        targets = dict.fromkeys(ORDER, 6)
    if mode == "all_wrong":
        targets = dict.fromkeys(ORDER, 0)
    pairs = []
    for row in bank.items:
        ordinal = (row.number - 1) % 6 + 1
        choice = row.correct if ordinal <= targets[row.dimension] else next(c for c in CODES if c != row.correct)
        if mode == "incomplete" and row.number >= 23:
            choice = None
        pairs.append((row.number, choice))
    return pairs
