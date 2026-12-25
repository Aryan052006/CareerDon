# CareerDON — Career Clarity Engine: Feature List and Functional Requirements
**Document version:** 1.1 | 22 December 2026 (PostgreSQL alignment)  
**Status:** Proposed final engineering baseline for review; not a live product or psychometric/commercial approval.  
**Technology decision:** Team-confirmed shared Django project, one PostgreSQL application database per environment. PostgreSQL 18.7 and Psycopg 3.3.10 verified locally; production version to be agreed with IT.  
**Scope:** Career Launch (degree students, graduates and postgraduates). No fixed deadlines.

## 1. Product objective and boundary

Help users understand career interests, explore relevant occupations, understand evidence-backed learning needs, and decide on practical next steps. The engine is decision support, not diagnosis, admission/hiring screening, a test of human worth, or a prediction of employment success. The report should be understandable to Indian graduates, while clearly identifying the US/EU geographic context and limits of the occupational references. Use the actual target audience and approved assessment versions; do not infer interests or ability from demographic characteristics.

Career Clarity is one Django app inside the shared CareerDON project. It owns the career-specific profile, versioned assessment workflow, occupational knowledge, matching, skill evidence and report logic. Platform accounts, authentication, dashboards, organization membership and general navigation remain shared. Resume parsing, employment/job matching and LinkedIn optimization belong to Professional Positioning; portfolios, profile websites and publishing belong to Digital Visibility. Any cross-engine exchange is authorized and explicit, not automatic exposure of raw assessment responses.

The uploaded CareerDON project roadmap specifies a short assessment, transparent scoring, rule-based career suggestions and a viewable/downloadable report. The core engineering path below satisfies that boundary. Assumptions introduced here for confirmation: use Career Launch only; adult participants who meet consent/age eligibility in the initial pilot; make RIASEC necessary for numeric interest matching but not for general exploration; use optional modules only when their specific version is authorized and reviewed; first deliver a viewable/print-friendly report, with a separate downloadable PDF export enhancement if needed. None is a claim of approval or completed development.

## 2. Program scope

| Program ID | Audience | Planned output | State |
|---|---|---|---|
| CAREER_LAUNCH | Degree students, graduates and postgraduates | Occupation exploration, skills evidence, learning directions | Initial internal MVP |
| POTENTIAL_DISCOVERY | Grades 3–7 | Age-appropriate activity exploration | Future |
| STREAM_CLARITY | Grades 8–10 | Subject/stream and vocational exploration | Future |
| DEGREE_DIRECTION | Grades 11–12 | Educational and qualification pathways | Future |
| CAREER_TRANSITION | Working people, returners/changers | Transferable skills and reskilling routes | Future |
| LEADERSHIP_CLARITY | Senior professionals | Development reflection and role transitions | Future |
| FOUNDER_CLARITY | Aspiring and active founders | Entrepreneurial development reflection | Future |

Educational stage and goal, not age alone, determine program relevance. Adult-only pilot enrollment is a proposed safety boundary until approved age-appropriate instruments and minor-data governance are ready. Future programs have their own versioned instrument, candidate, ranking and report policies. Do not reuse adult psychometrics for children. B2B is an organizational delivery model, not an additional age group; bulk institution, enterprise and incubator workflows are future. Shared membership and permission scoping are required now even for a mostly B2C pilot.

## 3. Priority and assessment configuration

P0 = required for the first integrated engineering demonstration. P1 = optional/pilot-gated or post-core enhancement, not a prerequisite for numeric matching. P2 = future scope. Production release requires separate source permissions, target-user validation, security, accessibility and rights/consent review; a P0 implementation alone is not public-release permission.

