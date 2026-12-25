"""Pure Python reference parser; reads only the four explicitly selected files."""
import csv
import io
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .onet_parser import FileManifest, ParsedBatch, SourceValidationError, manifest, parse_occupations, read_bytes

REFERENCE_PARSER_VERSION = "onet-references-v1"
ELEMENT_COLUMNS = ("Element ID", "Element Name", "Description")
SCALE_COLUMNS = ("Scale ID", "Scale Name", "Minimum", "Maximum")
KNOWN_RANGES = {"OI": (Decimal("1"), Decimal("7")), "IM": (Decimal("1"), Decimal("5")),
                "LV": (Decimal("0"), Decimal("7"))}
RIASEC_ELEMENTS = {"1.B.1.a": "Realistic", "1.B.1.b": "Investigative",
                   "1.B.1.c": "Artistic", "1.B.1.d": "Social",
                   "1.B.1.e": "Enterprising", "1.B.1.f": "Conventional"}


@dataclass(frozen=True)
class ElementRecord:
    element_id: str
    label: str
    description: str
    row: int


@dataclass(frozen=True)
class ScaleRecord:
    scale_id: str
    label: str
    minimum: Decimal
    maximum: Decimal
    row: int


@dataclass(frozen=True)
class ReferenceBatch:
    master: ParsedBatch
    element_file: FileManifest
    scale_file: FileManifest
    elements: tuple[ElementRecord, ...]
    scales: tuple[ScaleRecord, ...]


def read_rows(directory, filename, columns, expected_count):
    raw = read_bytes(directory, filename)
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        if tuple(next(reader, None) or ()) != columns:
            raise SourceValidationError(f"{filename}: unexpected header.")
        rows = []
        for number, row in enumerate(reader, 2):
            if len(row) != len(columns) or any("\0" in value for value in row):
                raise SourceValidationError(f"{filename}: invalid record {number}.")
            rows.append((number, row))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise SourceValidationError(f"{filename}: invalid UTF-8 or CSV.") from exc
    if expected_count < 1 or len(rows) != expected_count:
        raise SourceValidationError(f"{filename}: expected {expected_count} rows; found {len(rows)}.")
    return rows, manifest(filename, raw, row_count=len(rows), columns=columns)


def check_identity(code, label, max_length, seen, filename, row):
    if (not code or len(code) > max_length or any(c.isspace() or not c.isprintable() for c in code)
            or not label.strip()):
        raise SourceValidationError(f"{filename}: invalid key or blank label at record {row}.")
    if code in seen:
        raise SourceValidationError(f"{filename}: duplicate identifier at record {row}.")
    seen.add(code)


def parse_decimal(raw, row):
    try:
        value = Decimal(raw)
        if not value.is_finite() or abs(value) >= Decimal("1000000000000"):
            raise InvalidOperation
        if value != value.quantize(Decimal("0.000001")):
            raise InvalidOperation
        return value
    except (InvalidOperation, ValueError) as exc:
        raise SourceValidationError(f"scales_reference.csv: invalid or unsupported decimal at record {row}.") from exc


def parse_references(directory, version, expected_occupations, expected_elements, expected_scales):
    directory = Path(directory)
    master = parse_occupations(directory, version, expected_occupations)
    element_rows, element_file = read_rows(directory, "content_model_reference.csv",
                                           ELEMENT_COLUMNS, expected_elements)
    scale_rows, scale_file = read_rows(directory, "scales_reference.csv",
                                       SCALE_COLUMNS, expected_scales)
    seen = set()
    elements = []
    for row, (code, label, description) in element_rows:
        check_identity(code, label, 128, seen, element_file.file_name, row)
        elements.append(ElementRecord(code, label, description, row))
    seen = set()
    scales = []
    for row, (code, label, minimum, maximum) in scale_rows:
        check_identity(code, label, 32, seen, scale_file.file_name, row)
        low, high = parse_decimal(minimum, row), parse_decimal(maximum, row)
        if low > high:
            raise SourceValidationError(f"scales_reference.csv: minimum exceeds maximum at record {row}.")
        scales.append(ScaleRecord(code, label, low, high, row))

    element_labels = {r.element_id: r.label for r in elements}
    for code, name in RIASEC_ELEMENTS.items():
        if element_labels.get(code) != name:
            raise SourceValidationError(f"Missing or conflicting RIASEC element {code}; review the source.")
    ranges = {r.scale_id: (r.minimum, r.maximum) for r in scales}
    for code, expected in KNOWN_RANGES.items():
        if ranges.get(code) != expected:
            raise SourceValidationError(f"Missing or conflicting expected range for scale {code}.")
    if "IH" not in ranges:
        raise SourceValidationError("Missing IH scale; required for occupational interest high points.")
    return ReferenceBatch(master, element_file, scale_file, tuple(elements), tuple(scales))
