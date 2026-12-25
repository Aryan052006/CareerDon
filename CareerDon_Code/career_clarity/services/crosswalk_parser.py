"""Parse the original 2022 O*NET→ESCO crosswalk and resolve source identifiers."""
import csv
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from .onet_parser import FileManifest, SourceValidationError, manifest
from .esco_parser import uri_ok

SOURCE_NAME = "ONET_(Occupations)_0_updated.csv"
SOURCE_SHA256 = "82179a0a3340da97b63df90134d8d941ec3c2c478334d855b69e4dd57a91b620"
PARSER_VERSION = "onet-esco-crosswalk-v1"
VERSION = "1"
HEADERS = ("O*NET Id", "O*NET Title", "O*NET Description", "ESCO or ISCO URI", "ESCO or ISCO Title", "ESCO or ISCO Description", "Type of Match")
RELATIONS = ("exactMatch", "broadMatch", "narrowMatch", "closeMatch", "exactISCO")
METADATA = {
    "Mapping project name": "ESCO-O*NET Crosswalk",
    "Mapping project author": "ESCO Secretariat in collaboration with the U.S. Department of Labor/Employment and Training Administration",
    "Mapping project version": "1", "Mapping project version date": "Sep-22",
    "Classification 1 Name": "O*NET", "Classification 1 Concept type": "Occupation",
    "Classification 1 Version": "O*NET-SOC 2019", "Classification 1 Language": "English",
    "Classification 1 Landing page": "https://www.onetonline.org/",
    "Classification 2 Name": "ESCO", "Classification 2 Concept type": "Occupation",
    "Classification 2 Version": "v1.1.0", "Classification 2 Language": "English",
    "Classification 2 Landing page": "https://esco.ec.europa.eu/en",
}
EXPECTED = {"records": 4253, "valid_pairs": 4250, "invalid_pairs": 3,
            "valid_occupation_pairs": 4207, "valid_isco_pairs": 43,
            "exactMatch": 498, "broadMatch": 2053, "narrowMatch": 227, "closeMatch": 1432, "exactISCO": 43,
            "valid_exactMatch": 498, "valid_broadMatch": 2053, "valid_narrowMatch": 227,
            "valid_closeMatch": 1429, "valid_exactISCO": 43,
            "rankable_total": 923, "rankable_unique_exact": 483, "rankable_ambiguous_exact": 7,
            "rankable_no_exact": 433, "onet_without_crosswalk": 76}


@dataclass(frozen=True)
class CrosswalkRow:
    row: int
    onet_code: str
    onet_title: str
    onet_description: str
    target_uri: str
    target_title: str
    target_description: str
    relation: str

    @property
    def target_kind(self):
        return "group" if self.relation == "exactISCO" else "occupation"


@dataclass(frozen=True)
class CrosswalkBatch:
    file: FileManifest
    metadata: tuple[tuple[str, ...], ...]
    records: tuple[CrosswalkRow, ...]


@dataclass(frozen=True)
class Resolution:
    row: CrosswalkRow
    onet_found: bool
    target_found: bool
    validity: bool
    mapping_status: str
    reason: str