| Component | Questions | Response/score | Role | Priority |
|---|---:|---|---|---|
| RIASEC (O*NET Mini-IP) | 30; five per R,I,A,S,E,C | Responses 0–4; each domain sum 0–20; display raw ×5 if desired | Only default numerical ranking input | P0, approved version required |
| IPIP-50 Big Five | 50; ten per domain | Responses 1–5; reverse keyed values 6−x; per domain sum 10–50 | Supplementary self-reflection; no exclusion/ranking | P1 optional, locally reviewed |
| CDRA v0.1 original | 24; six per numerical, logical/abstract, verbal, spatial domain | Stable option ID, server key; binary 1 correct/0 wrong; complete-domain count 0–6 | Low-stakes original reasoning practice, not IQ or a validated aptitude predictor | P1 optional pilot only |
| Original work preferences v0.1 | 12; two per six dimensions | 1–5; mean of two valid items | Qualitative preferences; no rank | P1 optional pilot only |
| Education/experience | Profile fields, not fixed test items | Qualifications, field, projects, internships/experience optional | Pathway context and explicit verified filters | P0 |
| Skills and goals | Profile fields, not fixed test items | User-declared/evidence-backed skills, learning goals, optional preferences | Skills evidence and context | P0 basic |

All four banks contain 116 items in total. Only the 30 valid Mini-IP responses are required for the default numerical interest-matching workflow. Do not make the other 86 mandatory. A user may browse roles before/without completing Mini-IP; do not generate interest fit for incomplete or flat profiles. No new psychometric question text is invented in this specification; use the researched item versions and keys in the source documents only within authorized scope.

IPIP scoring distinguishes Emotional Stability (EST) from Neuroticism; never conflate or reverse twice. Intellect/Imagination is an openness-related construct, not IQ. Each domain requires its own complete ten items; no total personality score. For CDRA incomplete domains, report correct observed/answered and missing counts, no inferred full-domain score. Work preference domains are Achievement, Working Conditions, Recognition, Relationships, Support and Independence; both items needed for each mean, unsure is missing. No generic mean filling, score norms or combined personality/aptitude/interest suitability percentage.

## 4. User roles and responsibilities

| Role | Core permissions | Restrictions |
|---|---|---|
| Career Launch participant | Create/edit own profile, consent, use enabled assessments, review scores, browse roles, create own report, choose goals and correct records | Cannot see other users, answer keys, unpublished data or internal evaluation labels |
| Authorized counselor (optional integration/pilot) | Review a specifically authorized report and supporting approved evidence; guide exploration and record feedback if permitted | No default raw-response access, other participant data or compulsory eligibility judgment |
| Career Clarity content/admin operator | Manage versions/status of instruments, source files, approved imports and mapping-review states; review data quality | Role-specific permissions; read item keys only if scoring responsibilities permit; no blanket access to personal answers |
| Platform administrator | Manage shared accounts, roles, settings, memberships and audit/operations | Shared admin identity does not itself authorize raw psychometrics; enforce purpose and record ownership |
| Organization user (future workspace workflows) | View only reports specifically authorized and scoped to their organization | Cannot read other organizations or default individual psychometric data; no bulk analytic feature in MVP |

The platform owns login, account registration, shared dashboard and organization context. Do not create a second login or parallel account database. All views, services, optional API endpoints and admin paths must enforce participant and organization scope; hiding links is not authorization. Any counselor share requires purpose-specific authorization and ability to withdraw where applicable.

## 5. Proposed core user workflow

1. Sign in through shared CareerDON and select Career Clarity → Career Launch. Verify eligible stage/consent, present plain-language intended use and permissions.
2. Create or review a career profile (education state and field, existing skills/evidence, optional experiences and target goals). Permit unknown/missing; do not require paid work or grades.
3. Start RIASEC with a fixed instrument version. Save progress, allow navigation/review and clear optional-module labels. No client-provided score or correct answer key.
4. Submit the interest assessment: server validates all 30 answers, computes 6 domain totals, stores a versioned result and shows interpretable strengths/ties. If incomplete, show completion status and return to unanswered items; if flat, offer exploration/review without a rank.
5. Run deterministic matcher using approved knowledge snapshot. Show up to three summary recommendations, default first ten if available, and expandable remainder. Keep original interest score and fit category visible; do not silently re-rank based on unvalidated assessments.
6. Select a career to inspect its description, role context, interest evidence, and approved skill requirements where present. User records a skill as documented, explicitly wanted to learn, or unknown/unsure; do not assume all unlisted skills are missing abilities.
7. Produce source-qualified suggested next steps from user goals and gaps; indicate unverified local requirements and let user explore alternatives. No fabricated admission requirements, salary or placement guarantee.
8. View report with charts/table, candidate evidence, known limitations and optional assessment feedback; print-friendly view. Save report/run against snapshots and make old runs available subject to permission and retention.
9. Explore another role or update profile/create a new assessment attempt; preserve earlier versioned results rather than rewriting them. Optional modules can be entered or skipped independently without changing the base interest order.

