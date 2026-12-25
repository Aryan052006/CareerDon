"""Pure Python parsing for the O*NET occupation master; no database writes."""
import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path

PARSER_VERSION = "onet-occupation-master-v1"
EXPECTED_COLUMNS = ("O*NET-SOC Code", "Title", "Description")
CODE_PATTERN = re.compile(r"[0-9]{2}-[0-9]{4}\.[0-9]{2}")
VERSION_PATTERN = re.compile(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?")


class SourceValidationError(ValueError):
    pass


@dataclass(frozen=True)
class FileManifest:
    file_name: str
    sha256: str
    size: int
    row_count: int | None = None
    columns: tuple[str, ...] = ()

    @property
    def schema_fingerprint(self):
        if not self.columns:
            return ""
        return hashlib.sha256(json.dumps(self.columns, ensure_ascii=False,
                                          separators=(",", ":")).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class OccupationRecord:
    code: str
    title: str
    description: str
    row: int


@dataclass(frozen=True)
class ParsedBatch:
    version: str
    occupation_file: FileManifest
    readme_file: FileManifest
    records: tuple[OccupationRecord, ...]


def read_bytes(directory, filename):
    try:
        return (directory / filename).read_bytes()
    except OSError as exc:
        raise SourceValidationError(f"Cannot read {filename}. Check the source directory.") from exc


def manifest(filename, data, **kwargs):
    return FileManifest(filename, hashlib.sha256(data).hexdigest(), len(data), **kwargs)


def parse_occupations(directory, version, expected_count):
    directory = Path(directory)
    if not VERSION_PATTERN.fullmatch(version):
        raise SourceValidationError("Provide the version printed in the official source README.")
    if expected_count < 1:
        raise SourceValidationError("Expected count must be positive.")
    # Capture the exact bytes once; hashes are for the same bytes parsed below.
    readme = read_bytes(directory, "Read Me.txt")
    try:
        readme_text = readme.decode("utf-8-sig")
    except UnicodeDecodeError:
        readme_text = readme.decode("cp1252", errors="replace")
    if not re.search(r"(?<![\d.])" + re.escape(version) + r"(?![\d.])", readme_text):
        raise SourceValidationError("Version not found in Read Me.txt; inspect the official source version.")
    raw = read_bytes(directory, "occupation_data.csv")
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, None)
        if tuple(header or ()) != EXPECTED_COLUMNS:
            raise SourceValidationError("Unexpected occupation_data.csv header; review schema.")
        records = []
        seen = set()
        for row_number, row in enumerate(reader, start=2):
            if len(row) != len(EXPECTED_COLUMNS):
                raise SourceValidationError(f"Record {row_number}: incorrect number of columns.")
            code, title, description = row
            if not CODE_PATTERN.fullmatch(code):
                raise SourceValidationError(f"Record {row_number}: malformed O*NET-SOC code.")
            if not title.strip() or not description.strip() or any("\0" in field for field in row):
                raise SourceValidationError(f"Record {row_number}: missing or invalid text.")
            if code in seen:
                raise SourceValidationError(f"Record {row_number}: duplicate occupation code.")
            seen.add(code)
            records.append(OccupationRecord(code, title, description, row_number))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise SourceValidationError("Invalid UTF-8 or malformed CSV.") from exc
    if len(records) != expected_count:
        raise SourceValidationError(
            f"Expected {expected_count} occupation records, found {len(records)}. "
            "Investigate the source file/version before loading."
        )
    return ParsedBatch(
        version=version,
        occupation_file=manifest("occupation_data.csv", raw, row_count=len(records),
                                 columns=EXPECTED_COLUMNS),
        readme_file=manifest("Read Me.txt", readme),
        records=tuple(records),
    )