def parse_crosswalk(source, *, expected_count=4253, expected_hash=SOURCE_SHA256):
    try:
        raw = Path(source).read_bytes()
    except OSError as exc:
        raise SourceValidationError("Cannot read original O*NET–ESCO crosswalk CSV.") from exc
    m = manifest(SOURCE_NAME, raw, columns=HEADERS)
    if expected_hash is not None and m.sha256 != expected_hash:
        raise SourceValidationError("Crosswalk SHA-256 differs from the audited original source. Do not re-save it in Excel.")
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        preamble = tuple(tuple(next(reader, ())) for _ in range(16))
        expected_pre = tuple((key, value, "", "", "", "", "") for key, value in METADATA.items()) + (("",)*7,)*2
        if preamble != expected_pre or tuple(next(reader, ())) != HEADERS:
            raise SourceValidationError("Crosswalk metadata or header at logical record 17 differs from the reviewed release.")
        rows, seen = [], set()
        for n, fields in enumerate(reader, 18):
            if len(fields) != 7 or any(not v.strip() or "\0" in v for v in fields):
                raise SourceValidationError(f"Crosswalk record {n}: invalid or missing field.")
            r = CrosswalkRow(n, *fields)
            kind = "isco" if r.target_kind == "group" else "occupation"
            if not re.fullmatch(r"[0-9]{2}-[0-9]{4}\.[0-9]{2}", r.onet_code) or r.relation not in RELATIONS or not uri_ok(r.target_uri, kind):
                raise SourceValidationError(f"Crosswalk record {n}: invalid code, URI or relation.")
            identity = (r.onet_code, r.target_uri)
            if identity in seen:
                raise SourceValidationError(f"Crosswalk record {n}: duplicate source-target pair.")
            seen.add(identity); rows.append(r)
    except (UnicodeError, csv.Error) as exc:
        raise SourceValidationError("Crosswalk invalid UTF-8 or CSV syntax.") from exc
    if len(rows) != expected_count:
        raise SourceValidationError(f"Expected {expected_count} crosswalk rows; found {len(rows)}.")
    return CrosswalkBatch(manifest(SOURCE_NAME, raw, row_count=len(rows), columns=HEADERS), preamble, tuple(rows))


def resolve_crosswalk(batch, onet_codes, occupation_uris, group_uris, rankable_codes, *, enforce=True):
    onet_codes, occupation_uris, group_uris, rankable_codes = map(set, (onet_codes, occupation_uris, group_uris, rankable_codes))
    if not rankable_codes <= onet_codes or occupation_uris & group_uris:
        raise SourceValidationError("Inconsistent source master identity sets.")
    raw_exact_counts = Counter(r.onet_code for r in batch.records if r.relation == "exactMatch")
    decisions = []
    valid_counts, raw_counts = Counter(), Counter()
    exact_status = defaultdict(set)
    for r in batch.records:
        raw_counts[r.relation] += 1
        onet_found = r.onet_code in onet_codes
        target_found = r.target_uri in (group_uris if r.target_kind == "group" else occupation_uris)
        valid = onet_found and target_found
        if not valid:
            status = "unresolved"
            reason = ";".join(s for s, missing in (("missing_onet_code", not onet_found), ("missing_current_target_uri", not target_found)) if missing)
        else:
            valid_counts[r.relation] += 1
            if r.relation == "exactMatch":
                status = "ambiguous_exact" if raw_exact_counts[r.onet_code] > 1 else "unique_exact"
                exact_status[r.onet_code].add(status)
                reason = "multiple_exact_targets_require_review" if status == "ambiguous_exact" else "identifier_compatible_exact_pending_review"
            elif r.target_kind == "group":
                status, reason = "isco_group", "classification_group_not_occupation"
            else:
                status, reason = "non_exact", "related_not_equivalent"
        decisions.append(Resolution(r, onet_found, target_found, valid, status, reason))
    valid_records = sum(valid_counts.values())
    unique = sum(exact_status[c] == {"unique_exact"} for c in rankable_codes)
    ambiguous = sum("ambiguous_exact" in exact_status[c] for c in rankable_codes)
    quality = dict(records=len(decisions), valid_pairs=valid_records, invalid_pairs=len(decisions)-valid_records,
                   valid_occupation_pairs=valid_records-valid_counts["exactISCO"], valid_isco_pairs=valid_counts["exactISCO"],
                   **{k: raw_counts[k] for k in RELATIONS}, **{f"valid_{k}": valid_counts[k] for k in RELATIONS},
                   rankable_total=len(rankable_codes), rankable_unique_exact=unique, rankable_ambiguous_exact=ambiguous,
                   rankable_no_exact=len(rankable_codes)-unique-ambiguous,
                   onet_without_crosswalk=len(onet_codes - {r.onet_code for r in batch.records}))
    if enforce and quality != EXPECTED:
        raise SourceValidationError(f"Crosswalk baseline differs from reviewed source versions: {quality}.")
    return tuple(decisions), quality
