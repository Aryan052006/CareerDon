# CareerDon — Future Expansion Strategy

**Project:** CareerDon Career Clarity Engine  
**Document version:** 1.0 | 16 December 2026  
**Status:** Agreed expansion direction and proposed design requirements; only Career Launch (graduates/postgraduates) is in the current MVP implementation scope.

## 1. Purpose

CareerDon is intended to support career discovery and development throughout education and working life. Build the first release for graduates and postgraduates, but avoid designing the data model, assessment engine and recommendation infrastructure solely for that group.

**Key principle:** Build one configurable Career Clarity Engine with a shared occupational knowledge base and program-specific assessments, interpretation, candidate sets and ranking rules. Do not build a separate application for each age group; equally, do not administer the same adult questionnaire or use the same ranking formula for every group.

This document concerns the Career Clarity Engine. The Professional Positioning and Digital Visibility Engines remain separate platform components that may consume appropriate, authorized career results.

## 2. Target programs and intended outputs

| Program ID | Program | Intended user stage | Indicative age only | Intended outcomes |
|---|---|---|---|---|
| POTENTIAL_DISCOVERY | Potential Discovery | Grades 3–7 | 8–13 | Explore activities, interests, learning opportunities and broad career awareness; no fixed career or aptitude classification |
| STREAM_CLARITY | Stream Clarity | Grades 8–10 | 13–16 | Explore subject combinations, stream/vocational pathways and learning opportunities |
| DEGREE_DIRECTION | Degree Direction | Grades 11–12 | 16–18 | Explore degree, diploma, ITI, vocational and other educational pathways; verify prerequisites separately |
| CAREER_LAUNCH | Career Launch | Graduates and postgraduates, including degree students | 18+ typically | Career interests and occupation suggestions, skill gaps, learning roadmaps, internship and entry-level exploration |
| CAREER_TRANSITION | Career Transition | Working professionals, including career returners and career changers | Varies | Related roles, evidence-based transferable skill gaps, reskilling and transition roadmaps |
| LEADERSHIP_CLARITY | Leadership Clarity | Senior professionals and CXOs | Varies | Leadership-development priorities and exploration of role transitions |
| FOUNDER_CLARITY | Founder Clarity | Aspiring or active founders | Varies | Entrepreneurial competency reflection, skill gaps, mentoring and development actions |

Age ranges are examples, not eligibility rules. Program selection uses actual educational/career stage, stated goal, relevant work experience and age/consent eligibility. Founder and leadership programs are based on role and aspiration rather than age. A mature student can use Career Launch; a recent graduate with employment experience can explore Career Transition. The user can select a different appropriate program with consent and guidance.

## 3. Assessment strategy

| Assessment | Potential Discovery | Stream Clarity | Degree Direction | Career Launch (MVP) | Career Transition | Leadership / Founder |
|---|---|---|---|---|---|---|
| Interests | Activity exploration | Age-appropriate | Age-appropriate | O*NET Mini-IP RIASEC | Adult interest exploration | Contextual interests/goals |
| Personality | No formal scoring | Optional youth-validated tool only | Optional age-appropriate tool | IPIP-50, supplementary | Adult assessment if appropriate | Supplementary; never leadership/founder eligibility |
| Reasoning | Playful activities, no IQ | School-appropriate | Education-level | Original CDRA pilot, optional | Role-relevant work samples | Role-specific scenarios, reviewed evidence |
| Work values | No formal rating | Simple learning preferences | Basic preferences | Original 12-item preferences | Adult work/career preferences | Motivations and work context |
| Academic evidence | Learning activities | Subjects and achievement | Subjects and prerequisites | Qualifications and relevant academic evidence | If relevant | If relevant |
| Skills | Exposure to skills | Awareness and activities | Foundational projects | Technical/transferable skills and evidence | Demonstrated and transferable skills | Leadership or entrepreneurial capabilities |
| Experience | Not applicable | Experiences/activities | Projects if relevant | Projects, internships, employment if available | Work history, projects and achievements | Leadership responsibilities, decisions and ventures |

No assessment version is automatically valid for a new population. The O*NET Interest Profiler manual recommends caution around or below age 14 and an exploration emphasis for younger users. Do not repurpose the adult questionnaire, IPIP response distributions, or original graduate CDRA questions for young children. Current ICAR test materials are not licensed for routine commercial assessment; use only appropriate, original or separately cleared items, with validation.

Keep interests, personality, reasoning, preferences, education and demonstrated skills as separate constructs. No deterministic careers, IQ claims, permanent personality labels, guaranteed employment/entrepreneurial success or age-based career exclusion.

## 4. Shared versus program-specific infrastructure

### Shared components

- User identity, separate consent records, privacy/access control, and stage/goal profile.
- Versioned assessment catalog, item bank, response store and appropriate scoring adapters.
- Common occupation, skill and relationship knowledge base.
- Candidate retrieval, ranking infrastructure, explanation and provenance recording.
- Role-specific reporting and feedback; user can explore options even when an optional module is skipped.
- Versioned program configuration and audit history.

