# CareerDON Stage 01 — Dataset Source Registry

Target: Django 5.2, PostgreSQL 18.7, the existing registered career_clarity application. This is a starter implementation of the six metadata models in the PostgreSQL Data Architecture and Feature Dictionary v1.2, section 4.1.

## Installation on the existing Windows project

1. Keep your existing repository, settings, .env, migrations, and database. Save requirements.txt beside manage.py inside CareerDon_Code (provided separately; a copy is also included here). Confirm your Django patch version; adjust that pin if you have a different tested version.
2. Extract this archive into a temporary folder. Copy career_clarity/models.py to the existing career_clarity app only if its current models.py contains no project models. Otherwise merge deliberately; do not overwrite custom code. Copy career_clarity/tests_registry.py alongside it. Do not replace the app folder or delete any existing migration files. There is no new settings.py.
3. In PowerShell:

    cd D:\myrepocareerdon\CareerDon
    .\.venv\Scripts\Activate.ps1
    cd CareerDon_Code
    python -m pip install -r requirements.txt
    python -m pip check
    python manage.py check --database default
    python manage.py makemigrations career_clarity
    python manage.py migrate --plan

4. Inspect the generated migration (normally 0001_initial.py). Optionally view the SQL with the actual migration name:

    python manage.py sqlmigrate career_clarity 0001

5. Apply only to the verified local careerdon_dev database:

    python manage.py migrate
    python manage.py showmigrations career_clarity

6. Inside PostgreSQL psql connected to careerdon_dev:

    \dt career_clarity_*

   Expect six named stage tables: career_clarity_source_releases, career_clarity_source_files, career_clarity_import_runs, career_clarity_import_issues, career_clarity_knowledge_snapshots, career_clarity_snapshot_releases.

## Tests (synthetic; no production or research data)

Django's test runner normally creates a separate database. The local careerdon_dev role is not a superuser and does not have CREATEDB. If the isolated test database does not exist, connect as the local PostgreSQL administrator to the postgres database and create it once:

    CREATE DATABASE test_careerdon_dev OWNER careerdon_dev ENCODING 'UTF8' TEMPLATE template0;

Then ensure the project's settings point to the local development database, that no TEST.NAME override points to shared/production data, and run:

    python manage.py test career_clarity.tests_registry --keepdb

Never run tests using real production data. If this command fails, inspect the error first; do not grant global privileges or change authentication policy to bypass it. The nine tests use synthetic fixtures only. They verify validation, uniqueness, import finish time, cross-release issues, source approval and role, and snapshot activation constraints. This package has passed Python syntax checks; running Django/PostgreSQL migrations and tests on the user's Windows project is still required. No Django or PostgreSQL runtime was available in the preparation environment, and its package installation attempt was unsuccessful.

## Models and relationships

- SourceRelease (UUID): source key, version, publisher, retrieval details, geographic/language context, license/terms, authorized scope and review evidence. Default approval is pending; unknown version is NULL, not an invented value. A known version is unique by source key + version + language + geographic context.
- SourceFile (bigint): belongs to a release; safe relative archive locator, SHA-256, bytes, parser/schema information and optional observed row count. Unknown count is NULL; zero is a measured empty file. Never calculate a fake digest for a real file.
- ImportRun (UUID): belongs to a release, with parser version, start, optional finish, status and sanitized quality summary.
- ImportIssue (bigint): belongs to an import run, optionally a source file, with violation rule, severity, sanitized details and disposition. Model validation checks that the file and run refer to the same release.
- KnowledgeSnapshot (UUID): curation version, parser versions, QA status/report and activation/supersession timestamps. Defaults to draft. A partial uniqueness constraint permits at most one active passed snapshot at a time.
- SnapshotRelease (bigint): through table defining a unique source role inside each snapshot. A model validation check limits members to product-permitted records that match the expected source key.

Source keys used by the snapshot roles:

| Role | Source key |
|---|---|
| onet | onet_database |
| esco | esco |
| crosswalk | onet_esco_crosswalk |
| nco_reference | nco |
| work_values | onet_work_values |

Other registry records may use their own source key, including research-only metadata if approved for such storage, but cannot be assigned to these serving roles. No real source is automatically approved. The role-specific scope and source approval must be reviewed before a release is served.

## Boundaries and next steps

- These models do not import or approve datasets. No real source release, manifest, question or personal record is preloaded.
- Django save() does not automatically invoke full_clean(). For manual record creation or ETL code, call full_clean() before saving or implement reviewed equivalent batch validation. Database constraints enforce declared uniqueness, status/timing and format rules, but cross-table release/approval matching, relative-path validation and JSON object validation are application checks; bulk_create/update can bypass them. Do not expose generic writes or approval changes via public APIs.
- Do not activate snapshots manually. A later transactional publication service must lock the required records, verify source approval/scope, release-compatible links and required QA, then switch the active snapshot atomically. It must also reject edits to published snapshots and handle approval changes.
- Raw source files stay in a controlled archive directory. Store only relative locators and metadata in this catalog. Keep sensitive response archives isolated with separate permissions; never store raw rows in import issues or quality summaries.
- Table names deliberately use the career_clarity_ prefix to prevent collisions when integrating with the shared Django project. Model primary keys are UUIDs for releases, imports and snapshots, and BigAutoField for local files, issues and membership links.
- Commit model files, tests, requirements and the reviewed generated migration; do not commit .env, .venv, private datasets or DB dumps.
- Next: implement the validated, repeatable O*NET source manifest and occupation master import. Do not start the scoring engine before the normalized reference tables and data checks are in place.

References: Django 5.2 model fields (https://docs.djangoproject.com/en/5.2/ref/models/fields/), constraints (https://docs.djangoproject.com/en/5.2/ref/models/constraints/), model validation (https://docs.djangoproject.com/en/5.2/ref/models/instances/#validating-objects); CareerDON Data Architecture and Feature Dictionary v1.2.
