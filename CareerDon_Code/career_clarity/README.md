# CareerDON Stage 2E + 2F — O*NET occupational attributes

Prerequisites: Stage 2A–D imported, 50 tests passed, one existing O*NET 31.1 pending source release. This combined package imports skills, abilities, knowledge, software examples, education, training/experience, lookup categories, level anchors and survey metadata.

## Installation (Windows, active .venv)

Extract into a temporary folder. Copy all six new Python files under career_clarity into the corresponding existing app paths, not into a nested career_clarity/career_clarity folder. Preserve all prior code, tests, __init__.py files, migrations and settings. Add at bottom of existing career_clarity/models.py (after prior model imports):

    from .onet_attribute_models import (
        OnetCategory, OnetLevelAnchor, OccupationRating,
        OccupationCategoryRating, OccupationSoftwareExample,
        OccupationSurveyMetadata,
    )

From CareerDon_Code:

    python manage.py check --database default
    python manage.py makemigrations career_clarity
    python manage.py migrate --plan

The new migration (normally 0005_...) should create six new models and their constraints only; inspect it before applying.

    python manage.py migrate
    python manage.py test career_clarity --keepdb -v 2

Expect 64 tests if all prior 50 are present: eight new pure parser and six new Django integration tests. The eight new parser tests passed here and the source compiled. Django/PostgreSQL are not available in this preparation environment; run the integration tests on your laptop. Stop on any errors.

## Combined dry run and import

    python manage.py import_onet_attributes --dataset-dir "..\CareerDon_Dataset\O_NET"

The dry run reads all eleven new files and checks the exact previously imported master, references, interest and Job Zone rows plus source manifests; checks expected counts, headers, IDs, labels, scale ranges, category mappings, flags, optional numerical fields and unique keys. It reads but does not write the database.

Expected:
| File | Rows |
|---|---:|
| essential_skills.csv | 18200 |
| transferable_skills.csv | 45500 |
| abilities.csv | 94640 |
| knowledge.csv | 60060 |
| software_skills.csv | 31821 |
| education.csv | 11495 |
| training_and_experience.csv | 26812 |
| education_categories.csv | 24 |
| training_and_experience_categories.csv | 29 |
| level_scale_anchors.csv | 483 |
| occupation_level_metadata.csv | 32280 |
| TOTAL | 321344 |

After successful test/dry run:

    python manage.py import_onet_attributes --dataset-dir "..\CareerDon_Dataset\O_NET" --apply

This loads in groups of up to 1000 ORM objects per insert inside one transaction. The command validates prior data and reports sha256 and quality counts. Depending on laptop/database speed, allow time for parsing, validation, indexing and inserting; wait for the final success/error before starting another command. It creates no second release, leaves approval pending, activates no snapshot. Run exactly the same command again to verify repeatability; each file must have inserted 0 and action verified_existing. Existing different/partial rows or changed manifests are rejected, not overwritten. No actual user data, ICAR/IPIP responses or India-market claims are imported.

Apply failure rolls back all new rows/manifests and writes a sanitized failed run/issue when possible. Parse/previous release validation errors before a run write no records. Local-only command is restricted to the named careerdon_dev/test_careerdon_dev localhost PostgreSQL DBs. For production the configuration and source approval must be reviewed; do not bypass.

## SQL verification

Run these from PostgreSQL connected to careerdon_dev (not test_careerdon_dev or postgres):

    SELECT rating_kind, COUNT(*) AS records
    FROM career_clarity_occupation_ratings
    GROUP BY rating_kind ORDER BY rating_kind;

    SELECT rating_kind, COUNT(*) AS records
    FROM career_clarity_occupation_category_ratings
    GROUP BY rating_kind ORDER BY rating_kind;

    SELECT 'Software examples' AS component, COUNT(*) AS records FROM career_clarity_occupation_software_examples
    UNION ALL SELECT 'Category definitions', COUNT(*) FROM career_clarity_category_reference
    UNION ALL SELECT 'Level anchors', COUNT(*) FROM career_clarity_onet_level_anchors
    UNION ALL SELECT 'Survey metadata', COUNT(*) FROM career_clarity_occupation_survey_metadata;

Expected consolidated table totals:
- occupation_ratings 218400 (IM/LV kept separate)
- occupation_category_ratings 38307
- occupation_software_examples 31821
- category_reference 53
- onet_level_anchors 483
- occupation_survey_metadata 32280
- Total 321344.

Optional suppression/irrelevance verification:

    SELECT rating_kind,
           COUNT(*) FILTER (WHERE recommend_suppress IS TRUE) AS suppressed,
           COUNT(*) FILTER (WHERE not_relevant IS TRUE) AS not_relevant
    FROM career_clarity_occupation_ratings
    GROUP BY rating_kind ORDER BY rating_kind;

From prior audit: suppressed essential 21, transferable 136, abilities 55, knowledge 4947; not relevant 298, 3217, 7572, 6082 respectively. Education suppression 480, training/experience 1099. Actual numbers must be verified against the original local files.

## Design and boundaries

Six tables rather than eleven unrelated tables; preserve rating_kind. Versioned element/scale/occupation FKs; unique release-scoped keys are represented using exact version-specific foreign keys. Category definitions keyed by kind, element, scale, category code; optional category remains NULL (no category inferred). Numeric ratings preserve decimals; survey N/SE/CI optional; boolean Y/N/blank maps to TRUE/FALSE/NULL. No missing-value imputation or removal of suppressed/not-relevant rows. Do not include flagged records in scoring or silently interpret unknown as false. CI bounds may extend beyond scale limits; preserve them rather than clip. Only rating point estimates must match scale bounds. Education/training distributions are US source preparation context, not Indian eligibility or personal aptitude. Software examples and hot/in-demand flags are qualitative context, not numeric suitability or Indian market evidence. Survey metadata retained by source row, not forced into one occupation/item key. Source raw files remain unchanged and source row is logical record number including header. 
Loader uses batch validation and cross-release checks. Model clean() supports manual validation, but ORM writes bypass it; do not expose generic public writes. Use the versioned active snapshot after explicit review, never activate by hand.

Stage 2G next: complete O*NET data QA and candidate profile query/view, then ESCO and crosswalk.

Source dictionaries (O*NET 31.1): https://www.onetcenter.org/dictionary/31.1/csv/
CareerDON Data Architecture v1.2, O*NET Dataset Audit.
