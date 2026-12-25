import csv
import hashlib
import tempfile
import unittest
from pathlib import Path
from .services.nco_parser import HEADERS,PDFS,pdf_name,parse_index
from .services.onet_parser import SourceValidationError


class NcoFixture:
    def __init__(self,directory):
        self.directory=Path(directory)
        self.index=self.directory/"index.csv"
        self.specs={}
        for v,(_,pages) in PDFS.items():
            b=("Synthetic test bytes "+v).encode()
            (self.directory/pdf_name(v)).write_bytes(b)
            self.specs[v]=(hashlib.sha256(b).hexdigest(),pages)
        self.rows=[["2511.0105","83","255","II-A","233"],
                   ["2511.9900","83","367","",""],
                   ["8190.0100","","","II-B","500"]]

    def parse(self):
        with self.index.open("w",encoding="utf-8",newline="") as f:
            w=csv.writer(f);w.writerow(HEADERS);w.writerows(self.rows)
        return parse_index(self.index,self.directory,expected_hash=None,pdf_specs=self.specs,expected=None)


class NcoParserTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.fixture=NcoFixture(temp.name)

    def test_quality_and_printed_pages(self):
        b=self.fixture.parse()
        self.assertEqual((b.quality["codes"],b.quality["all_sections"],b.quality["needs_review"],b.quality["evidence"]),(3,1,2,6))
        self.assertEqual(b.records[0].family,"2511")
        self.assertEqual(b.records[0].evidence[0].printed_page,71)
        self.assertEqual(b.records[0].coverage,"all_sections")

    def test_wrong_pdf_rejected(self):
        (self.fixture.directory/pdf_name("I")).write_bytes(b"changed")
        with self.assertRaisesRegex(SourceValidationError,"PDF SHA-256"):
            self.fixture.parse()

    def test_wrong_index_hash_rejected(self):
        self.fixture.parse()
        with self.assertRaisesRegex(SourceValidationError,"index SHA-256"):
            parse_index(self.fixture.index,self.fixture.directory,expected_hash="0"*64,pdf_specs=self.fixture.specs,expected=None)

    def test_duplicate_code_rejected(self):
        self.fixture.rows.insert(1,self.fixture.rows[0].copy())
        with self.assertRaisesRegex(SourceValidationError,"duplicate"):
            self.fixture.parse()

    def test_invalid_section_page_rejected(self):
        self.fixture.rows[0][1]="251"
        with self.assertRaisesRegex(SourceValidationError,"invalid page"):
            self.fixture.parse()

    def test_wrong_description_volume_rejected(self):
        self.fixture.rows[0][3]="II-B"
        with self.assertRaisesRegex(SourceValidationError,"description volume"):
            self.fixture.parse()

    def test_no_source_evidence_rejected(self):
        self.fixture.rows[1]=["2511.9900","","","",""]
        with self.assertRaisesRegex(SourceValidationError,"without source evidence"):
            self.fixture.parse()
