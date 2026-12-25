# CareerDON — Data Architecture and Consolidated Feature Dictionary
**Version:** 1.2 | 22 December 2026 (Django/PostgreSQL alignment)  
**Program:** CAREER_LAUNCH (graduates/postgraduates)  
**Status:** Proposed implementation contract; archive/header checks completed; local PostgreSQL connection and Django built-in migrations verified; no Career Clarity schema or ETL implementation yet.

## 1. Design decision

**Revised technology decision (team decision, 22 December 2026):** CareerDON is a modular Django monolith with one shared PostgreSQL application database. Career Clarity is a separate Django app inside that project, not a separately deployed service. Django models/ORM, migrations, views/templates, forms, admin, shared authentication and application-layer authorization integrate with the other engines; Django REST Framework is optional within the same Django project if an API is needed. Use Python, Pandas, NumPy and selectively Scikit-learn for data and recommendation logic; Chart.js and Matplotlib for reports. Follow the supplied CareerDON Features, Architecture, Technology Stack & Development Roadmap PDF (sections 7–8 and 12) for modular architecture; the subsequent team database decision supersedes the original stack. Local PostgreSQL 18.7, port 5432, UTF8, Psycopg 3.3.10 and Django connectivity are verified. Production version and locale/collation remain for team/IT confirmation. No additional backend framework or database for current implementation. Keep original archives and source manifests outside transactional tables (manifest metadata indexed in PostgreSQL) and historical research responses isolated. Use deterministic scoring and content matching first; no fabricated training rows, labels or mandatory vector database.

The core ranking remains exactly the interest-first algorithm from CareerDon_Hybrid_Recommendation_Algorithm.md. A student profile is not an occupation profile; user RIASEC scores measure interests, occupational interests describe work patterns, and other occupational ratings have different meanings. Do not concatenate raw IPIP/ICAR records or create a spreadsheet where each unrelated row is treated as the same person. The six other planned programs are not active; future programs use configurable instrument and ranking policies rather than schema forks.

### Logical flow

    Raw versioned sources -> staging parsers and checks -> curated occupational KB
                                                    -> rejected/quarantined records
    User profile + versioned assessments -> deterministic feature extraction
    Curated KB + profile snapshot + policy -> candidate scoring -> evidence/report
    Separately: rights-cleared research sandbox -> validation -> approved policies

Five zones:
1. RAW: immutable source archive (byte-level checksum, acquisition date, codebook, provenance and access controls); never modify originals.
2. STAGING: typed/validated import records with source file and source row/page, errors and deduplication decisions; non-serving.
3. CURATED: normalized PostgreSQL occupation/skill/reference/mapping tables and read-optimized six-column interest view.
4. APP: identity-linked via pseudonymous participant ID, immutable profile/assessment/score/run snapshots, consent and evidence. Separate sensitive tables/roles; never include raw personal answers in occupation tables.
5. RESEARCH: restricted separate storage/access for historical IPIP/ICAR and consented evaluation; no dataflow into production ranking unless expressly approved and validated.

## 2. Source registry and ingestion inventory

| Source / local artifact | Format / version | Product role | Readiness or restriction |
|---|---|---|---|
| db_31_1_csv.zip | O*NET 31.1 CSV archive | Primary occupation master + six OI scores + preparation descriptors | Core; attribution and license review |
| ESCO dataset - v1.2.1 - classification - en - csv.zip | ESCO 1.2.1 English CSV | Skill/occupation/ISCO reference and essential/optional relation | Core enrichment; attribution and crosswalk review |
| ONET_(Occupations)_0_updated.csv | Crosswalk v1, Sep 2022; target ESCO v1.1.0 | Version-aware bridge | Conditional; target IDs checked against 1.2.1, semantics still require review |
| NCO Vol I, II-A, II-B (2015) | PDFs | Candidate India reference | Research/reference only until extraction, review and reuse clearance |
| Mini-IP.pdf and official version-linked keys | 2016 source item set; 2025 linkage guidance | RIASEC assessment and match labels | Version-lock exact item/scoring set; review developer-license and validation |
| Big-Five Factor Markers.html | IPIP 50-item keyed scales | Supplementary Big Five | Public-domain instrument; local pilot; not rank |
| IPIP-FFM-data-8Nov2018.zip | OpenPsychometrics historical response archive | Restricted research | Separate consent/rights for commercial data reuse not established; no import into app |
| dataverse_files.zip | ICAR SAPA historic response deposit | Restricted reference research | Deposit CC0 ≠ commercial item permission; no product ICAR items |
| Work Values.xlsx | Archived O*NET work values; exact release unconfirmed, matches 30.2 schema | Historical context only | Old occupations/context, missing records; not default rank |
| CareerDon original CDRA v0.1 | 24 original pilot items | Optional reasoning practice | No aptitude norms or career ranking until validated |
| CareerDon original work preferences v0.1 | 12 original draft prompts | Work-value context | No claim of official/validated O*NET work-values assessment |

