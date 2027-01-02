from unittest import TestCase
from .assessment_demo_logic import COUNTS,DemoRejected
from .assessment_review_logic import CHECKS,check_packet
from .original_review_logic import INSTRUMENTS,checked_questions,guided_packet


def metadata_fixture():
    return {k:{"key":k,"technical_check":"passed","blockers":[],"item_count":n,
               "version":"fixture","bank_fingerprint":"a"*64} for k,n in COUNTS.items()}


def question_fixture(key):
    return [{"number":n,"prompt":f"Invented distinct question {n}","options":["Choice A","Choice B"],
             "correct_key":"PRIVATE_FIXTURE_KEY","raw_value":4} for n in range(1,COUNTS[key]+1)]


class OriginalReviewLogicTests(TestCase):
    def test_all_four_item_counts_and_display_allowlist(self):
        meta=metadata_fixture()
        self.assertEqual(sum(c["total"] for c in INSTRUMENTS.values()),116)
        for key in COUNTS:
            questions=checked_questions(key,meta[key],question_fixture(key))
            self.assertEqual(len(questions),COUNTS[key])
            self.assertNotEqual(questions[0]["prompt"],questions[1]["prompt"])
            self.assertEqual(set(questions[0]),{"number","prompt","options"})
            self.assertNotIn("PRIVATE_FIXTURE_KEY",repr(questions))
    def test_blocked_bank_rejected(self):
        meta=metadata_fixture()["onet_mini_ip"]
        meta["blockers"]=["changed"]
        with self.assertRaises(DemoRejected):
            checked_questions("onet_mini_ip",meta,question_fixture("onet_mini_ip"))
    def test_wrong_sequence_rejected(self):
        key="ipip_50";items=question_fixture(key);items[1]["number"]=1
        with self.assertRaises(DemoRejected):checked_questions(key,metadata_fixture()[key],items)
    def test_missing_or_invalid_options_rejected(self):
        key="careerdon_cdra"
        for opts in ([],[""],["one",None],"abcd"):
            items=question_fixture(key);items[0]["options"]=opts
            with self.assertRaises(DemoRejected):checked_questions(key,metadata_fixture()[key],items)
    def test_review_draft_not_permission(self):
        rows=metadata_fixture();packet=guided_packet(rows)
        self.assertEqual(packet["personal_release"],"blocked")
        for row in packet["instruments"]:
            key=row["metadata"]["key"]; self.assertEqual(row["metadata"],rows[key])
            self.assertEqual(row["review"]["reviewer"],"")
            self.assertEqual(set(row["review"]["checks"]),set(CHECKS))
            self.assertTrue(all(v["decision"]=="not_reviewed" and v["notes"] for v in row["review"]["checks"].values()))
            self.assertNotIn("PRIVATE_FIXTURE_KEY",repr(row))
            with self.assertRaises(DemoRejected):check_packet(packet,rows[key],key,"a"*64)
    def test_failed_catalog_cannot_export(self):
        rows=metadata_fixture();rows["ipip_50"]["technical_check"]="blocked"
        with self.assertRaises(DemoRejected):guided_packet(rows)
    def test_changed_count_cannot_export(self):
        rows=metadata_fixture();rows["ipip_50"]["item_count"]=49
        with self.assertRaises(DemoRejected):guided_packet(rows)
