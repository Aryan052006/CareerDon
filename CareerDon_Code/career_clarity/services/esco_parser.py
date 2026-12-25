"""Pure ESCO 1.2.1 English parser. Preserve raw fields, use URI identity."""
import csv
import io
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter

from .onet_parser import SourceValidationError, FileManifest, manifest

PARSER_VERSION = "esco-core-v1"
VERSION = "1.2.1"
GROUP = "ISCOGroups_en.csv"
OCC = "occupations_en.csv"
SKILL = "skills_en.csv"
LINK = "occupationSkillRelations_en.csv"
DICT = "dictionary_en.csv"
HEADERS = {
    GROUP: ("conceptType", "conceptUri", "code", "preferredLabel", "status", "altLabels", "inScheme", "description"),
    OCC: ("conceptType", "conceptUri", "iscoGroup", "preferredLabel", "altLabels", "hiddenLabels", "status", "modifiedDate", "regulatedProfessionNote", "scopeNote", "definition", "inScheme", "description", "code", "naceCode"),
    SKILL: ("conceptType", "conceptUri", "skillType", "reuseLevel", "preferredLabel", "altLabels", "hiddenLabels", "status", "modifiedDate", "scopeNote", "definition", "inScheme", "description"),
    LINK: ("occupationUri", "occupationLabel", "relationType", "skillType", "skillUri", "skillLabel"),
    DICT: ("filename", "data header", "property", "description"),
}
RAW_COUNTS = {GROUP: 619, OCC: 3043, SKILL: 13960, LINK: 126051, DICT: 160}
HASHES = {
    GROUP: "7a829bb6fddccbdb028d3ae69d822f2f1ba581522667f6185949c6d0788eaa1c",
    OCC: "8034348d84b6d1dd24a5bcf9609186ecbba0a85457ee2eacd65bddec33a51b4a",
    SKILL: "d03b10efca94b4bcfa260a992cfde89c375f0fa12095d6662a663cfd2f9f2950",
    LINK: "e1a46511f0ef4d505f106f1d41f528ef76d289f93e59d4d0cbaac38986102c44",
    DICT: "f20857239063a52af0a7668ae5b178144cb33ff626519fb50451457d59b54fec",
}
EXPECTED_QUALITY = {"groups": 619, "occupations": 3039, "skills": 13939, "links": 126051,
                    "aliases": 87549, "essential": 67600, "optional": 58451,
                    "unclassified_skills": 5, "blank_link_skill_type": 59,
                    "unlinked_skills": 464, "occupation_duplicates": 4, "skill_duplicates": 21}
SKILL_TYPES = {"", "knowledge", "skill/competence"}
REUSE_LEVELS = {"", "cross-sector", "occupation-specific", "sector-specific", "transversal"}


@dataclass(frozen=True)
class Record:
    row: int
    data: dict


@dataclass(frozen=True)
class EscoBatch:
    manifests: dict[str, FileManifest]
    groups: tuple[Record, ...]
    occupations: tuple[Record, ...]
    skills: tuple[Record, ...]
    links: tuple[Record, ...]
    aliases: tuple[tuple, ...]
    quality: dict
    duplicates: tuple[dict, ...]


def fail(filename, row, reason):
    raise SourceValidationError(f"{filename}, logical record {row}: {reason}.")


def modified_at(value, filename="", row=0):
    try:
        if not value.endswith("Z") or "T" not in value:
            raise ValueError
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
        if parsed.tzinfo is None:
            raise ValueError
        return parsed.astimezone(timezone.utc)
    except (ValueError, AttributeError) as exc:
        raise SourceValidationError(f"{filename}, logical record {row}: invalid UTC modifiedDate.") from exc