Every source release has a registry entry: `release_id` UUID, source_key, publisher, claimed_version (nullable if unconfirmed), language, geographic_context, retrieval_at, source_url, license_url/terms_reference, approval_state (research_only / permitted_for_product / pending / denied), authorized_use_scope, reviewer/date, notes. Each source file stores file ID, release ID, path, bytes, SHA-256, parser version, schema fingerprint and observed counts. Store only scope-appropriate files. Instrument content/response data permissions are independent. No automatic permission inference from public availability.

A knowledge snapshot names the particular approved release IDs for O*NET, ESCO, crosswalk, optional local/reference sources, parser and curation versions, QA report and status. Publish only an atomic validated snapshot; rollback switches active snapshot, not raw data. Do not delete history merely because a later source release changes.

## 3. Actual source headers, mapping and expected quality

These filenames/headers are from the supplied archives. The last-column values in the QA table were rechecked on the archive during this stage.

### 3.1 O*NET

| Source file | Source columns used | Curated destination |
|---|---|---|
| occupation_data.csv | O*NET-SOC Code, Title, Description | occupations |
| career_interest_types.csv | O*NET-SOC Code, Title, Element ID, Element Name, Scale ID, Scale Name, Data Value, Date, Domain Source | occupation_interest_ratings (OI) and interest_high_points (IH) |
| content_model_reference.csv | Element ID, Element Name, Description | onet_elements |
| scales_reference.csv | Scale ID, Scale Name, Minimum, Maximum | onet_scales |
| job_zones.csv | O*NET-SOC Code, Title, Job Zone, Date, Domain Source | occupation_job_zones (context only) |
| job_zone_reference.csv | Zone lookup and definition fields | job_zone_reference |
| essential_skills.csv, transferable_skills.csv, abilities.csv, knowledge.csv | occupation code, element/scale, value, N, Standard Error, Lower/Upper CI Bound, Recommend Suppress, Not Relevant where provided, Date, Domain Source | occupation_ratings by rating_kind |
| education.csv, training_and_experience.csv | occupation code, element/scale, Category, value, sample/uncertainty/suppression fields, Date, Domain Source | occupation_category_ratings, category lookups |
| software_skills.csv | O*NET-SOC Code, Workplace Example, Element ID, Element Name, Hot Technology, In Demand | occupation_software_examples |
| other source files | tasks, titles, related roles and contextual descriptions | deferred; retain raw |

Use source keys as text (never convert SOC codes into floats); OI element IDs 1.B.1.a through 1.B.1.f map explicitly to R,I,A,S,E,C and must agree with names. IH entries (categorical high-point codes, including possible zero) are not interests intensities. OI scores 1–7; IM importance 1–5; LV level 0–7; category percentage/flags are separate. Use onet_scales and documented category keys, not a shared range assumption. Retain suppressed/not-relevant rows for provenance and exclude from serving relevant metrics; null metadata is not numeric zero.

### 3.2 ESCO and crosswalk

| Source file | Source columns used | Destination |
|---|---|---|
| occupations_en.csv | conceptUri, iscoGroup, preferredLabel, altLabels, hiddenLabels, status, modifiedDate, description, code, definition, etc. | esco_occupations |
| skills_en.csv | conceptUri, skillType, reuseLevel, preferredLabel, altLabels, hiddenLabels, status, modifiedDate, description, etc. | esco_skills |
| occupationSkillRelations_en.csv | occupationUri, occupationLabel, relationType, skillType, skillUri, skillLabel | esco_occupation_skills |
| ISCOGroups_en.csv | conceptUri, code, preferredLabel, status, description | isco_groups |
| dictionary_en.csv | Source field definitions | parser metadata |
| ONET_(Occupations)_0_updated.csv | O*NET Id, O*NET Title, O*NET Description, ESCO or ISCO URI, ESCO or ISCO Title, ESCO or ISCO Description, Type of Match | raw/staged crosswalk records, reviewed crosswalk_links |

The crosswalk has 16 metadata lines; header is row 17 (preserve metadata). Check direction and relation exactMatch/broadMatch/narrowMatch/closeMatch/exactISCO, target kind, source and resolved target releases. ESCO conceptUri is the identity; labels can differ or be ambiguous. Canonicalize repeated URIs by parsed most recent modifiedDate only where all other substantive fields agree; a tie with conflicting content must be quarantined for review. Keep 5 skill concepts with missing skillType/reuseLevel and 464 with no occupation links. Use many-to-many joins on release + IDs, not strings/labels. Preserve aliases with original scope.

### 3.3 Data quality acceptance reference

