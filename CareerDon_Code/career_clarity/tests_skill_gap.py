from dataclasses import replace
from unittest import TestCase
from .services.skill_gap import (
    MappingLink,Requirement,Declaration,select_mapping,analyze_skills,
    synthetic_declarations,fixture_report,
)

REL="synthetic-release"
URI="http://data.europa.eu/esco/occupation/00000000-0000-0000-0000-000000000001"
URI2="http://data.europa.eu/esco/occupation/00000000-0000-0000-0000-000000000002"
PENDING=MappingLink(URI,"exactMatch","occupation",True,"unique_exact","pending")
APPROVED=replace(PENDING,review_status="approved",reviewed_by="Synthetic reviewer",
                 reviewed_at="2026-12-25T00:00:00+00:00",review_notes="Synthetic review fixture.")


def skill(n,relation="essential"):
    return Requirement(f"http://data.europa.eu/esco/skill/00000000-0000-0000-0000-{n:012d}",f"Skill {n}",relation)


def analyze(req,decl,state="reviewed_exact"):
    return analyze_skills(req,decl,esco_release_id=REL,mapping_state=state)


class SkillGapTests(TestCase):
    def test_pending_does_not_expose_requirements_or_rates(self):
        state,uri=select_mapping([PENDING])
        self.assertEqual((state,uri),("pending_review",None))
        r=analyze([skill(1)],[Declaration(REL,skill(1).uri,"has_skill","self_report")],state)
        self.assertIsNone(r["essential_count"])
        self.assertIsNone(r["documented_overlap"])
        self.assertEqual(r["essential_skills"],[])

    def test_approved_exact_with_review_evidence(self):
        self.assertEqual(select_mapping([APPROVED]),("reviewed_exact",URI))
        self.assertEqual(select_mapping([replace(APPROVED,review_notes=" ")]),("invalid",None))

    def test_ambiguous_even_if_one_approved(self):
        second=replace(PENDING,uri=URI2)
        self.assertEqual(select_mapping([APPROVED,second]),("ambiguous",None))
        self.assertEqual(select_mapping([APPROVED,replace(second,valid=False)]),("ambiguous",None))

    def test_nonexact_never_supplies_evidence(self):
        for relation in ("broadMatch","closeMatch","narrowMatch","exactISCO"):
            self.assertEqual(select_mapping([replace(APPROVED,relation=relation)]),("no_exact",None))

    def test_invalid_and_rejected_mapping(self):
        self.assertEqual(select_mapping([replace(PENDING,valid=False)]),("invalid",None))
        self.assertEqual(select_mapping([replace(APPROVED,review_status="rejected")]),("rejected",None))

    def test_partition_and_ratios(self):
        r=fixture_report()
        self.assertEqual((r["essential_count"],r["supported_count"],r["learning_need_count"],r["unknown_count"]),(5,2,1,2))
        self.assertEqual((r["documented_overlap"],r["identified_need_share"],r["unknown_share"]),(0.4,0.2,0.4))
        self.assertFalse(r["used_for_interest_rank"])

    def test_absent_is_unknown_not_gap(self):
        r=analyze([skill(1),skill(2)],[])
        self.assertEqual((r["supported_count"],r["learning_need_count"],r["unknown_count"]),(0,0,2))

    def test_conflicting_states_are_unknown(self):
        u=skill(1).uri
        r=analyze([skill(1)],[Declaration(REL,u,"has_skill","self_report"),Declaration(REL,u,"wants_to_learn")])
        self.assertEqual(r["unknown_count"],1)
        self.assertEqual(r["essential_skills"][0]["reason"],"conflicting_declarations")

    def test_unsure_is_unknown(self):
        r=analyze([skill(1)],[Declaration(REL,skill(1).uri,"unsure")])
        self.assertEqual(r["essential_skills"][0]["reason"],"explicit_unsure")

    def test_duplicate_evidence_no_double_count(self):
        d=Declaration(REL,skill(1).uri,"has_skill","self_report")
        r=analyze([skill(1)],[d,d,replace(d,evidence_type="course")])
        self.assertEqual(r["supported_count"],1)
        self.assertEqual(r["essential_skills"][0]["evidence_types"],["course","self_report"])

    def test_optional_separate(self):
        r=analyze([skill(1),skill(2,"optional")],[Declaration(REL,skill(2).uri,"has_skill","self_report")])
        self.assertEqual(r["essential_count"],1)
        self.assertEqual(r["supported_count"],0)
        self.assertEqual(r["optional_status_counts"]["supported"],1)

    def test_empty_essential_unavailable(self):
        r=analyze([skill(2,"optional")],[])
        self.assertEqual(r["status"],"no_essential_requirements")
        self.assertIsNone(r["essential_count"])
        self.assertIsNone(r["unknown_share"])

    def test_duplicate_requirement_rejected(self):
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            analyze([skill(1),skill(1,"optional")],[])

    def test_cross_release_or_unconfirmed_label_rejected(self):
        for d in (Declaration("wrong",skill(1).uri,"has_skill","self_report"),
                  Declaration(REL,"Python","has_skill","self_report")):
            with self.subTest(d=d),self.assertRaises(ValueError):
                analyze([skill(1)],[d])

    def test_verification_must_not_be_inferred(self):
        u=skill(1).uri
        for d in (Declaration(REL,u,"has_skill","self_report",verified=True),
                  Declaration(REL,u,"has_skill","project",verified=True),
                  Declaration(REL,u,"wants_to_learn","credential")):
            with self.subTest(d=d),self.assertRaises(ValueError):
                analyze([skill(1)],[d])

    def test_nonrequirement_does_not_affect_coverage(self):
        r=analyze([skill(1)],[Declaration(REL,skill(2).uri,"has_skill","self_report")])
        self.assertEqual(r["unknown_count"],1)
        self.assertEqual(r["supported_count"],0)

    def test_63_skill_example(self):
        req=[skill(i) for i in range(1,64)]+[skill(i,"optional") for i in range(64,98)]
        r=analyze(req,synthetic_declarations(req,REL))
        self.assertEqual((r["essential_count"],r["supported_count"],r["learning_need_count"],r["unknown_count"],r["optional_count"]),(63,12,8,43,34))
        self.assertAlmostEqual(r["documented_overlap"]+r["identified_need_share"]+r["unknown_share"],1)
