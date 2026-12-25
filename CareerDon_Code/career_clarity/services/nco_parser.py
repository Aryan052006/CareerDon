"""Strict, local reference index. A code occurrence is not a reviewed occupation."""
import csv
import io
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from .onet_parser import FileManifest, SourceValidationError, manifest

VERSION = "2015"
PARSER_VERSION = "nco-code-locators-v1"
INDEX_NAME = "nco_2015_code_index.csv"
INDEX_HASH = "e716a872953fe1d660805f360df17ed6ec597f733030e128dfccf43ae6767483"
HEADERS = ("nco_code","concordance_pdf_page","index_pdf_page","description_volume","description_pdf_page")
PDFS = {
    "I": ("4543dede4ac9a8e6d7c5ea82914382c00e39755c778472e69f3186da4546d839",384),
    "II-A": ("7e90fa42f4a55d35c3031a0d29ca998aa369040410b7dd555571313800173c51",587),
    "II-B": ("d9147732f98c48c5353658f22580e495895e20f4682368035c6a7cfd252ae7f4",581),
}
SECTIONS = {"concordance":("I",45,250),"alphabetical_index":("I",251,383),
            "description_a":("II-A",13,585),"description_b":("II-B",13,579)}
EXPECTED = {"codes":3453, "all_sections":3441, "needs_review":12,"evidence":10341,
            "concordance":3447,"alphabetical_index":3444,"description_a":1645,"description_b":1805}


def pdf_name(volume):
    return f"National_Classification_of_Occupations_Vol_{volume}-2015.pdf"


@dataclass(frozen=True)
class PageEvidence:
    section: str
    volume: str
    pdf_page: int

    @property
    def printed_page(self):
        return self.pdf_page-12


@dataclass(frozen=True)
class NcoCode:
    source_row: int
    code: str
    evidence: tuple[PageEvidence,...]

    @property
    def family(self):
        return self.code[:4]

    @property
    def coverage(self):
        return "all_sections" if len(self.evidence)==3 else "needs_review"


@dataclass(frozen=True)
class NcoBatch:
    index: FileManifest
    pdfs: dict
    records: tuple[NcoCode,...]
    quality: dict


def parse_index(index_file, directory, *, expected_hash=INDEX_HASH, pdf_specs=PDFS, expected=EXPECTED):
    try:
        raw = Path(index_file).read_bytes()
        pdfs = {}
        for volume,(digest,n_pages) in pdf_specs.items():
            m=manifest(pdf_name(volume),(Path(directory)/pdf_name(volume)).read_bytes())
            if m.sha256!=digest:
                raise SourceValidationError(f"Original PDF SHA-256 mismatch: {m.file_name}")
            pdfs[volume]=(m,n_pages)
    except OSError as exc:
        raise SourceValidationError("Cannot read index or one of the three original NCO PDFs.") from exc
    m=manifest(INDEX_NAME,raw,columns=HEADERS)
    if expected_hash is not None and m.sha256!=expected_hash:
        raise SourceValidationError("Derived NCO index SHA-256 differs from audited package; do not edit it.")
    try:
        reader=csv.reader(io.StringIO(raw.decode("utf-8"),newline=""),strict=True)
        if tuple(next(reader,()))!=HEADERS:
            raise SourceValidationError("Unexpected NCO index header.")
        records=[]; previous=""; counts=Counter()
        for num, fields in enumerate(reader,2):
            if len(fields)!=5:
                raise SourceValidationError(f"Incorrect NCO index field count at row {num}.")
            code,concordance,index,volume,desc=fields
            if not re.fullmatch(r"[1-9][0-9]{3}\.[0-9]{4}",code) or code<=previous:
                raise SourceValidationError(f"NCO index invalid/duplicate/unsorted code at row {num}.")
            if bool(volume)!=bool(desc) or (volume and volume!=("II-A" if code[0] in "12345" else "II-B")):
                raise SourceValidationError(f"NCO index invalid description volume at row {num}.")
            evidence=[]
            for section,page in (("concordance",concordance),("alphabetical_index",index),
                                 ("description_a" if volume=="II-A" else "description_b",desc)):
                if not page: continue
                v,lo,hi=SECTIONS[section]
                if not re.fullmatch(r"[1-9][0-9]{0,2}",page) or not lo<=int(page)<=hi or int(page)>pdfs[v][1]:
                    raise SourceValidationError(f"NCO index invalid page at row {num}.")
                evidence.append(PageEvidence(section,v,int(page))); counts[section]+=1
            if not evidence:
                raise SourceValidationError(f"NCO code without source evidence at row {num}.")
            records.append(NcoCode(num,code,tuple(evidence))); previous=code
    except (UnicodeError,csv.Error) as exc:
        raise SourceValidationError("Invalid UTF-8 or CSV syntax in NCO index.") from exc
    quality={"codes":len(records),"all_sections":sum(r.coverage=="all_sections" for r in records),
             "needs_review":sum(r.coverage=="needs_review" for r in records),
             "evidence":sum(counts.values()),**{k:counts[k] for k in SECTIONS}}
    if expected is not None and quality!=expected:
        raise SourceValidationError(f"NCO index differs from audited baseline: {quality}")
    return NcoBatch(manifest(INDEX_NAME,raw,row_count=len(records),columns=HEADERS),pdfs,tuple(records),quality)