Functional state examples: not_started, in_progress, submitted, scored, withdrawn for attempts; needs_completion, needs_interest_review, complete, no_default_matches, data_unavailable for matching (persisted names to be agreed in Django implementation). Missing/not-administered/invalid are distinct from a numeric zero; errors identify safe next steps, no fabricated value.

## 6. Functional requirements and acceptance criteria

All requirements below are software acceptance targets, not psychometric performance promises. Each feature may only be enabled with appropriate permission and version approval.

### A. Profile, scope and consent

| ID | Priority | Requirement | Acceptance criterion |
|---|---|---|---|
| CC-01 | P0 | Integrate shared account, role and dashboard | Only eligible authorized user can enter Career Launch and their own records; no independent account store |
| CC-02 | P0 | Explain intended use, limits, rights and purpose-specific consent | User can see what is collected and for what purpose; approved consent/version reference recorded; decline prevents unauthorized processing |
| CC-03 | P0 | Capture/review academic profile, goals, experience and optional skill evidence | User can skip nonessential fields, distinguish unknown, update profile with new version; no demographic ranking shortcuts |
| CC-04 | P0 | Program selection/configuration | Career Launch active only in authorized pilot configuration; future programs visible as planned or not exposed; cannot launch adult version for unsupported audience |
| CC-05 | P0 | User skill declarations and corrections | Retain original label, canonical reviewed URI where confirmed, evidence type and separate verification; ambiguous/unverified mappings stay unresolved; conflicting declarations prompt review |

### B. Assessments and scoring

| ID | Priority | Requirement | Acceptance criterion |
|---|---|---|---|
| CC-06 | P0 | Versioned assessment catalog and program-policy link | Only approved intended-use instrument/version served; can retire a version without changing historical results |
| CC-07 | P0 | Administer 30-item Mini-IP | Exact selected official item/option/version; order/scoring approved; user can save and resume; empty response distinct from 0 |
| CC-08 | P0 | Validate and lock assessment attempt | Reject invalid range, duplicate, wrong item/version, wrong owner; all 30 valid for numeric rank; same finalized attempt retry is idempotent; corrections create a new version/result |
| CC-09 | P0 | Calculate RIASEC totals | 0–20 per dimension, fixed order, ties and flatness preserved, separate raw/optional display range scores; no rank for flat or incomplete vector |
| CC-10 | P1 | Supplementary IPIP-50 module | Authorized version, reverse scoring and five domain outputs; each ten-item domain null if incomplete; skip allowed, separate from recommendation rank |
| CC-11 | P1 | Optional CDRA pilot | Original items and private answer key, no current ICAR item bank, untimed/consistent administration unless pilot policy specifies otherwise; correct-observed and answered counts; no IQ or rank |
| CC-12 | P1 | Optional original work preferences | Six means only from complete pairs; unsure is missing; use qualitative context and user-prioritized values; no archive-based guarantees or rank |
| CC-13 | P0 | Assessment visualization | Display 6 interest dimensions with readable chart/table, strongest dimensions and ties with understandable definitions; optional scores only if collected/approved; raw totals and scale ranges clear |

### C. Occupational data, matching and exploration

| ID | Priority | Requirement | Acceptance criterion |
|---|---|---|---|
| CC-14 | P0 | Maintain release-scoped occupational/skills knowledge | O*NET, ESCO and crosswalk validated on staged immutable sources and activated snapshot; counts and issues auditable; source and license provenance retained |
| CC-15 | P0 | Browse/search occupations | Browse all retained occupational records; distinguish 93 with no complete interest profile in supplied snapshot; keyword/title and detail view without fabricated fit |
| CC-16 | P0 | Rank relevant occupations using Pearson profile correlation | Use complete six-dimensional OI vector; score all 923 eligible profiles in supplied release before display; filter r≥0.426; descending full-precision r then code; no rank when undefined |
| CC-17 | P0 | Recommendation list and detail | Default top ten, top three in summary if available, expandable remainder; fit labels Best/Good/Okay; interest similarity is not probability/percentage success; zero eligible results show browse/review |
| CC-18 | P0 | Transparent career explanation | Show user interest pattern and occupation reference data, score and category, source/version, limitations; no causal or deterministic claim |
| CC-19 | P0 | Preserve missing mappings and ambiguity | Exact reviewed unambiguous ESCO mapping only for requirement links; absent/multiple/unreviewed link keeps rank and indicates unavailable enrichment instead of zero |
| CC-20 | P0 basic | User-controlled career browsing/goal context | Goals recorded and visible, no secret rank changes; explicit filter separate from unfiltered base list; local eligibility only verified applicable facts; otherwise unknown |

