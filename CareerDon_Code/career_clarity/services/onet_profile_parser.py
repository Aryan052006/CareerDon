"""Stage 2C/D strict, pure Python parsing of OI, IH and Job Zone data."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re

from .onet_parser import FileManifest, SourceValidationError
from .onet_reference_parser import ReferenceBatch, parse_references, read_rows

PROFILE_PARSER_VERSION = "onet-interest-job-zones-v1"
DIMENSION_BY_ELEMENT = dict(zip(("1.B.1." + c for c in "abcdef"), "RIASEC"))
ORDINAL_BY_ELEMENT = dict(zip(("1.B.1." + c for c in "ghi"), (1, 2, 3)))
INTEREST_COLUMNS = ("O*NET-SOC Code", "Title", "Element ID", "Element Name",
                    "Scale ID", "Scale Name", "Data Value", "Date", "Domain Source")
ZONE_COLUMNS = ("O*NET-SOC Code", "Title", "Job Zone", "Date", "Domain Source")
ZONE_REFERENCE_COLUMNS = ("Job Zone", "Name", "Experience", "Education", "Job Training", "Examples", "SVP Range")
MONTH_PATTERN = re.compile(r"(0?[1-9]|1[0-2])/[0-9]{4}")
ZONES = {2, 3, 4, 5}


@dataclass(frozen=True)
class InterestRow:
    code: str
    element: str
    scale: str
    value: Decimal
    date: str
    domain: str
    row: int


@dataclass(frozen=True)
class ZoneDefinition:
    zone: int
    name: str
    experience: str
    education: str
    job_training: str
    examples: str
    svp_range: str
    row: int


@dataclass(frozen=True)
class ZoneRow:
    code: str
    zone: int
    date: str
    domain: str
    row: int


@dataclass(frozen=True)
class ProfileBatch:
    references: ReferenceBatch
    interests_file: FileManifest
    zone_reference_file: FileManifest
    job_zones_file: FileManifest
    oi: tuple[InterestRow, ...]
    ih: tuple[InterestRow, ...]
    zone_definitions: tuple[ZoneDefinition, ...]
    zone_rows: tuple[ZoneRow, ...]
    complete_profiles: int
    flat_profiles: int


def validate_metadata(date, domain, filename, row):
    if not MONTH_PATTERN.fullmatch(date) or not domain.strip():
        raise SourceValidationError(f"{filename}: missing or invalid date/source at record {row}.")


def validate_occupation(code, title, occupations, filename, row):
    if code not in occupations or occupations[code] != title:
        raise SourceValidationError(f"{filename}: unknown occupation or conflicting title at record {row}.")


def rating(raw, row):
    try:
        value = Decimal(raw)
        if not value.is_finite() or abs(value) > Decimal("100") or value != value.quantize(Decimal("0.01")):
            raise InvalidOperation
        return value
    except (InvalidOperation, ValueError) as exc:
        raise SourceValidationError(f"career_interest_types.csv: invalid rating at record {row}.") from exc


def parse_profiles(directory, version="31.1", expected_occupations=1016,
                   expected_elements=3006, expected_scales=33, expected_profiles=923):
    # This stage's exact four-zone and complete-profile acceptance rules are for 31.1.
    if version != "31.1":
        raise SourceValidationError("Stage 2C/D supports reviewed O*NET version 31.1 only.")
    directory = Path(directory)
    references = parse_references(directory, version, expected_occupations, expected_elements, expected_scales)
    occupations = {row.code: row.title for row in references.master.records}
    elements = {row.element_id: row.label for row in references.elements}
    scales = {row.scale_id: row for row in references.scales}
    interest_rows, interest_file = read_rows(directory, "career_interest_types.csv", INTEREST_COLUMNS, 9 * expected_profiles)
    zone_def_rows, zone_def_file = read_rows(directory, "job_zone_reference.csv", ZONE_REFERENCE_COLUMNS, 4)
    zone_rows, zone_file = read_rows(directory, "job_zones.csv", ZONE_COLUMNS, expected_profiles)
    oi, ih = [], []
    oi_by_occ, ih_by_occ = defaultdict(dict), defaultdict(dict)
    for row, (code, title, element, element_label, scale, scale_label, raw, date, domain) in interest_rows:
        validate_occupation(code, title, occupations, interest_file.file_name, row)
        validate_metadata(date, domain, interest_file.file_name, row)
        if (elements.get(element) != element_label or element not in elements or scale not in scales
                or scales[scale].label != scale_label):
            raise SourceValidationError(f"career_interest_types.csv: unknown/conflicting element or scale at record {row}.")
        value = rating(raw, row)
        if not scales[scale].minimum <= value <= scales[scale].maximum:
            raise SourceValidationError(f"career_interest_types.csv: outside source scale at record {row}.")
        record = InterestRow(code, element, scale, value, date, domain, row)
        if scale == "OI" and element in DIMENSION_BY_ELEMENT and 1 <= value <= 7:
            key, bucket, target = DIMENSION_BY_ELEMENT[element], oi_by_occ[code], oi
        elif (scale == "IH" and element in ORDINAL_BY_ELEMENT and 0 <= value <= 6
              and value == value.to_integral_value()):
            key, bucket, target = ORDINAL_BY_ELEMENT[element], ih_by_occ[code], ih
        else:
            raise SourceValidationError(f"career_interest_types.csv: invalid OI/IH type, element or value at record {row}.")
        if key in bucket:
            raise SourceValidationError(f"career_interest_types.csv: duplicate interest identity at record {row}.")
        bucket[key] = value
        target.append(record)
    codes = set(oi_by_occ)
    if (len(codes) != expected_profiles or set(ih_by_occ) != codes
            or any(set(row) != set("RIASEC") for row in oi_by_occ.values())
            or any(set(row) != {1, 2, 3} for row in ih_by_occ.values())):
        raise SourceValidationError("Interest coverage mismatch: expected six OI and three IH ratings per rated occupation.")
    flat = sum(len(set(row.values())) == 1 for row in oi_by_occ.values())

    zone_definitions = []
    zone_keys = set()
    for row, (zone, name, experience, education, training, examples, svp) in zone_def_rows:
        if zone not in {"2", "3", "4", "5"} or int(zone) in zone_keys:
            raise SourceValidationError(f"job_zone_reference.csv: invalid or duplicate zone at record {row}.")
        if not all(value.strip() for value in (name, experience, education, training, examples, svp)):
            raise SourceValidationError(f"job_zone_reference.csv: blank description field at record {row}.")
        zone_keys.add(int(zone))
        zone_definitions.append(ZoneDefinition(int(zone), name, experience, education, training, examples, svp, row))
    if zone_keys != ZONES:
        raise SourceValidationError("Expected exactly the four O*NET 31.1 Job Zone IDs 2, 3, 4, 5.")
    assigned = set()
    jobs = []
    for row, (code, title, zone, date, domain) in zone_rows:
        validate_occupation(code, title, occupations, zone_file.file_name, row)
        validate_metadata(date, domain, zone_file.file_name, row)
        if zone not in {"2", "3", "4", "5"} or int(zone) not in zone_keys or code in assigned:
            raise SourceValidationError(f"job_zones.csv: unknown zone or duplicate occupation at record {row}.")
        assigned.add(code)
        jobs.append(ZoneRow(code, int(zone), date, domain, row))
    if assigned != codes:
        raise SourceValidationError("Job Zone coverage does not match the audited interest-profile population.")
    return ProfileBatch(references, interest_file, zone_def_file, zone_file,
                        tuple(oi), tuple(ih), tuple(zone_definitions), tuple(jobs), len(codes), flat)
