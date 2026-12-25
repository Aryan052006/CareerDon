"""Validated, lossless occupational attributes, O*NET 31.1."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .onet_parser import FileManifest, SourceValidationError
from .onet_reference_parser import read_rows
from .onet_profile_parser import ProfileBatch, parse_profiles, validate_occupation, validate_metadata, MONTH_PATTERN

ATTRIBUTE_PARSER_VERSION = "onet-attributes-v2"
RATING_KINDS = ("essential_skills", "transferable_skills", "abilities", "knowledge")
CATEGORY_KINDS = ("education", "training_and_experience")
CATEGORY_SCALES = {"education": {"RL", "RQ"}, "training_and_experience": {"RW", "PT", "OJ"}}
COUNTS = {
    "education_categories.csv": 24, "training_and_experience_categories.csv": 29,
    "level_scale_anchors.csv": 483, "essential_skills.csv": 18200,
    "transferable_skills.csv": 45500, "abilities.csv": 94640, "knowledge.csv": 60060,
    "education.csv": 11495, "training_and_experience.csv": 26812,
    "software_skills.csv": 31821, "occupation_level_metadata.csv": 32280,
}
PREFIX = ("O*NET-SOC Code", "Title", "Element ID", "Element Name", "Scale ID", "Scale Name")
STATS = ("Data Value", "N", "Standard Error", "Lower CI Bound", "Upper CI Bound", "Recommend Suppress")
RATING_COLUMNS = PREFIX + STATS + ("Not Relevant", "Date", "Domain Source")
CATEGORY_RATING_COLUMNS = PREFIX + ("Category",) + STATS + ("Date", "Domain Source")
LOOKUP_PREFIX = ("Element ID", "Element Name", "Scale ID", "Scale Name")
CATEGORY_COLUMNS = LOOKUP_PREFIX + ("Category", "Category Description")
ANCHOR_COLUMNS = LOOKUP_PREFIX + ("Anchor Value", "Anchor Description")
SOFTWARE_COLUMNS = ("O*NET-SOC Code", "Title", "Workplace Example", "Element ID", "Element Name", "Hot Technology", "In Demand")
METADATA_COLUMNS = ("O*NET-SOC Code", "Title", "Item", "Response", "N", "Percent", "Date")
RATING_FIELDS = ("occupation_id", "element_id", "scale_id", "rating_kind", "value", "sample_size",
                 "standard_error", "lower_ci", "upper_ci", "recommend_suppress", "raw_date", "domain_source")
CAT_FIELDS = ("element_id", "scale_id", "rating_kind", "category_code", "description")
ANCHOR_FIELDS = ("element_id", "scale_id", "anchor_value", "description")
SOFTWARE_FIELDS = ("occupation_id", "element_id", "workplace_example", "hot_technology", "in_demand")
SURVEY_FIELDS = ("occupation_id", "item", "response", "sample_size", "percent", "raw_date")


@dataclass(frozen=True, slots=True)
class ParsedFile:
    family: str
    manifest: FileManifest
    fields: tuple[str, ...]
    rows: tuple[tuple, ...]
    quality: dict


@dataclass(frozen=True)
class AttributeBatch:
    profiles: ProfileBatch
    files: tuple[ParsedFile, ...]


def fail(filename, row, reason):
    raise SourceValidationError(f"{filename}: {reason} at logical record {row}.")


def decimal_value(raw, filename, row, places, optional=False, nonnegative=False):
    if raw == "" and optional:
        return None
    try:
        value = Decimal(raw)
        if (not value.is_finite() or abs(value) >= Decimal("1000000")
                or value != value.quantize(Decimal(1).scaleb(-places))
                or (nonnegative and value < 0)):
            raise InvalidOperation
        return value
    except (InvalidOperation, ValueError):
        fail(filename, row, "invalid numeric value or precision")


def integer(raw, filename, row, optional=False, max_value=2147483647):
    if raw == "" and optional:
        return None
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 10:
        fail(filename, row, "invalid integer")
    value = int(raw)
    if value > max_value:
        fail(filename, row, "integer exceeds storage range")
    return value


def flag(raw, filename, row):
    if raw not in ("", "Y", "N"):
        fail(filename, row, "invalid Y/N flag")
    return {"": None, "Y": True, "N": False}[raw]


def parse_stats(raw, filename, row, scale):
    value, n, se, lo, hi, suppress = raw
    value = decimal_value(value, filename, row, 2)
    if not scale.minimum <= value <= scale.maximum:
        fail(filename, row, "rating outside registered scale")
    n = integer(n, filename, row, optional=True)
    se = decimal_value(se, filename, row, 4, optional=True, nonnegative=True)
    lo = decimal_value(lo, filename, row, 4, optional=True)
    hi = decimal_value(hi, filename, row, 4, optional=True)
    if lo is not None and hi is not None and lo > hi:
        fail(filename, row, "inverted confidence bounds")
    return value, n, se, lo, hi, flag(suppress, filename, row)


def parse_attributes(directory, profiles=None, counts=None):
    directory = Path(directory)
    profiles = profiles or parse_profiles(directory)
    counts = COUNTS if counts is None else counts
    if set(counts) != set(COUNTS):
        raise SourceValidationError("All eleven expected source files must be provided.")
    references = profiles.references
    occupations = {r.code: r.title for r in references.master.records}
    elements = {r.element_id: r.label for r in references.elements}
    scales = {r.scale_id: r for r in references.scales}
    categories = set()
    parsed = []

    def ref_check(element, element_name, scale, scale_name, filename, row):
        if (element not in elements or elements[element] != element_name or scale not in scales
                or scales[scale].label != scale_name):
            fail(filename, row, "unknown or conflicting lookup")
        return scales[scale]

    def unique(seen, key, filename, row):
        if key in seen:
            fail(filename, row, "duplicate natural identity")
        seen.add(key)

    for filename in COUNTS:
        expected = counts[filename]
        kind = filename.removesuffix(".csv")
        seen = set()
        result = []
        quality = {}
        if kind.endswith("_categories"):
            kind = kind.removesuffix("_categories")
            rows, meta = read_rows(directory, filename, CATEGORY_COLUMNS, expected)
            family, fields = "category", CAT_FIELDS
            for row, (e, en, s, sn, raw, desc) in rows:
                ref_check(e, en, s, sn, filename, row)
                if s not in CATEGORY_SCALES[kind] or not desc.strip():
                    fail(filename, row, "invalid category scale or description")
                category = integer(raw, filename, row, max_value=32767)
                key = (e, s, kind, category)
                unique(seen, key, filename, row)
                categories.add(key)
                result.append(key + (desc, row))
        elif kind == "level_scale_anchors":
            rows, meta = read_rows(directory, filename, ANCHOR_COLUMNS, expected)
            family, fields = "anchor", ANCHOR_FIELDS
            for row, (e, en, s, sn, raw, desc) in rows:
                scale = ref_check(e, en, s, sn, filename, row)
                value = integer(raw, filename, row, max_value=7)
                if s != "LV" or not scale.minimum <= value <= scale.maximum or not desc.strip():
                    fail(filename, row, "invalid level anchor")
                key = (e, s, value)
                unique(seen, key, filename, row)
                result.append(key + (desc, row))
        elif kind in RATING_KINDS or kind in CATEGORY_KINDS:
            is_category = kind in CATEGORY_KINDS
            rows, meta = read_rows(directory, filename, CATEGORY_RATING_COLUMNS if is_category else RATING_COLUMNS, expected)
            family = "category_rating" if is_category else "rating"
            fields = RATING_FIELDS + (("category_id",) if is_category else ("not_relevant",))
            covered = set()
            suppress_count = irrelevant_count = unknown_flags = missing_categories = 0
            for row, values in rows:
                code, title, e, en, s, sn = values[:6]
                validate_occupation(code, title, occupations, filename, row)
                scale = ref_check(e, en, s, sn, filename, row)
                if is_category:
                    scalar_element = {
                        "education": "2.D.4.a",
                        "training_and_experience": "3.A.4.a"
                    }[kind]

                    if s == "IM":
                        if e != scalar_element or values[6] != "":
                            fail(
                                filename,
                                row,
                                "invalid certification/apprenticeship importance rating"
                            )
                    elif s not in CATEGORY_SCALES[kind]:
                        fail(filename, row, "unexpected rating scale")

                elif s not in {"IM", "LV"}:
                    fail(filename, row, "unexpected rating scale")
                date, domain = values[-2:]
                validate_metadata(date, domain, filename, row)
                offset = 7 if is_category else 6
                stats = parse_stats(values[offset:offset+6], filename, row, scale)
                suppress_count += stats[-1] is True
                if is_category:
                    category_code = integer(values[6], filename, row, optional=True, max_value=32767)
                    extra = None if category_code is None else (e, s, kind, category_code)
                    if extra is not None and extra not in categories:
                        fail(filename, row, "category has no matching element/scale definition")
                    if not 0 <= stats[0] <= 100:
                        fail(filename, row, "category percentage outside 0-100")
                    missing_categories += extra is None
                    key = (code, e, s, kind, category_code)
                else:
                    extra = flag(values[12], filename, row)
                    irrelevant_count += extra is True
                    unknown_flags += extra is None
                    key = (code, e, s, kind)
                unique(seen, key, filename, row)
                covered.add(code)
                result.append((code, e, s, kind, *stats, date, domain, extra, row))
            quality = dict(occupations=len(covered), recommend_suppress_true=suppress_count)
            if is_category:
                quality["unassigned_categories"] = missing_categories
            else:
                quality.update(not_relevant_true=irrelevant_count, not_relevant_unknown=unknown_flags)
        elif kind == "software_skills":
            rows, meta = read_rows(directory, filename, SOFTWARE_COLUMNS, expected)
            family, fields = "software", SOFTWARE_FIELDS
            for row, (code, title, example, e, en, hot, demand) in rows:
                validate_occupation(code, title, occupations, filename, row)
                if e not in elements or elements[e] != en or not example.strip() or len(example) > 200:
                    fail(filename, row, "invalid software example or element")
                key = (code, e, example)
                unique(seen, key, filename, row)
                result.append(key + (flag(hot, filename, row), flag(demand, filename, row), row))
        elif kind == "occupation_level_metadata":
            rows, meta = read_rows(directory, filename, METADATA_COLUMNS, expected)
            family, fields = "survey", SURVEY_FIELDS
            for row, (code, title, item, response, n, percent, date) in rows:
                validate_occupation(code, title, occupations, filename, row)
                if not item.strip() or not MONTH_PATTERN.fullmatch(date):
                    fail(filename, row, "invalid survey item or date")
                n = integer(n, filename, row, optional=True)
                percent = decimal_value(percent, filename, row, 1, optional=True)
                if percent is not None and not 0 <= percent <= 100:
                    fail(filename, row, "percent outside 0-100")
                key = (code, item, response, n, percent, date)
                unique(seen, key, filename, row)
                result.append(key + (row,))
        else:
            raise SourceValidationError(f"Unsupported source file: {filename}")
        parsed.append(ParsedFile(family, meta, fields + ("source_row",), tuple(result), quality))
        del rows
    return AttributeBatch(profiles, tuple(parsed))