| Check | Actual observed result for supplied snapshot | Action |
|---|---:|---|
| O*NET master unique occupations | 1,016 | Keep all |
| OI rows / complete six-factor profiles | 5,538 / 923 | 923 rankable once approved; other 93 browse only |
| ESCO occupation rows / unique URIs | 3,043 / 3,039 | 4 repeated URI groups, canonicalize |
| ESCO skill rows / unique URIs | 13,960 / 13,939 | 21 repeated URI groups, canonicalize |
| ESCO occupation-skill links | 126,051 | 67,600 essential; 58,451 optional |
| Unresolved ESCO bridge endpoints after master key resolution | 0 | Required no unexplained orphans |
| Crosswalk rows / compatible ID pairs | 4,253 / 4,250 | Keep all raw; three unresolved targets excluded from valid links |
| OI-complete occupations with any exact ESCO link | 490 of 923 | Only possible enrichment coverage, not validated equivalence |
| OI-complete with exactly one exact target / multiple exact targets | 483 / 7 | 483 technical candidates for review; seven ambiguous; 433 with no exact link |
| Data Scientists exact ESCO role skill relationships | 63 essential / 34 optional | Example only, not a universal role requirement |

These are regression expectations for this particular version, not hard-coded counts for future releases. A valid identifier pair does not imply semantic equivalence. 483 is an upper bound on immediately unambiguous forward exact link coverage, NOT a guarantee of human-reviewed match quality; if multiple O*NET occupations map to the same ESCO URI keep separate O*NET IDs and provenance. No silent substitution or imputation for missing data.

## 4. Logical Django ORM / PostgreSQL schema

Notation: PK = logical primary/identity key; FK = foreign key; UQ = unique; ? = nullable. Implement with Django ORM and PostgreSQL (UTF8; relational transactional tables). Use UUIDField for public opaque app/snapshot identifiers, BigAutoField for internal surrogate IDs where appropriate, bounded CharField for indexed external identifiers/URIs and version strings (choose lengths after profiling; exact identifier equality; test configured collation and uniqueness rather than rely on Windows locale), TextField for unrestricted descriptions, SmallIntegerField for small counts/scores, FloatField for correlation/ratings, DecimalField where exact decimals are useful, BooleanField for flags, DateTimeField with timezone-aware application values stored consistently in UTC. Month-only source dates retain raw value and parsed month, not invented exact timestamps. Use explicit field choices/lookup tables and DB uniqueness/check constraints where supported by the agreed PostgreSQL version. Multi-column PKs listed below describe logical identity; for portable Django models use surrogate PKs plus UniqueConstraint over the complete logical key, ForeignKey to the corresponding versioned row, and transactional validation for cross-release consistency. Use bounded indexed columns and verify PostgreSQL B-tree index entry sizes using actual values; do not index unbounded descriptions. JSONField (PostgreSQL jsonb) may store suitable versioned structured metadata, not replace normalized foreign keys or constraints. Where long external strings exceed the safe index budget, use a unique canonical digest + full original value with collision checks instead of truncation. Django migrations are the source of physical schema changes; the following model is not executable DDL.

### 4.1 Metadata/knowledge catalog

| Table | Primary key / links | Main fields and constraints |
|---|---|---|
| source_releases | release_id (UUID PK) | source_key, claimed_version?, publisher, license, allowed_scope, status, provenance |
| source_files | file_id PK; release_id FK | file_name, raw_locator, sha256, file_size, schema & row counts |
| import_runs | import_id PK; release_id FK | parser_version, started_at, finished_at?, status, quality_summary |
| import_issues | issue_id PK; import_id/file_id FK | source_row_or_locator, rule, severity, sanitized details, disposition |
| knowledge_snapshots | snapshot_id PK | curation_version, qa_status, created_at, activated_at?, superseded_at? |
| snapshot_releases | (snapshot_id, source_role) PK; release_id FK | role-specific release reference; only reviewed releases served |
| occupations | (onet_release_id, onet_code) PK | title, description, source_file_id, source_row |
| onet_elements | (onet_release_id, element_id) PK | label, description |
| onet_scales | (onet_release_id, scale_id) PK | label, minimum, maximum |
| occupation_interest_ratings | (onet_release_id, onet_code, dimension) PK | dimension in R/I/A/S/E/C, element_id FK, scale fixed OI, value 1–7 finite, source/month/source_row |
| interest_high_points | (onet_release_id, onet_code, element_id) PK | highpoint_index/ordinal code (IH), source_date |
| occupation_job_zones | (onet_release_id, onet_code) PK | job_zone FK, source date/provenance |
| job_zone_reference | (onet_release_id, job_zone) PK | name, preparation description |
| occupation_ratings | (onet_release_id, onet_code, rating_kind, element_id, scale_id) PK | value?, n?, standard_error?, lower/upper_ci?, suppress?, not_relevant?, raw_date, origin; FK occupation/element/scale |
| category_reference | (onet_release_id, rating_kind, scale_id, category_id) PK | category description, applicable element if necessary (use real codebook keys; extend PK if source requires) |
| occupation_category_ratings | (onet_release_id, onet_code, rating_kind, element_id, scale_id, category_id) PK | value?, n?, suppression?, uncertainty, source |
| occupation_software_examples | (onet_release_id, onet_code, element_id, workplace_example) PK (confirm final uniqueness at import) | hot_technology?, in_demand?, source |
| isco_groups | (esco_release_id, uri) PK | code TEXT, label, description?, status |
| esco_occupations | (esco_release_id, occupation_uri) PK | label, description?, occupation_code, isco_code FK to unique release+code lookup, status, modified_date |
| esco_skills | (esco_release_id, skill_uri) PK | label, description?, skill_type?, reuse_level?, status, modified_date |
| esco_skill_aliases | (esco_release_id, skill_uri, alias_text, alias_type) PK | locale, reviewed mapping where needed; alias may map to multiple skills |
| esco_occupation_skills | (esco_release_id, occupation_uri, skill_uri) PK; FK both masters | relation_type essential/optional; source skill_type?, row |
| crosswalk_records | (crosswalk_release_id, source_row) PK | raw O*NET code/URI/reference titles, relation, declared target version; immutable even if invalid |
| crosswalk_resolutions | resolution_id PK; raw record FK, resolved O*NET and ESCO release FKs | onet_code, resolved_target_kind (occupation/group), resolved_target_uri, validity, review status, reason; valid rows must match correct composite target key |
| local_occupation_reference (deferred) | (nco_release_id, nco_code) PK | title, ISCO family?, volume/page/source, review/rights status; text only when cleared |
| local_prerequisite_evidence (deferred) | evidence_id PK | occupation reference, country/region, condition, issuing authority, evidence URL, validity dates, review |

