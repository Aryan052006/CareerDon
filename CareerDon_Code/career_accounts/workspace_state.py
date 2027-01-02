"""Presentation-only workspace state; deliberately no scoring or participant data."""
from dataclasses import dataclass


@dataclass(frozen=True)
class SetupState:
    granted: bool
    profile_saved: bool

    @property
    def steps(self):
        return int(self.granted) + int(self.profile_saved)

    @property
    def percent(self):
        return self.steps * 50


def setup_state(granted, profile_exists):
    return SetupState(bool(granted), bool(granted and profile_exists))


# These are the exact instrument versions from Stages 6–9, not a live item bank.
ASSESSMENT_CATALOG = (
    ("onet_mini_ip", "2016-03-16", "Career interests", "RIASEC · Mini Interest Profiler",
     "Explore the types of work activities that interest you across six career-interest dimensions."),
    ("ipip_50", "50-item-source-2026-12-16", "Personality", "IPIP-50 · Big Five",
     "Reflect on broad personality traits and working tendencies, without labelling suitability for a job."),
    ("careerdon_cdra", "0.1", "Reasoning and aptitude", "CareerDON CDRA · Internal draft",
     "Practice reasoning through an experimental item bank. This is not a validated aptitude or IQ test."),
    ("careerdon_work_preferences", "0.1", "Work preferences", "CareerDON Work Preferences · Internal draft",
     "Reflect on what matters to you in a work environment and the way you like to work."),
)

SOURCE_CATALOG = (
    ("onet_database", "31.1", "US", "O*NET", "United States", "Occupations, interest profiles and work attributes."),
    ("esco", "1.2.1", "EU", "ESCO", "European Union", "Occupation and skill terminology."),
    ("onet_esco_crosswalk", "1", "US-EU", "O*NET–ESCO crosswalk", "US / EU", "Mappings between occupation classifications; not equivalent qualifications."),
    ("nco", "2015", "IN", "NCO 2015", "India", "Indian occupational classification reference."),
)

MODULES = {
    "recommendations": {
        "title": "Career recommendations",
        "intro": "Explore supported career matches and understand the evidence behind them.",
        "heading": "No personal recommendations yet",
        "detail": "The internal recommendation engine is not connected to account-owned assessment results. A future result will explain interest fit and limitations rather than promise career success.",
        "features": ("Ranked career options", "Reasons for each recommendation", "Source context and limitations"),
        "next_name": "assessments", "next_label": "View assessments",
    },
    "skill_gaps": {
        "title": "Skill gap analysis",
        "intro": "Compare your self-reported skills against the requirements of a selected career.",
        "heading": "No personal skill comparison yet",
        "detail": "A future comparison needs a selected career and explicitly recorded skills. Missing evidence will remain unknown, not be counted as a missing skill.",
        "features": ("Career requirement evidence", "Self-reported skill comparison", "Priorities and unknowns"),
        "next_name": "recommendations", "next_label": "View recommendations",
    },
    "pathway": {
        "title": "Learning pathway",
        "intro": "Turn a career goal into manageable learning and practice activities.",
        "heading": "No personal pathway yet",
        "detail": "The internal pathway engine will need a valid skill-gap result and a selected career before a tailored plan can be generated.",
        "features": ("Learning priorities", "Suggested activities", "Progress tracking"),
        "next_name": "skill_gaps", "next_label": "View skill gap analysis",
    },
    "reports": {
        "title": "My reports",
        "intro": "Review your career-discovery outcomes and their supporting evidence.",
        "heading": "No reports available yet",
        "detail": "Personal reports require completed, account-owned assessments and a report workflow. Synthetic results and internal QA runs will not appear here.",
        "features": ("Assessment summary", "Career and skill evidence", "Report history"),
        "next_name": "assessments", "next_label": "View assessments",
    },
}


def assessment_cards(rows):
    """Only exact, English bank versions are passed in; no prompts/answers are queried."""
    cards = []
    for key, version, title, subtitle, description in ASSESSMENT_CATALOG:
        row = rows.get((key, version))
        cards.append(dict(
            key=key, version=version, title=title, subtitle=subtitle,
            description=description, imported=row is not None,
            item_count=row["item_count"] if row else None,
            review_state=row["review_state"] if row else None,
            approval_state=row["source_release__approval_state"] if row else None,
        ))
    return cards


def source_cards(rows):
    cards = []
    for key, version, region, title, geography, description in SOURCE_CATALOG:
        row = rows.get((key, version, region))
        cards.append(dict(
            title=title, version=version, geography=geography, description=description,
            registered=row is not None, approval_state=row["approval_state"] if row else None,
        ))
    return cards