### Program-specific components

- Population and intended use, program eligibility, approved instruments and languages.
- Assessment questions, response format, scoring, interpretation and validity evidence.
- Candidate type: activities, educational pathways, occupations, transition routes, leadership or development actions.
- Retrieval and ranking policy, explicit user-selected filters, evidence and missing-data rules.
- Report format, user-facing language, necessary human review and relevant access/consent requirements.

### Logical flow

```text
User stage + goal + eligibility/consent
                 |
         Program selection
                 |
      Versioned assessment profile
                 |
     Scoring/interpretation adapters
                 |
        Shared profile store
                 |
     Program-specific candidate set
                 |
   Shared retrieval/ranking framework
       + program policy/configuration
                 |
   Explanations + practical action plan
                 |
         Feedback / evaluation
```

## 5. Implementation-ready research configuration

The following is a **conceptual data contract**, not production code.

| Object | Important fields |
|---|---|
| Program | program_id, display_name, audience_stage, supported_goals, eligibility_policy_version, status (draft/pilot/active/retired) |
| Program policy | policy_id/version, approved_instrument_versions, required/optional modules, candidate_type, ranking_policy_version, missing-data policy, report_type, review requirements |
| Participant profile | pseudonymous participant_id, declared education stage, qualifications, career goal, experience, skills/evidence, program selection; collect only necessary age eligibility data |
| Instrument | instrument_id/version, construct, intended population, language, item references, scoring spec, source/license, validation state, accessibility mode |
| Attempt | attempt_id, participant_id, program/policy version, instrument/version, response records, completion status, necessary consent reference |
| Result | attempt_id, separate dimension scores, missingness, confidence/limitations, interpretation version |
| Knowledge entity | canonical ID, entity type (occupation/skill/education/activity), source/version, reviewed relations, confidence and date |
| Recommendation | participant/profile snapshot ID, program/policy version, candidate ID/type, component scores when justified, evidence, explanation, limitations |
| Feedback | recommendation ID, relevance rating, relevant consent/use scope, counselor feedback where authorized, timestamp |

Preserve the exact assessment version and policy used for historical results. Do not silently reinterpret earlier records under a new scoring key. Do not compare scores from different age groups, different instruments or modes without evidence that comparisons are meaningful. A stage transition creates a new assessment context; earlier results may inform a conversation only with appropriate consent and interpretation.

Only CAREER_LAUNCH is enabled in the MVP. Future program policies should be registered as planned/draft and not callable as if validated. A new policy becomes active only after review and testing. Organization-specific question banks and scoring may be supported under written permission, version control, validation and tenant authorization.

## 6. Dataset strategy

### Common sources already acquired and audited

| Source | Common role / qualification |
|---|---|
| O*NET 31.1 | 1,016 occupation master IDs; 923 complete RIASEC occupational profiles; occupational descriptions, skills, abilities, and job preparation references. U.S. context, not Indian requirements. |
| ESCO 1.2.1 | International occupation and skill taxonomy; preserve essential/optional relations and URI keys. |
| O*NET–ESCO crosswalk | 4,250 compatible identifier pairs of 4,253 uploaded rows; maintain version, relation and ambiguity, not automatic equivalence. |
| NCO 2015 | Indian occupational reference; full extraction/reconciliation and commercial text reuse clearance pending. |
| Mini-IP | Adult/age-appropriate interest scoring with instrument-license compliance and local validation. |
| IPIP-50 | Public-domain item bank; personality scoring as contextual feedback, not hard career ranking. Independently collected response-data commercial rights unconfirmed. |
| ICAR SAPA historical data | Research reference under deposit CC0, not a product question bank or career-labeled data; current item materials are restricted. |
| O*NET Work Values | Archived historical occupation ratings for 874 roles, not current Indian employer facts. New preference prompts are a separate draft. |

Do not merge individual rows from unrelated IPIP and ICAR studies, or treat these datasets as labeled student-to-career training pairs. Existing sources support a content-based research baseline without training a classifier. Future supervised learning needs consented, stage-relevant outcome or counselor-relevance labels.

### Additional knowledge sources to investigate during expansion

| Program | New information needed |
|---|---|
| Potential Discovery | Age-appropriate learning activities, development stage and educational resources reviewed by educators |
| Stream Clarity | Indian school curriculum, subject combinations, board/institution rules, vocational alternatives, local educational advisors |
| Degree Direction | Verified degree/diploma/ITI pathways, institution-specific entry prerequisites, qualifications directories and admissions policies |
| Career Transition | Current verified job requirements, role transition paths, work samples, transferable skill evidence, reskilling pathways |
| Leadership Clarity | Appropriately licensed leadership competency frameworks, structured evidence, role descriptions and review methods |
| Founder Clarity | Entrepreneurial capability frameworks, venture goals, role/context information, mentorship and development resources |

Potential authorities for future Indian education/qualification research include official board, NCERT, UGC, AICTE, NCVET/National Qualifications Register and institution admissions materials where relevant. These are acquisition leads, not verified final datasets or automatic eligibility criteria. Record date, provenance, permission and source limitations when acquired; never assume admission or credential requirements solely from broad occupational descriptions.