def read_csv(raw, name, expected, digest):
    m = manifest(name, raw, row_count=None, columns=HEADERS[name])
    if digest is not None and m.sha256 != digest:
        raise SourceValidationError(f"{name}: file bytes differ from the audited ESCO 1.2.1 source. Use the original export.")
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        if tuple(next(reader, [])) != HEADERS[name]:
            fail(name, 1, "unexpected CSV header")
        records = []
        for row, values in enumerate(reader, 2):
            if len(values) != len(HEADERS[name]) or any("\0" in v for v in values):
                fail(name, row, "wrong field count or invalid NUL")
            records.append(Record(row, dict(zip(HEADERS[name], values))))
    except (UnicodeError, csv.Error) as exc:
        raise SourceValidationError(f"{name}: invalid UTF-8 or CSV syntax.") from exc
    if len(records) != expected:
        raise SourceValidationError(f"{name}: expected {expected} rows; got {len(records)}.")
    return records, manifest(name, raw, row_count=len(records), columns=HEADERS[name])


def read_source(source, expected, hashes):
    path = Path(source)
    parsed, manifests = {}, {}
    try:
        if path.is_dir():
            for name in HEADERS:
                parsed[name], manifests[name] = read_csv((path / name).read_bytes(), name, expected[name], hashes.get(name))
        elif path.is_file():
            with zipfile.ZipFile(path) as z:
                for name in HEADERS:
                    matches = [info for info in z.infolist() if not info.is_dir() and Path(info.filename).name == name]
                    if len(matches) != 1 or matches[0].file_size > 100_000_000:
                        raise SourceValidationError(f"ZIP must contain exactly one valid {name}.")
                    parsed[name], manifests[name] = read_csv(z.read(matches[0]), name, expected[name], hashes.get(name))
        else:
            raise SourceValidationError("ESCO source directory or ZIP not found.")
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise SourceValidationError("Cannot read original ESCO source files/ZIP.") from exc
    return parsed, manifests


def uri_ok(uri, kind):
    if kind == "isco":
        return re.fullmatch(r"http://data\.europa\.eu/esco/isco/C[0-9]{1,4}", uri) is not None
    return re.fullmatch(r"http://data\.europa\.eu/esco/" + kind + r"/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", uri) is not None


def common(r, name, kind, concept_type):
    d = r.data
    if (d["conceptType"] != concept_type or not uri_ok(d["conceptUri"], kind) or
        not d["preferredLabel"].strip() or not d["description"].strip() or d["status"] != "released"):
        fail(name, r.row, "invalid concept identity, label, description or status")


def canonicalize(rows, name):
    # Only modifiedDate may differ. Conflicting concepts or repeated identical rows are rejected.
    selected = {}
    pairs = []
    for r in rows:
        d = r.data
        date = modified_at(d["modifiedDate"], name, r.row)
        uri = d["conceptUri"]
        if uri not in selected:
            selected[uri] = r
            continue
        old = selected[uri]
        if {k: v for k, v in old.data.items() if k != "modifiedDate"} != {k: v for k, v in d.items() if k != "modifiedDate"}:
            fail(name, r.row, "conflicting duplicate concept URI")
        old_date = modified_at(old.data["modifiedDate"], name, old.row)
        if old_date == date:
            fail(name, r.row, "duplicate URI with identical modification time")
        if date > old_date:
            selected[uri] = r
        pairs.append((uri, old.row, r.row))
    duplicate_rows = {}
    for uri, a, b in pairs:
        duplicate_rows.setdefault(uri, set()).update((a, b))
    report = [dict(file=name, uri=uri, selected_row=selected[uri].row,
                   discarded_rows=sorted(rs - {selected[uri].row})) for uri, rs in sorted(duplicate_rows.items())]
    return tuple(sorted(selected.values(), key=lambda r: r.row)), report


def parse_esco(source, *, expected=None, hashes=None, quality_expected=None):
    # Custom counts/hash settings are for synthetic unit tests only. CLI always uses defaults.
    default = expected is None
    expected = RAW_COUNTS if default else expected
    hashes = HASHES if hashes is None and default else (hashes or {})
    quality_expected = EXPECTED_QUALITY if quality_expected is None and default else quality_expected
    rows, manifests = read_source(source, expected, hashes)
    groups, group_uris, group_codes = [], set(), set()
    for r in rows[GROUP]:
        common(r, GROUP, "isco", "ISCOGroup")
        d = r.data
        code, uri = d["code"], d["conceptUri"]
        if not re.fullmatch(r"[0-9]{1,4}", code) or uri != f"http://data.europa.eu/esco/isco/C{code}" or code in group_codes or uri in group_uris:
            fail(GROUP, r.row, "invalid or duplicate ISCO code/URI")
        group_codes.add(code); group_uris.add(uri); groups.append(r)
    for r in rows[OCC]:
        common(r, OCC, "occupation", "Occupation")
        d = r.data
        if d["iscoGroup"] not in group_codes or len(d["iscoGroup"]) != 4 or not re.fullmatch(r"[0-9.]{1,32}", d["code"]):
            fail(OCC, r.row, "unknown ISCO group or invalid occupation code")
    for r in rows[SKILL]:
        common(r, SKILL, "skill", "KnowledgeSkillCompetence")
        d = r.data
        if d["skillType"] not in SKILL_TYPES or d["reuseLevel"] not in REUSE_LEVELS:
            fail(SKILL, r.row, "unexpected skill type or reuse level")
    occupations, occ_dups = canonicalize(rows[OCC], OCC)
    skills, skill_dups = canonicalize(rows[SKILL], SKILL)
    occ_map = {r.data["conceptUri"]: r for r in occupations}
    skill_map = {r.data["conceptUri"]: r for r in skills}
    aliases = []
    seen_aliases = set()
    for r in skills:
        d = r.data
        for key, kind in (("altLabels", "alternate"), ("hiddenLabels", "hidden")):
            for line in d[key].splitlines():
                label = line.strip()
                if not label:
                    continue
                identity = (d["conceptUri"], kind, label)
                if len(label) > 255 or identity in seen_aliases:
                    fail(SKILL, r.row, "duplicate or overlength normalized alias")
                seen_aliases.add(identity)
                aliases.append((*identity, r.row))
    seen, linked, essential_occupations = set(), set(), set()
    counts = Counter()
    for r in rows[LINK]:
        d = r.data
        o, s, relation = d["occupationUri"], d["skillUri"], d["relationType"]
        if o not in occ_map or s not in skill_map:
            fail(LINK, r.row, "unknown occupation or skill URI")
        if (d["occupationLabel"] != occ_map[o].data["preferredLabel"] or d["skillLabel"] != skill_map[s].data["preferredLabel"] or d["skillType"] != skill_map[s].data["skillType"]):
            fail(LINK, r.row, "relationship labels or skill type conflict with master")
        if relation not in ("essential", "optional") or (o, s) in seen:
            fail(LINK, r.row, "duplicate occupation-skill pair or unsupported relationship")
        seen.add((o, s)); linked.add(s); counts[relation] += 1
        if relation == "essential": essential_occupations.add(o)
        counts["blank_link_skill_type"] += not bool(d["skillType"])
    if essential_occupations != set(occ_map):
        raise SourceValidationError("Some canonical occupations lack essential skill relationships.")
    quality = dict(groups=len(groups), occupations=len(occupations), skills=len(skills), links=len(rows[LINK]), aliases=len(aliases),
                   essential=counts["essential"], optional=counts["optional"], unclassified_skills=sum(not r.data["skillType"] for r in skills),
                   blank_link_skill_type=counts["blank_link_skill_type"], unlinked_skills=len(skill_map.keys() - linked),
                   occupation_duplicates=len(rows[OCC])-len(occupations), skill_duplicates=len(rows[SKILL])-len(skills))
    if quality_expected is not None and quality != quality_expected:
        raise SourceValidationError(f"ESCO quality baseline mismatch: {quality}.")
    return EscoBatch(manifests, tuple(groups), occupations, skills, tuple(rows[LINK]), tuple(aliases), quality, tuple(occ_dups+skill_dups))
