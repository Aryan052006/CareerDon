"""Invented skill requirements for Stage 16 fictional careers; never real ESCO records."""
from dataclasses import dataclass
from .recommendation_qa_catalog import BY_ID, FIXTURE_VERSION
from .assessment_demo_logic import fingerprint
from career_clarity.services.skill_gap import Requirement

SKILL_VERSION = "careerdon-fictional-skill-fixtures-v1"
NOTICE_VERSION = "fictional-skill-learning-qa-v1"
RELEASE = "fictional-skill-qa-v1"  # never a database ESCO release


@dataclass(frozen=True)
class Skill:
    id: str
    label: str

    @property
    def internal_uri(self):
        # Deliberately invented URI shape required by the Stage 11 pure validator.
        # It is not resolved or delivered outside the server.
        return f"http://data.europa.eu/esco/skill/00000000-0000-0000-0000-{int(self.id.split('-')[1]):012d}"


LABELS = (
    "Data cleaning practice", "Spreadsheet analysis practice", "SQL query writing practice",
    "Chart interpretation practice", "Analytical problem solving", "Report writing practice",
    "Sample dashboard design", "Research planning", "Reading research summaries",
    "Experiment documentation", "Planning a sample evaluation", "Technical troubleshooting",
    "Network concepts practice", "Configuration documentation", "Basic scripting practice",
    "Visual layout practice", "Design review practice", "Prototype sketching", "User feedback synthesis",
    "Instruction planning", "Explaining a concept", "Facilitating a group exercise", "Feedback documentation",
    "Workflow planning", "Process documentation", "Task coordination", "Sample process measurement",
    "Sample presentation", "Stakeholder communication", "Drafting a project brief", "Planning outreach",
    "Tool use practice", "Prototype assembly practice", "Testing a small prototype",
    "Proofreading practice", "Structuring documentation", "Organizing reference notes",
    "Community activity planning", "Meeting facilitation", "Tracking a sample project",
)
SKILLS = {f"SK-{i:02d}": Skill(f"SK-{i:02d}", label) for i, label in enumerate(LABELS,1)}

# Five invented essential and two invented optional tags per available sample.
# Mapping state is independently simulated; interest ranking has no effect on it.
ROLE_SKILLS = {
    "QA-01": ((1,2,3,4,5),(6,7)),
    "QA-02": ((8,9,10,11,5),(6,4)),
    "QA-03": ((12,13,14,15,5),(6,24)),
    "QA-04": ((16,17,18,19,5),(7,28)),
    "QA-05": ((20,21,22,23,29),(28,36)),
    "QA-06": ((24,25,26,27,5),(6,2)),
    "QA-07": ((28,29,30,31,26),(6,2)),
    "QA-08": ((32,33,34,12,5),(18,10)),
    "QA-09": ((35,36,37,6,29),(7,4)),
    "QA-10": ((38,39,40,29,26),(28,6)),
    "QA-11": ((1,2,3,4,5),(6,7)),
    "QA-12": ((1,3,5,10,27),(4,6)),
}
UNAVAILABLE = {"QA-13":"no_exact", "QA-14":"ambiguous"}


def rows_for(role_id):
    if role_id not in BY_ID:
        raise ValueError("Unknown fictional role.")
    if role_id not in ROLE_SKILLS:
        return []
    essential, optional = ROLE_SKILLS[role_id]
    return [(SKILLS[f"SK-{n:02d}"], relation) for group,relation in
            ((essential,"essential"),(optional,"optional")) for n in group]


def role_hash(role_id):
    rows = rows_for(role_id)
    return fingerprint({"career_version":FIXTURE_VERSION, "skill_version":SKILL_VERSION,
                        "role_id":role_id, "role_title":BY_ID[role_id].title,
                        "mapping":UNAVAILABLE.get(role_id,"simulated_fixture"),
                        "rows":[[s.id,s.label,relation] for s,relation in rows]})


def requirements(role_id):
    return [Requirement(s.internal_uri,s.label,relation,"skill/competence") for s,relation in rows_for(role_id)]
