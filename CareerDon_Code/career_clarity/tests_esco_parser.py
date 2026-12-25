import csv
import tempfile
import unittest
import zipfile
from pathlib import Path
from .services.esco_parser import (HEADERS, GROUP, OCC, SKILL, LINK, DICT, parse_esco)
from .services.onet_parser import SourceValidationError

O = "http://data.europa.eu/esco/occupation/00000000-0000-0000-0000-000000000001"
S = "http://data.europa.eu/esco/skill/00000000-0000-0000-0000-000000000002"
U = "http://data.europa.eu/esco/skill/00000000-0000-0000-0000-000000000003"
OLD = "2025-01-01T00:00:00Z"
NEW = "2025-11-01T00:00:00.123Z"


class EscoFixture:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.rows = {
            GROUP: [["ISCOGroup", "http://data.europa.eu/esco/isco/C0123", "0123", "Group", "released", "", "scheme", "Group description"]],
            OCC: [["Occupation", O, "0123", "Synthetic occupation", "alias", "", "released", date, "unregulated", "", "", "scheme", "Occupation description", "0123.1", ""] for date in (NEW, OLD)],
            SKILL: [["KnowledgeSkillCompetence", S, "knowledge", "cross-sector", "Synthetic skill", "alias one\nalias two", "hidden", "released", date, "", "", "scheme", "Skill description"] for date in (OLD, NEW)] +
                   [["KnowledgeSkillCompetence", U, "", "", "Unclassified skill", "", "", "released", NEW, "", "", "scheme", "Unlinked skill description"]],
            LINK: [[O, "Synthetic occupation", "essential", "knowledge", S, "Synthetic skill"]],
            DICT: [["skills", "conceptUri", "", "Concept identity"]],
        }
        self.write()

    def write(self):
        for name, rows in self.rows.items():
            with (self.directory / name).open("w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f); writer.writerow(HEADERS[name]); writer.writerows(rows)

    def parse(self):
        return parse_esco(self.directory, expected={k: len(v) for k,v in self.rows.items()})


class EscoParserTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.fixture = EscoFixture(folder.name)

    def test_newest_uri_wins_regardless_of_order(self):
        batch = self.fixture.parse()
        self.assertEqual(batch.occupations[0].data["modifiedDate"], NEW)
        self.assertEqual(batch.skills[0].data["modifiedDate"], NEW)
        self.assertEqual((batch.occupations[0].row, batch.skills[0].row), (2, 3))
        self.assertEqual(len(batch.duplicates), 2)

    def test_aliases_and_unclassified_are_preserved(self):
        batch = self.fixture.parse()
        self.assertEqual(batch.quality["aliases"], 3)
        self.assertEqual(batch.quality["unclassified_skills"], 1)
        self.assertEqual(batch.quality["unlinked_skills"], 1)
        self.assertEqual(batch.groups[0].data["code"], "0123")

    def test_conflicting_duplicate_rejected(self):
        self.fixture.rows[OCC][1][12] = "Different description"; self.fixture.write()
        with self.assertRaisesRegex(SourceValidationError, "conflicting duplicate"):
            self.fixture.parse()

    def test_tied_timestamp_rejected(self):
        self.fixture.rows[SKILL][0][8] = NEW; self.fixture.write()
        with self.assertRaisesRegex(SourceValidationError, "identical modification time"):
            self.fixture.parse()

    def test_orphan_endpoint_rejected(self):
        self.fixture.rows[LINK][0][4] = "not a skill"; self.fixture.write()
        with self.assertRaisesRegex(SourceValidationError, "unknown occupation or skill"):
            self.fixture.parse()

    def test_duplicate_link_rejected(self):
        self.fixture.rows[LINK].append(self.fixture.rows[LINK][0].copy()); self.fixture.write()
        with self.assertRaisesRegex(SourceValidationError, "duplicate occupation-skill"):
            self.fixture.parse()

    def test_wrong_skill_type_rejected(self):
        self.fixture.rows[LINK][0][3] = "skill/competence"; self.fixture.write()
        with self.assertRaisesRegex(SourceValidationError, "conflict with master"):
            self.fixture.parse()

    def test_zip_and_folder_equal(self):
        archive = self.fixture.directory / "source.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for name in HEADERS: z.write(self.fixture.directory / name, name)
        b = parse_esco(archive, expected={k:len(v) for k,v in self.fixture.rows.items()})
        self.assertEqual(b, self.fixture.parse())

    def test_wrong_hash_rejected(self):
        with self.assertRaisesRegex(SourceValidationError, "file bytes differ"):
            parse_esco(self.fixture.directory, expected={k:len(v) for k,v in self.fixture.rows.items()}, hashes={GROUP:"0"*64})