Implement crosswalk resolution with explicit typed Django ForeignKey fields to versioned ESCO occupation or ISCO group rows, nullable until resolved; require the appropriate target only for valid reviewed rows, with constraints and service validation. Source staging accepts unresolved records; serving must select only valid reviewed exact occupation links for skill enrichment. Django ForeignKey references the exact versioned row by surrogate PK and a release-scoped unique natural key; validate release membership against the selected knowledge snapshot on import and serving so joins cannot accidentally cross versions. Distinguish O*NET element IDs from ESCO skill URIs; no direct equality mapping. Historical work values remain separate sourced reference records keyed by release+occupation+element+scale; not mandatory curated fit features.

### 4.2 Application: profile/program/consent

| Table | PK / links | Main fields and rules |
|---|---|---|
| programs | program_id TEXT PK | CAREER_LAUNCH only enabled in MVP, name, candidate_type, status |
| program_policies | (program_id, policy_version) PK | included/optional instruments, rank_policy_version, intended population, validation/approval |
| participants | participant_id UUID PK | auth principal reference held in restricted identity mapping; minimize identity attributes |
| consent_records | consent_id PK; participant FK | purpose (assessment, recommendation, optional research, etc.), terms_version, status, granted/revoked_at; append history |
| profile_snapshots | profile_id PK; participant/program/policy FK | education stage, created_at, goals/declared preferences; immutable snapshot of relevant inputs |
| profile_education | qualification_id PK; profile FK | qualification_level, field, institution? optional, status, evidence type, verified? |
| profile_experience | experience_id PK; profile FK | role/project context, duration? where relevant, evidence |
| profile_goals | goal_id PK; profile FK | target role/category/text, priority, explicitly chosen filters |
| profile_skill_evidence | evidence_id PK; profile FK | raw skill label, esco_release_id?, skill_uri?, mapping_state, evidence_type (self_report/project/course/work_sample/credential), evidence_status, declared_status (has_skill / wants_to_learn / unsure), evidence date? |
| assessment_contexts | context_id PK; profile/program_policy FK | authorization, eligible module set, administration details |
| context_attempts | (context_id, instrument_version_id) PK; attempt FK | chosen attempt per module; ownership and version checked |

Profile snapshot is distinct from login account; don't store age/gender/caste or similar as ranking features. A user can have many snapshots and attempts; a run binds exactly which attempts and source snapshot were used. A later user update creates a new snapshot rather than rewriting history. Use consent-aware retention/deletion; "immutable" means no silent in-place reinterpretation, not permanent storage despite deletion obligations.

### 4.3 Generic assessment engine

| Table | PK / links | Main fields and rules |
|---|---|---|
| instruments | instrument_id TEXT PK | title, construct, owner/source |
| instrument_versions | version_id UUID PK; instrument_id FK | version_tag (UQ per instrument), language, scoring_spec_version, intended stage, source/license, review state |
| instrument_dimensions | (version_id, dimension_id) PK | dimension name, range, count items required, unit, orientation |
| assessment_items | (version_id, item_id) PK | dimension_id FK, prompt, order, response type, source reference |
| item_options | (version_id, item_id, option_id) PK | display label, display order, raw value? |
| private_scoring_keys | (version_id, item_id) PK | reverse/sign or correct_option_id, scoring adapter; access restricted |
| assessment_attempts | attempt_id PK; participant/version/context FK | locale, started/submitted_at?, status, consent_id, scoring_version, necessary administration mode |
| assessment_responses | (attempt_id, item_id) PK | versioned item FK and optional option FK (validate instrument/attempt version and option parent); numeric_value?, response_state (answered/skipped/not_administered), displayed_order |
| dimension_scores | (attempt_id, scoring_version, dimension_id) PK | raw_score?, answered_count, expected_count, complete_flag, interpretation_version, limitations |
| assessment_results | result_id PK; attempt_id FK | scoring_version, state, input hash, created_at, distinct general status |
| instrument_policy_links | (program_id, program_policy_version, version_id) PK | required/optional, allowed usage; activated only on approval |