### D. Skills, pathways and report

| ID | Priority | Requirement | Acceptance criterion |
|---|---|---|---|
| CC-21 | P0 | Show essential vs optional skill requirements | One valid, approved, unambiguous forward exact link, source URI/version and distinct skill relations; ESCO context not definitive Indian qualification |
| CC-22 | P0 | Evidence-aware skill-gap analysis | Partition essential skills into documented/declaration, explicitly identified learning needs and unknown; counts sum to E; optional separate; unavailable denominator means no rates; no competency/proficiency claim |
| CC-23 | P0 basic | Provide career pathway and learning directions | Use role descriptions, approved skills/qualifications and user-selected goals for rule-based suggested actions; clearly label local prerequisite as verified/unknown; no invented Indian requirements |
| CC-24 | P0 | Career Clarity report | Own versioned web/print-friendly report: profile summary, RIASEC scores/visualization, ranked occupations (up to three summary then list), explanations, skill evidence/gaps where supported, next steps, limitations and sources; optional assessments distinct |
| CC-25 | P0 | Report history and reassessment | Open own allowed historical reports; new run uses new input/snapshot IDs, earlier results preserved within retention; record actor/scope; support correction and withdrawal/deletion request handling |
| CC-26 | P1 | PDF export/authorized share and counselor review | Export/communication mirrors authorized report, minimizes raw personal data, checks record-level permissions; no automatic email/post/share |

### E. Administration, governance and integration

| ID | Priority | Requirement | Acceptance criterion |
|---|---|---|---|
| CC-27 | P0 | Source registry and import workflow | Staff with proper permission import staged sources via controlled Django management command/workflow, log parser version, checksum, row checks and quarantine; do not overwrite originals; publish/rollback approved snapshot |
| CC-28 | P0 | Instrument and policy administration | Staff manage draft/pilot/approved/retired states and appropriate review, versioned question keys and eligibility; do not use draft unapproved content routinely; answer keys protected |
| CC-29 | P0 | Consent, privacy, authorization and audit | No cross-user/org ID access, no raw personal answers in logs/default LLM context; respect purpose consent, record key events; retention, correction and deletion workflows reviewed |
| CC-30 | P0 | Integration contract with platform | Shared Django identity/dashboard; user-approved minimal career/profile summary available to Professional Positioning and Digital Visibility through shared Django service layer or optional DRF; no direct raw response sharing by default |
| CC-31 | P1 | Pilot evaluation and user/counselor feedback interface | Collect optional purpose-consented relevance judgments/feedback with known rubric/version; separate from app rankings; future suitable labels only, never fabricate them |
| CC-32 | P2 | Configurable B2B question banks and reports | Only authorized content, data and scope; organization-specific review, versioned constructs and policy; data isolation and safeguards; no automatic unvalidated scoring/selection decisions |
| CC-33 | P2 | Future AI-assisted counseling, semantic search and supervised learning | Grounded evidence, consent, review and appropriate validated data; default math unchanged until new policy validated. LLM cannot invent scores, career labels, or eligibility |

## 7. Recommendation and report presentation

The approved technical proposal remains content-based, rule-guided and transparent. Candidate identity is O*NET code within selected release. O*NET 31.1 has 1,016 master occupations and 923 complete OI profiles. The actual test from prior research compared all 923 profiles and yielded 209 default matches for synthetic vector [8,18,10,6,7,16]; Data Scientists was first (r≈0.9880527893). This is a smoke-test regression fixture, not a real user or predictive accuracy result.

The fit categories follow previously researched thresholds: Best r≥0.729; Good 0.608≤r<0.729; Okay 0.426≤r<0.608. Do not display r×100 as career success percent. Profile correlation compares relative patterns, not overall interest magnitude. More assessment information does not inherently make an algorithm more accurate. Optional personality/aptitude/values and skill/education context do not automatically affect the base rank.

For reviewed exact ESCO skill links, let E = count of essential skills, A = documented/declaration-supported skill count, G = explicitly stated learning needs, U = unassessed/unknown; groups disjoint and A+G+U=E. Show A/E, G/E and U/E as evidence coverage only, not readiness/proficiency probability. If mapping/evidence conflict is unresolved, note uncertainty. Optional skills shown separately. If no robust mapping or denominator, no coverage ratio. Same occupational record remains present even without skills data. Broad/close/narrow mappings are related roles, not equivalent skills.

### Proposed report sections

- Participant career stage and user-declared interests/goals (minimal identity).
- RIASEC profile with six labelled scores and tie-aware exploration summary.
- Top three occupation matches if available; expandable default ten and wider list. Show source, matched interest pattern and score category; allow alternatives.
- Selected career detail with description, evidence, education/prerequisite caveat, essential/optional skills where reviewed.
- Skill evidence: documented, explicitly identified learning needs, unknown. Distinguish declaration from verified/project evidence; no absence = inability assumption.
- Practical learning next steps, questions for a counselor or research, and verified local resources only if available. No claim an unspecified course/certification is mandatory.
- Optional personality, work preferences or reasoning practice only if administered and approved; distinct constructs and limitations.
- Assessment and recommendation version, source geographic context, missingness/limitations, report date and user feedback/correction path.

If user has no numerical interest rank, show why (not completed/flat/no qualifying match), optional browse, and a way to review rather than an empty unexplained report. Skip optional assessment without coercion.

## 8. MVP boundary vs later expansion

| First integrated engineering MVP (P0) | Supplementary/next increment (P1) | Later expansion (P2) |
|---|---|---|
| Shared login & Career Launch profile | IPIP-50 optional after review | Other six programs with stage-specific validated tools |
| 30-item Mini-IP attempt + scoring | Original work preferences pilot | School stream/degree recommendations with actual local pathway sources and child safeguards |
| Curated O*NET rankable matrix and browse | Original CDRA low-stakes reasoning pilot | Career transitions, leadership and founder assessments |
| Deterministic career rank & reasons | Advanced user-controlled context/skill views | Representative consented supervised recommendation/learning-to-rank |
| Reviewed exact ESCO requirements + basic evidence/gaps where available | Counselor collaboration, PDF export | Organization-specific authorized assessments, aggregate institutional reporting, B2B workflows |
| Basic contextual learning actions & viewable report | Consent-based relevance feedback UI and evaluation tools | RAG-grounded AI counseling with verified knowledge and review |
| Admin import/version activation, permissions and audit | Refine accessibility, labels, localized pathways with reviewed evidence | Notifications, advanced analytics, external integrations and other business-model features |

The feature design should support all modules now without claiming that P1/P2 are implemented. The first release does not train a career-success classifier, deploy all 116 questions as required, promise job outcomes, introduce local Indian education/job requirements without evidence, include unauthorized ICAR materials, implement a separate backend/database, or absorb other engines' features.

## 9. Nonfunctional requirements and release gates

- **Architecture:** one modular Django project and PostgreSQL application database, Django ORM/migrations, ordinary Python service functions, Django templates/forms; Pandas/NumPy/Scikit-learn only as appropriate; Chart.js and Matplotlib for chart/report presentation. Optional DRF within Django only if integration requires APIs. No independent scoring framework/database or unneeded AI service. Secure file storage for raw files/included uploads; separate controlled historical research storage, no uncontrolled import into operational tables.
- **Reliability and reproducibility:** lock item/answer/scoring/knowledge/policy versions; transactionally finalize attempts and publish source snapshots; stable rank/tie order; preserve safe old results according to retention; handle invalid/missing values and failures with clear messages.
- **Performance:** test interactive responsiveness and dataset import on the agreed development/hosting environment; no unmeasured promises of latency or concurrency. Import batch operations should not block routine user navigation; optimize with indexed, version-scoped queries and a six-column interest view/summary where needed.
- **Accessibility/usability:** mobile-responsive form with keyboard navigation, readable labels/contrasts, chart alternatives, progress and resume; plain-language results; optional modules without penalty; review translations and accessibility modes before treating them as equivalent assessments.
- **Security/privacy:** enforce account/organization scope on every endpoint and report; protected answer keys and least-privilege admin/import roles; encrypt transport/storage as appropriate; no secrets in source code or raw psychometric data in default logs/LLM; purpose-based permissions and retention/withdrawal; no unnecessary demographic or precise location collection. Confirm team privacy/legal and security review before real rollout.
- **Knowledge/data governance:** source registry, license and approved-use status, raw provenance, versions, quality checks and mapping review. NCO text rights/local reconciliation pending; no unsupported Indian prerequisite claims. IPIP historical response archive commercial-use rights unestablished; ICAR response deposit permission is not commercial item-bank permission. Source-specific attribution and permitted use are mandatory.
- **Assessment validity/fairness:** review intended population, language, scoring, accessibility and interpretation with qualified reviewers; consented local pilot of Indian graduate/postgraduate users and counselor relevance evaluation; no fabricated career labels or unvalidated demographic filtering. Keep optional pilot modules separately approved. Assess completion, comprehension, reliability and meaningfulness of rankings; metrics such as Precision@K, NDCG@K, recall against judged pool, coverage and diversity only after appropriate evaluation data. No public release merely because software acceptance tests pass.

## 10. Internal engineering acceptance scenario

Synthetic fixture: adult/eligible Career Launch user, authorized profile and consent; completed Mini-IP vector [8,18,10,6,7,16], optional modules skipped. On the specific supplied source snapshot, expect 209 default interest matches and Data Scientists first r≈0.9880527893. Verify stable sorting and exact source/policy references. If exact ESCO data scientist mapping remains pending review, return no skill-gap ratio and retain career result; if approved, test a fixture partition against its 63 essential links (e.g. A=12, G=8, U=43). Demonstrate viewable report and a basic plan, then re-run with missing/flat interest and show browse path. Test unauthorized account/tenant ID, optional assessment skip, invalid/duplicate item, outdated version, ambiguous mapping, no candidate, and consent revocation. Real participant rollout is separate from synthetic testing; no career prediction accuracy or legal permission claimed.

## 11. Next decisions and handoff

Use these scoped requirements to finalize the user journey/screen states, shared platform integration contract, Django app/folder layout, database model/migration implementation and testing order. Confirm team-owned user/profile/org models and routes before importing actual data; do not build incompatible duplicates. Confirm whether PDF export is required in the first demo versus print-friendly report, who can review counseling reports, approved instrument versions/rights, source approval states and adult pilot enrollment requirements. These are implementation/release decisions, not reasons to delay a synthetic internal prototype. No fixed schedule.

### Source documents in the Aryan project

- CareerDON – Features, Architecture, Technology Stack & Development Roadmap(2).pdf, sections 1, 4–8 and 12 (original scope, modular architecture and MVP; database choice superseded by 22 December team decision).
- CareerDon_Future_Expansion_README.md (target programs, future policies and safeguards).
- CareerDon_Hybrid_Recommendation_Algorithm.md, v1.2 (rank, scoring/enrichment, smoke test and design).
- CareerDon_Data_Architecture_and_Feature_Dictionary.md, v1.2 (Django/PostgreSQL data contract).
- CareerDon_MiniIP_RIASEC_Research.md; CareerDon_IPIP50_Instrument_Research.md; CareerDon_Aptitude_Assessment_Research.md; CareerDon_WorkValues_Research.md (instrument-specific design, scoring and limits).
- CareerDon_Dataset_Registry.md and individual source audits (provenance, import restrictions, and QA).

**Completion status:** requirements design documented; local Django/PostgreSQL connection, built-in migrations and development server verified on 22 December 2026. Career Clarity models/migrations, assessment implementation, dataset import, training, production reports and deployment are not yet completed. The MVP priority separation and print-friendly report preference are proposed design choices to confirm, not a claim of user-approved final release.