No additional large datasets need to be downloaded for the present Career Launch MVP solely to support these future programs.

## 7. Safeguards for children, learners and organizations

- For school programs, prioritize wellbeing and exploration, not career tracking, diagnosis, exclusion, permanent labeling, or a student's worth.
- Obtain age-appropriate notice, informed child assent and verifiable parent/guardian permission when applicable; establish a separate child-data governance process before school release. Collect minimum necessary data and no unnecessary identity/location data, targeted advertising or behavioral tracking of children.
- Review the Indian Digital Personal Data Protection Act 2023, phased Rules 2025 and applicable commencement/exemptions with qualified counsel before release. This document is a design safeguard, not a legal clearance or claim that every provision is currently in force.
- Provide accessible language and administration, the ability to skip optional assessments, review/correct data, and meaningful human support.
- B2B is an organization delivery model rather than an age classification. Educational institutions, enterprises and incubators can configure authorized programs; separate organization/tenant data, enforce role-based access and use only authorized reports. No sharing of personal psychometric profiles by default. Individual consent/permissions and appropriate aggregate reporting are required.
- Do not convert counseling assessments into admission, hiring, promotion or employee-screening tools without a separately justified, validated and lawfully reviewed intended use.

## 8. Phased rollout (no fixed deadlines)

| Phase | Scope | Gate |
|---|---|---|
| 1 — Current MVP | Career Launch only; shared source registry, modular data model, adult assessment versions and transparent content-based recommendation | Data quality/rights review, end-to-end tests, local pilot and recommendation evaluation |
| 2 — Adult extension | Career Transition | User-goal/work evidence and related-role validation; appropriate verified job/skill data |
| 3 — Education pathways | Stream Clarity and Degree Direction | Actual educational pathway data and age-appropriate instruments; educator/counselor review, minor safeguards and applicable consent |
| 4 — Adult specialty | Leadership Clarity and Founder Clarity | Reviewed competency framework, calibrated intended-use evaluation, no success predictions |
| 5 — Younger learner exploration | Potential Discovery | Activity-based design and child wellbeing/accessibility review; no deterministic career ranking |

Rollout order after the MVP is a proposed prioritization, not a commitment; school programs may move earlier if the necessary education data, safeguarding and validation approvals are available.

## 9. Release acceptance criteria for every new program

- Program rules and outputs explicitly address the intended stage and decision.
- Instrument content, license, intended age/population and scoring are reviewed; local comprehension/pilot evidence supports intended interpretations.
- Candidate knowledge base is appropriate, up to date where needed, versioned and not falsely presented as official local data.
- Test that a missing or skipped assessment is not scored as failure, unavailable knowledge is not fabricated, and unsupported program requests are handled gracefully.
- Evaluate relevance and incremental benefit of ranking signals with stage-specific human judgments; never pool age-group labels indiscriminately.
- Check accessibility, potential bias and subgroup fairness with adequate samples. No protected demographic variable used as a shortcut for career suitability.
- Explain reasons, uncertainty and options; document consent, privacy, operational review and rollback.
- Preserve all completed historical assessment and recommendation version references.

## 10. Decision for current recommendation-algorithm research

The next research stage should design a **Career Launch content-based baseline** which can be plugged into this shared infrastructure. The current researched interest matching method is Pearson correlation across complete six-factor O*NET Occupational Interests and Mini-IP student profiles. Supplement with verified education/skill evidence, skill-gap and pathway explanations; work preferences, personality and unvalidated aptitude remain separately presented rather than automatically weighted into ranking. Any later trained ranking model requires appropriate labeled data, validation and a new policy version.

Future programs will reuse interfaces and suitable data, not inherit untested graduate scoring weights, thresholds or outputs. This README is architecture/research direction only; no code, model, future questionnaire or training has been implemented here.

## Sources and related research

- CareerDon_Career_Clarity_Engine_Summary.pdf, p. 2: intended audience programs and initial graduate/postgraduate scope.
- CareerDON – Features, Architecture, Technology Stack & Development Roadmap.pdf, pp. 1–3: program-specific workflows, configurable instruments and B2B separation.
- Existing CareerDon dataset registry and individual audit reports, plus Mini-IP, IPIP-50, Work Values and Aptitude Assessment research specifications.
- O*NET Interest Profiler Manual, Chapter 3, p. 30: https://www.onetcenter.org/dl_files/IP_Manual.pdf
- ICAR scientific/commercial use FAQ: https://sms.statistik.tu-dortmund.de/en/research/projects/completed-research-projects/international-cognitive-ability-resource-icar/
- Standards for Educational and Psychological Testing: https://www.apa.org/science/programs/testing/standards
- Digital Personal Data Protection Act 2023, section 9: https://www.meity.gov.in/static/uploads/2024/06/2bf1f0e9f04e6fb4f8fef35e82c42aa5.pdf
- Digital Personal Data Protection Rules 2025, commencement and child consent provisions: https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf
