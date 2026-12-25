import csv
import tempfile
import unittest
from pathlib import Path
from .services.crosswalk_parser import HEADERS, METADATA, parse_crosswalk, resolve_crosswalk
from .services.onet_parser import SourceValidationError
from .tests_esco_parser import O

CODE = "15-2051.00"
OTHER = "11-1011.00"
GROUP = "http://data.europa.eu/esco/isco/C0123"
MISSING = "http://data.europa.eu/esco/occupation/00000000-0000-0000-0000-000000000004"
EXTRA = "http://data.europa.eu/esco/occupation/00000000-0000-0000-0000-000000000005"


def row(code, target, relation):
    return [code, "Historical occupation", "Historical description", target,
            "Historical target", "Historical target description", relation]


class CrosswalkFixture:
    def __init__(self, directory):
        self.path = Path(directory) / "crosswalk.csv"
        self.rows = [row(CODE, O, "exactMatch"), row(CODE, MISSING, "closeMatch"),
                     row(CODE, GROUP, "exactISCO"), row(OTHER, O, "broadMatch")]
        self.metadata = dict(METADATA)
        self.header = HEADERS

    def parse(self):
        with self.path.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerows([key, value, "", "", "", "", ""] for key, value in self.metadata.items())
            w.writerows([[""]*7]*2)
            w.writerow(self.header)
            w.writerows(self.rows)
        return parse_crosswalk(self.path, expected_count=len(self.rows), expected_hash=None)


class CrosswalkParserTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.fixture = CrosswalkFixture(folder.name)

    def resolve(self, targets=(O,)):
        return resolve_crosswalk(self.fixture.parse(), {CODE, OTHER}, targets, {GROUP}, {CODE}, enforce=False)

    def test_preserves_provenance_and_relations(self):
        b = self.fixture.parse()
        self.assertEqual(b.records[0].row, 18)
        self.assertEqual(b.records[0].onet_title, "Historical occupation")
        self.assertEqual(b.records[2].target_kind, "group")
        self.assertEqual(b.file.row_count, 4)
        d, q = self.resolve()
        self.assertEqual([r.mapping_status for r in d], ["unique_exact", "unresolved", "isco_group", "non_exact"])
        self.assertEqual((q["valid_pairs"], q["invalid_pairs"], q["rankable_unique_exact"]), (3, 1, 1))

    def test_ambiguity(self):
        self.fixture.rows.append(row(CODE, EXTRA, "exactMatch"))
        d, q = self.resolve((O, EXTRA))
        self.assertEqual(d[0].mapping_status, "ambiguous_exact")
        self.assertEqual(q["rankable_ambiguous_exact"], 1)
        self.assertEqual(q["rankable_unique_exact"], 0)

    def test_missing_second_exact_still_ambiguous(self):
        self.fixture.rows.append(row(CODE, EXTRA, "exactMatch"))
        d, q = self.resolve()
        self.assertEqual(d[0].mapping_status, "ambiguous_exact")
        self.assertFalse(d[-1].validity)
        self.assertEqual(q["rankable_ambiguous_exact"], 1)

    def test_duplicate_pair_rejected(self):
        self.fixture.rows.append(row(CODE, O, "closeMatch"))
        with self.assertRaisesRegex(SourceValidationError, "duplicate"):
            self.fixture.parse()

    def test_wrong_relation_or_uri_type_rejected(self):
        self.fixture.rows[2][-1] = "exactMatch"
        with self.assertRaisesRegex(SourceValidationError, "invalid code, URI or relation"):
            self.fixture.parse()

    def test_metadata_version_rejected(self):
        self.fixture.metadata["Classification 2 Version"] = "v1.2.1"
        with self.assertRaisesRegex(SourceValidationError, "metadata or header"):
            self.fixture.parse()

    def test_source_hash_and_count_rejected(self):
        self.fixture.parse()
        with self.assertRaisesRegex(SourceValidationError, "SHA-256"):
            parse_crosswalk(self.fixture.path, expected_count=4, expected_hash="0"*64)
        with self.assertRaisesRegex(SourceValidationError, "Expected 3"):
            parse_crosswalk(self.fixture.path, expected_count=3, expected_hash=None)

    def test_missing_onet_endpoint(self):
        self.fixture.rows.append(row("99-9999.99", EXTRA, "broadMatch"))
        d, q = self.resolve()
        self.assertEqual(d[-1].reason, "missing_onet_code;missing_current_target_uri")
        self.assertFalse(d[-1].validity)
        self.assertEqual(q["invalid_pairs"], 2)

    def test_no_exact_is_not_fabricated(self):
        self.fixture.rows[0][-1] = "narrowMatch"
        _, q = self.resolve()
        self.assertEqual(q["rankable_no_exact"], 1)
        self.assertEqual(q["rankable_unique_exact"], 0)