Enforce matching version between attempt, item, option, dimension and key. For a numeric scale, select stable option ID and derive score on server; do not trust client-provided value or score. Incomplete scores null; valid zero answer preserved. Attempt state pending/in_progress/submitted/scored/withdrawn; finalized responses locked; retry idempotent within same attempt/scoring version; corrections create new versions/results. Separate answer key/rationale from public items API. User-specific raw responses never included in default RAG context.

### 4.4 Recommendation and evaluation

| Table | PK / links | Main fields |
|---|---|---|
| ranking_policies | policy_id/version PK | method, thresholds, tie-break, contextual rules, review |
| recommendation_runs | run_id PK; participant/profile/context/snapshot/policy FK | status, interest_attempt_result_id?, requested filters, algorithm version, created_at, reason if no ranked result |
| recommendation_items | (run_id, onet_release_id, onet_code) PK | raw correlation? (finite within -1..1), interest_label?, base_rank?, result_track, contextual evidence availability |
| recommendation_skill_evidence | (recommendation item key, esco_release_id, skill_uri) PK | relation_type, status supported/explicit_learning_need/unknown, evidence reference(s), reviewed mapping_id |
| recommendation_evidence | evidence_id PK; recommendation item FK | reason_code, evidence kind, value/unit, source ID, limitations; optional readiness view |
| recommendation_feedback | feedback_id PK; recommendation item FK | consented rating, rating rubric version, rater type, timestamp | 
| evaluation_labels (research only) | label_id PK; run/item references or pseudonymous research key | rubric version, grade 0–2, adjudication where applicable, appropriate consent and split group; no synthetic labels |
| career_reports | report_id PK; run_id FK | report template/version, authorized generated output, created_at, provenance |
| audit_events | event_id PK | actor reference, purpose, event type, target ID, timestamp; redact raw psychological answers |

Keep base interest rank distinct from user-filtered order or semantic exploration tracks; no repeated recommendation for one O*NET code within base run. Store view/filter choices separately rather than overwriting base rank. Recommendation scores are not calibrated probabilities. Store policy version, source versions and exact input IDs for replay, subject to consent/retention.

## 5. Consolidated feature dictionary

Here "feature" means an input, deterministic derived value or output in the pipeline, not all are ML ranking predictors. Null means unavailable, not low ability. A rejected or malformed record must carry a reason code. Distinguish raw data, scoring output, ranking input, context and future evaluation label.

### 5.1 Student assessment features

| Feature identifier(s) | Type / allowed range | Derivation / missingness | Use |
|---|---|---|---|
| interest_R, I, A, S, E, C | integer 0–20 | Sum 5 Mini-IP responses 0–4 per factor; require valid items; require all 30 to rank | Sole default student rank vector |
| interest_display_R..C | integer 0–100 | Raw x × 5, when available; percent-of-range, not percentile | Report |
| interest_answered_count | integer 0–30 | Count valid administered answers | Completeness gate |
| interest_complete | boolean | All 30 present exactly once and valid | Gate |
| interest_flat | nullable boolean | All six scores equal only when complete; otherwise null | No Pearson if true |
| interest_top_types | ordered labels + ties | Derived from complete RIASEC scores; represent tied scores | Explanation |
| ipip_EXT, AGR, CSN, EST, OPN | integer 10–50 per domain | Ten official 1–5 items: direct or reverse 6−x; domain null if any missing. EST = emotional stability; OPN = Intellect/Imagination | Contextual only |
| ipip_display_* | decimal 0–100 | (sum−10)/40 × 100 | Percent of range only |
| pref_achievement, independence, recognition, relationships, support, working_conditions | decimal 1–5 per dimension | Mean of two positive 1–5 items; not sure/skipped null; both required | Contextual, not occupational ratings |
| pref_priority | nullable ordered/tied user selection | Explicit preferences, optional | Qualitative reflection |
| cdra_N, L, V, S | nullable integer 0–6 each | Count correct across all six answered domain items; missing domain null; record answered/correct-observed counts | Pilot feedback only |
| cdra_correct_observed, cdra_answered | integer counts per domain | Count valid answered and correct within those; 0 correct is valid | Incomplete-domain feedback |
| cdra_total | nullable integer 0–24 | Only fully completed form | Descriptive only; no IQ |
| user_skill_uri | TEXT nullable | ESCO release+URI after matching confirmed; keep raw label; unresolved stays null | Skill evidence |
| skill_declaration_state | enum | has_skill/wants_to_learn/unsure; record evidence separately; conflicts need clarification | Enrichment |
| education_level, field_of_study | controlled code + original TEXT | Self-declared, qualification status; nullable if missing | Context and optional filters |
| experience_records, goal_roles, selected_filters | structured records | Declared, not guessed from demographic variables | Context or explicitly selected validated filters |

Raw Mini-IP item scale 0–4 is different from IPIP 1–5, original work preferences 1–5 and CDRA binary item score 0/1 derived from A–D option. Do not interchange zero/missing. No feature normalization, label encoding, demographic predictors or synthetic RIASEC classes for default rank. User and occupation measurements have different ranges and constructs.

### 5.2 Occupation and candidate features

| Feature identifier | Type / range | Origin / derivation | Use |
|---|---|---|---|
| onet_code | TEXT (version-scoped key) | occupation_data.csv | Candidate identity |
| title, description | TEXT | O*NET master | Display/retrieval |
| oi_R, oi_I, oi_A, oi_S, oi_E, oi_C | float finite 1–7 | OI rows mapped explicitly by element, not row order; no fabricated profiles | Sole default occupational rank vector |
| oi_complete | boolean | Six distinct valid dimensions and nonzero variance | Ranking eligibility |
| job_zone | nullable smallint (defined source zones) | O*NET job_zones; US preparation | Context/filter if explicitly chosen; not Indian eligibility |
| occupation_im, occupation_lv | nullable float 1–5 and 0–7 | O*NET skill/ability/etc. ratings keyed by scale; exclude suppressed from relevant display | Context only; never compare to aptitude raw score |
| education_category_share | nullable float / documented scale range | Source occupational percentage by category | Context only, not user qualification |
| esco_target_uri | TEXT nullable | One reviewed valid exact match for enrichment | Missing/ambiguous means enrichment unavailable |
| esco_mapping_status | enum | reviewed_exact / pending_review / ambiguous / no_exact / invalid | Data coverage |
| essential_skill_set, optional_skill_set | versioned sets of URI keys | ESCO link relation; distinct; no union across ambiguous targets | Skill-gap calculation |
| pearson_r | float [-1,1] or null | Center six student and occupation values; normalized dot product; null if undefined | Sole default candidate score |
| fit_label | enum or null | Best r>=.729; Good .608<=r<.729; Okay .426<=r<.608; otherwise below threshold | Display only, not suitability probability |
| base_rank | positive int or null | Filter r>=.426, descending full precision r then O*NET code | Interest result order |
| essential_count E | int >=1 or null | Cardinality of reviewed essential set; null unavailable | Readiness denominator |
| supported_count A | int >=0 or null | Distinct essential skills with documented declaration/evidence | Context, not proficiency |
| learning_need_count G | int >=0 or null | Distinct essential skills explicitly declared needing learning, disjoint with A | Context |
| unknown_count U | int >=0 or null | E−A−G; unassessed/ambiguous, after conflict handling | Coverage |
| documented_overlap, identified_need_share, unknown_share | float [0,1] or null | A/E, G/E, U/E if E available; all null when no reviewed set | Separate readiness explanation; no rank change |
| pathway_status | enum | verified condition met / verified condition not met / unknown; only from applicable local evidence | Context; explicit filter separate |
| goal_match | structured evidence | User-selected goal/occupation; future keyword/semantic retrieval separately labeled | No default score |
| source_snapshot_id, policy_version, attempt_result_id | ID/reference | Recorded with every run | Reproducibility |
| relevance_grade (future) | ordinal 0,1,2 or unjudged null | Consented human judgment rubric | Evaluation/possible future rank training only |

Optional contextual sorting is permitted only as a separately labeled user-selected view using comparable evidence coverage. No global “career_fit_percent”, “probability_of_success”, or combined raw personality+aptitude+interests label.

### 5.3 Compact serving views (not the source of truth)

- `v_occupation_riasec`: snapshot_id, onet_code, title, oi_R, oi_I, oi_A, oi_S, oi_E, oi_C, valid flag. Left join from master so missing profiles are visible; the rankable view selects eligible complete rows only. Make one row per occupation/snapshot with no skill arrays multiplying rows.
- `v_reviewed_exact_skill_requirements`: snapshot_id, onet_code, esco_occupation_uri, skill_uri, relation_type, mapping_review version; only reviewed unambiguous exact links.
- `v_student_riasec`: attempt_result_id, participant_id (authorized), six totals, completeness, flatness, instrument/scoring versions. No unrelated candidate data or direct account identity.
- `v_recommendation_summary`: run_id, onet_code, raw r, fit label, base rank, mapping status, three count/coverage fields and pathway state, evidence pointers.

Pivot six OI ratings from long to wide once per release; do not one-hot encode or duplicate an occupation per skill for Pearson. For read efficiency use an ordinary PostgreSQL view, ORM query or a Django-managed snapshot summary table populated transactionally and refreshed only at snapshot promotion; a PostgreSQL materialized view is optional after profiling and a reviewed refresh/versioning plan, not required for MVP.

## 6. Preprocessing and join sequence (implementation handoff)

1. Register releases, SHA-256, license scope, acquisition metadata; preserve raw archives and codebooks. Parse CSVs with UTF-8/BOM-safe decoding, columns as strings initially; no auto-conversion of code/URI. Use original header mapping/config.
2. Import O*NET master and lookup tables first. Validate types, keys, scale ranges; quarantine malformed source rows with reasons. Normalize numeric ratings only to their declared units, never manufacture values. Split OI and IH by Scale ID. Check six unique dimensions, nonzero variance; generate complete interest view.
3. Stage ESCO masters, compare repeated records and select newest equivalent per URI, parse modifiedDate and alternate labels; report every deduplication. Ingest bridge and verify FK endpoints, relation types, unique pairs; preserve valid missing metadata.
4. Parse crosswalk metadata and records. Resolve source/target keys to the chosen releases; distinguish group or occupation. Retain invalid records but exclude from valid join. Require human-reviewed exact mappings, including resolving ambiguous links. Broader/close relations are exploratory only.
5. Optionally stage cleared context records (Job Zone, descriptor ratings, etc.) with source qualification; NCO remains reference, not direct eligibility; archival work values stay contextual. Do not merge skill/source IDs by equal titles.
6. Apply instrument-specific scoring from versioned item/key definitions. Store raw answers and scored results separately. Reject malformed values, duplicate item submissions and instrument mismatch; no generic mean imputation or outlier capping. Invalid or incomplete interest profiles return appropriate status and browse option.
7. Build authorized profile snapshot with canonical skill evidence mapping (keep raw text, doubtful aliases unresolved, not automatically absent skills). Keep learning-needs and evidence disjoint; ask user to resolve conflicts; unknown includes ambiguous.
8. Execute matcher over interest view; for displayed candidates obtain exact reviewed ESCO context and evidence sets, then aggregate skill coverage using unique URIs. Keep ranking and enrichment separate. Attach sources and limitations.
9. Evaluate deterministic checks, role permissions, rights and local validation gates. Promote an immutable approved snapshot or keep the prototype internal; preserve old run version references.
10. For future embeddings, ingest only permission-cleared occupational descriptions/skills with source, chunk, model and snapshot metadata. Embeddings do not become assessment scores and are not required for the baseline.

Expected join graph:

    O*NET occupation 1:N OI rows, ratings, job-zone descriptors
         | (snapshot-scoped O*NET code, optional N:M crosswalk)
    Crosswalk -> ESCO occupation OR ISCO group
         | (only unambiguous reviewed exact occupation for skills)
    ESCO occupation N:M ESCO skill through relation table
         |
    User skill evidence (canonical ESCO skill release+URI) -> evidence overlap
    Student profile -> assessment attempts -> scores -> RIASEC candidate scoring

The interest rank requires no ESCO join. Never inner-join occupation and ESCO skills first; that would lose candidates without ESCO data or multiply rows. If no exact match, retain the interest result and show structured enrichment unavailable (O*NET descriptive context may remain).

## 7. Worked data-contract example

Illustrative profile (not an actual student): Mini-IP vector [8,18,10,6,7,16]. For actual O*NET 31.1 Data Scientists 15-2051.00, vector [2.17,6.98,2.61,1.66,1.71,5.39], Pearson r=0.9880527893. Actual crosswalk has exact ESCO data scientist URI http://data.europa.eu/esco/occupation/258e46f9-0075-4a2e-adae-1ff0477e0f30, 63 essential and 34 optional skill links in ESCO 1.2.1. Link requires semantic approval before serving enrichment. If approval absent, return no skill-gap numbers.

    recommendation item (illustrative):
      onet_release: 31.1
      onet_code: "15-2051.00"
      interest_match: {r: 0.9880527893, label: "Best", base_rank: 1}
      skill_mapping_state: "pending_review"
      skill_evidence: null
      Indian_pathway_status: "unknown"
      limitations: ["Interest similarity, not success probability", 
                    "Occupational knowledge is not verified Indian entry criteria"]

Once exact review is approved, suppose the user has declared evidence for 12 of the 63 distinct essential skills, explicitly wishes to learn 8 others, and 43 are unknown. Documented overlap 12/63 = 19.05%, identified needs 8/63 = 12.70%, unknown 43/63 = 68.25%. These are fictional evidence counts to illustrate the feature contract, not a personal assessment or skills proficiency. The interest rank remains unchanged.

## 8. Security, data governance and reproducibility

- Authority: the shared Django application validates authentication, participant ownership, program eligibility and purpose authorization. Every Career Clarity Django view, optional DRF endpoint and service function must enforce object-level participant/organization scope; never allow guessed profile/attempt IDs to reveal another user.
- Use Django Groups/permissions plus explicit organization- and object-level authorization for end users; these are not interchangeable with database roles. Use least-privilege PostgreSQL accounts for runtime, migration and authorized import operations where practical. Tenant membership/permission scope matters for B2B; Django admins/counselors must also be scoped. Research data access is separately controlled and logged.
- Restrict raw personal answer/evidence access, encrypt in transit and at rest, no logs of raw prompts/answers, no secrets in files. LLM uses minimum authorized structured facts and approved occupational source passages; no full raw response tables or identifiers sent by default.
- No age/caste/gender/disability as career suitability predictors; review fairness via appropriately consented, secure evaluation, not demographic rank features. Child-oriented programs remain inactive pending separately designed safeguards and validation.
- Honor corrections, consent withdrawal and deletion/retention. Keep necessary audit records in minimized form, not indefinite raw profiles. Consult qualified privacy/legal and psychometric reviewers before release. This is an architecture requirement, not legal clearance.
- Version every scoring key, instrument, assessment result, data import, source snapshot, recommendation algorithm and report; record UTC event timestamps and source date precision. Keep output provenance and reproducibility, within permitted retention.
- Source archive has historical IPIP responses (1,015,341 rows; 874,434 complete valid item rows). 0/NaN invalid/missing for IPIP, not neutral. IP/technical/location metadata excluded from research feature extraction and raw archives restricted. ICAR SAPA archive has 96,958 rows with sparse subset responses, binary 0 incorrect vs missing not answered; 0 people answered all 60 items. Never merge respondent rows, treat exported row index as cross-study identity, use ICAR items in product without permission or train on these as career labels. Original CDRA responses must come from its own pilot.
- Research outcomes need consented, representative labels for the same person/candidate, judgments tied to versioned features, held-out-user splits, no target leakage, no commercial rights assumptions.

## 9. Data acceptance tests

| Test | Expected |
|---|---|
| Raw integrity | Release manifest and path/checksum recorded, originals preserved |
| Keys | No duplicate curated PKs; no label-based joins; releases consistent |
| OI matrix | 923 complete rows for supplied snapshot; six ordered dims; 5,538 OI raw rows; 93 master occupations browsable without rank |
| ESCO canonicalization | 3,039 occupation keys, 13,939 skill keys; no unresolved bridge endpoints; no silent loss of missing skillType |
| Crosswalk | 4,250 compatible pairs including ISCO groups; three invalid current targets quarantined; seven ambiguous forward exact links among complete profiles not arbitrarily merged |
| Exact match unavailable | Keep O*NET ranked result; no fabricated skill requirements |
| Assessment missing vs zero | Mini-IP 0 valid; IPIP 0 invalid; CDRA scored 0 valid incorrect; skipped/null never imputed |
| Item/attempt version | Reject response for wrong version or option; lock finalized attempt; key inaccessible to user |
| Pearson smoke test | Synthetic prior x -> 209 default matches, Data Scientists first r≈.9880527893; flat/incomplete returns no rank |
| Skill partition | A+G+U=E; disjoint; separate optional; no zero denominator; absence ≠ deficiency |
| Provenance and permissions | Snapshot and policy reconstruct output; wrong user/scope denied; unauthorized research exclusion |
| Re-release | New source versions diff-tested; counts may change with reviewed explanation; no mutation of old results |

No full ETL or Career Clarity model migration has run; Django built-in migrations have applied successfully on local PostgreSQL. observed source checks and prior numerical smoke test are evidence of source compatibility only. The architecture and acceptance tests are proposed specifications. The named tables/views are logical and will require Django model definitions, migrations, PostgreSQL integration and tests, and a local pilot before production.

## 10. Implementation order and next part

Research handoff now includes source audits, scoring/key designs, recommendation algorithm and this Django/PostgreSQL data contract. Next: finalize MVP scope and the shared project/app boundary, agree authentication models and database access with the team, then define the repository structure (Career Clarity Django app, models/migrations, service modules, management commands for dataset import, template views/forms and reports, optional DRF only if integration calls for it, tests and raw/staging/curated manifests). Run a small reproducible O*NET+ESCO import proof on PostgreSQL before broader implementation. Confirm source rights and validation approvals; no additional downloads solely to begin the internal content-based prototype. No fixed deadlines.

## References within the CareerDON research project

- CareerDon_Hybrid_Recommendation_Algorithm.md (policy and real archive smoke test)
- CareerDon_Future_Expansion_README.md (program structure and safeguards)
- CareerDon_Dataset_Registry.md; CareerDon_ONET_Dataset_Audit.md; CareerDon_ESCO_Dataset_Audit.md; CareerDon_Crosswalk_NCO_Dataset_Audit.md
- CareerDon_MiniIP_RIASEC_Research.md; CareerDon_IPIP50_Instrument_Research.md; CareerDon_IPIP_ICAR_Response_Dataset_Audit.md; CareerDon_WorkValues_Research.md; CareerDon_Aptitude_Assessment_Research.md
- CareerDon_Career_Clarity_Engine_Summary.pdf (scope and earlier architecture proposal; stack superseded by the user-confirmed project roadmap).
- CareerDON – Features, Architecture, Technology Stack & Development Roadmap(2).pdf, sections 7–8 and 12 (original modular scope and MVP; database choice superseded by 22 December team decision).
- Direct read-only checks of supplied O*NET, ESCO and crosswalk headers and identifier counts, 16 December 2026.
