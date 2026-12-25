# CareerDon — Hybrid Career Recommendation Algorithm
**Program:** CAREER_LAUNCH (graduates and postgraduates)  
**Policy:** career-launch-interest-v0.1 (proposed research baseline, 16 December 2026)  
**Document version:** 1.2 | 22 December 2026 (Django/PostgreSQL alignment)  
**Status:** design specification and numerical smoke test; not a deployed or locally validated model.

## 1. Decision and intended use

Use an explainable, content-based recommendation pipeline with deterministic interest matching, structured skills and education enrichment, optional user-controlled filters, and grounded explanations. Hybrid means combining these techniques, not treating every assessment as a numerical ranking feature. Career exploration and practical development are distinct from screening or predicting employment. Keep the occupation interest ranking reproducible and visible even if users choose optional contextual filters. CAREER_LAUNCH is the only current program; future programs use separate versioned policies.

Why not train Random Forest, XGBoost or a neural network now? O*NET/ESCO describe occupations, IPIP/ICAR response samples describe separate respondents, and these sources do not label the career relevance of the same graduate profiles. Do not join unrelated individual rows, invent career labels, or use an occupation's own title as a target for simulated students. There is no credible supervised career-success training set at this point.

## 2. Inputs and contribution policy

| Signal | Representation | Default ranking influence | Additional output |
|---|---|---|---|
| Interests | Complete 6-dimensional Mini-IP RIASEC raw totals, 0–20 | Pearson correlation; sole default numerical rank | Interest pattern and fit category |
| Skills | Canonical ESCO skill URI and evidence status; reviewed aliases | None by default; optional readiness view | Essential skills overlap, unverified skills, learning gaps |
| Education | Declared qualifications, field, experience; verified local prerequisites where available | None by default; explicit user-selected filter only on trustworthy data | Pathway or prerequisite explanation |
| Aspirations | User-stated roles, goals, preferences | Explicit optional filters / separate exploration track | User-prioritized options |
| Big Five/IPIP-50 | Five independent keyed totals 10–50 | None | Supplementary self-reflection, never exclusion |
| Work preferences | Six separate means and declared priority ranks | None | Questions to investigate about real employers and work context |
| CDRA original aptitude pilot | Four domains, number correct out of six if complete | None | Low-stakes practice and limitations |
| Demographic characteristics | Not ranking features | None | No career suitability filtering by gender, caste, disability or similar attributes |

No invented 40/20/15% or other cross-construct weights. A valid interest-only numerical rank can coexist with richer multi-dimensional evidence. A missing optional response is not zero, incompetence or failure. If a user requests a skills-first browse option, rank within a separately labeled view using evidence coverage rules below, not a supposed total career-fit probability.

## 3. Occupational knowledge base and candidate generation

- O*NET 31.1 is the primary occupation identity (O*NET-SOC code). Retain 1,016 master occupations; the 923 complete six-factor OI profiles are eligible for interest matching. Keep 93 unprofiled entries browsable but do not fabricate scores.
- Read OI ratings from career_interest_types.csv using the six identified Element Names, not IH high-point rows. Validate each code has precisely one finite value per dimension in [1,7], and nonzero variance.
- ESCO 1.2.1 is an additional skills and occupations taxonomy. Use a reviewed, unambiguous valid exactMatch crosswalk to bring in essential/optional ESCO skills; preserve the mapping type, target URI, versions and review status. Where multiple exact targets or unresolved links remain, show source ambiguity or omit that enrichment. Broad/narrow/close matches help separate related-role browsing, not automatic skill union or duplication.
- NCO 2015 is Indian contextual reference pending extraction, verification and reuse permission. O*NET Job Zones, U.S. education distributions and software In Demand flags are not local Indian eligibility or demand evidence. Do not assert Indian qualifications, jobs, salaries or availability without a verified local source.
- Compare all 923 eligible reference profiles; exact computation is cheap (O(N*6)); no approximate nearest-neighbor index is necessary for this part. Keep candidates with r >= .426 for the default list. Deduplicate by O*NET code and sort descending full-precision r, then code ascending for deterministic ties. If no candidate meets the threshold, return empty matches plus browse/review options; never manufacture a best match.
- Proposed presentation: default top 10, expandable and pageable; first 3 in a summary if available. Keep scores and exact ties, offer related-role browsing and a diverse-by-family exploration panel separately. Do not secretly change default ranking to force variety.

## 4. Interest scoring and matching mathematics

Use the approved version of 30-item Mini-IP, five items per factor in fixed R,I,A,S,E,C order. All 30 required for numerical ranking, values 0–4; a blank is distinct from zero. Sum keyed answers into vector x; for display only, multiply totals by five to obtain percentage of possible points (not percentile). Use official question/scoring rules from the prior research spec, including language and permission restrictions.

For each eligible occupation j with OI vector y_j:

    r_j = sum_i[(x_i - mean(x)) * (y_ji - mean(y_j))]
          / sqrt(sum_i[(x_i - mean(x))^2] * sum_i[(y_ji - mean(y_j))^2])

Correlation is in [-1,1]; larger indicates closer relative pattern. No scale transformation is necessary because correlation is invariant to positive affine scaling. A completely flat x has undefined correlation: return needs_interest_review, keep exploration available, explain that all interests scored equally; don't treat flatness as poor ability. A constant or malformed y is an occupational data issue; exclude it and record the reason. Use full precision for sorting and category assignment, not rounded display numbers.

| r range | Interest fit |
|---|---|
| r >= 0.729 | Best |
| 0.608 <= r < 0.729 | Good |
| 0.426 <= r < 0.608 | Okay |
| r < 0.426 | Exclude from default interest matches; may browse without fit claim |

Thresholds follow the previously researched Mini-IP guidance. They are not locally validated career-success probabilities. Do not relabel r × 100 as suitability percentage or predict success.

## 5. Skills, education and readiness enrichment

Canonicalize user-entered skills using a reviewed alias dictionary, exact URI mapping or semantic retrieval followed by confirmation. Do not equate ambiguous text or skill recognition with competence; retain original statement, source (self-report, course, project, work sample, credential), verified status and evidence date. Never infer an ability score from interest or personality.

For occupation j with one reviewed ESCO profile, let E_j = set of essential skill URIs and O_j = optional skills. Partition E_j:
- A_j: skills supported by a user-provided declaration/evidence, with evidence type displayed separately.
- G_j: skills the user explicitly reports needing to learn.
- U_j: skills not assessed, not declared or mapping uncertain.

Make these disjoint, with U = E \ (A union G). Unknown is not a demonstrated gap. Report documented overlap = |A|/|E|, identified learning needs = |G|/|E|, unknown = |U|/|E|. This is a coverage metric, not proficiency or readiness probability. If E is empty or occupation mapping is uncertain, all rates are unavailable. Distinguish essential vs optional; don't reward or penalize a person for missing optional skills. An optional skills-overlap sort is acceptable only among candidates shown to have comparable coverage, with unknown share visible and explicit user choice; default sort unchanged.

Example with explicitly fictional five-skill E: Python, statistics, SQL, data cleaning, modeling. User has declared Python and SQL; explicitly wants to learn statistics; remaining are unknown. Documented overlap 2/5 = 40%, identified needs 1/5 = 20%, unknown 2/5 = 40%. Do not claim that the user lacks every undeclared skill. This illustrative list is not a verified complete ESCO job profile.

For each role, report education (declared degree/experience and source-qualified requirements), accessible next steps, and what requires checking in India. Do not use broad degree/field as denial criterion; students may pursue transitions. Eligibility should be a separate label only when there is a verified applicable prerequisite and evidence to assess it; otherwise unknown. User-selected constraints must be transparent and reversible.

## 6. End-to-end algorithm (pseudocode)

    recommend(profile_snapshot, program, policy, knowledge_snapshot):
        assert program == CAREER_LAUNCH and policy approved for intended use
        if interest incomplete: return needs_completion + browse
        x = score_mini_ip(profile_snapshot)
        if flat(x): return needs_interest_review + browse

        candidates = []
        for occupation in knowledge_snapshot:
            if invalid_or_missing_OI(occupation): continue
            r = pearson(x, occupation.OI_RIASEC)
            if r < .426: continue
            candidates.append(occupation.code, r, interest_label(r))

        base_list = sort(candidates, key=(-r, code))
        # No default score contributions from optional modules.
        enrich base_list or displayed page:
            exact ESCO link -> essential/optional skill evidence
            local education evidence -> pathway/unknown
            goals -> contextual match / user filter
            optional assessments -> separate reports

        if explicit filters: apply to copy, show active filters/unknowns
        return base_list, filtered_view, evidence, limitations, versions

A second search track may allow user-written career goals to retrieve occupations by title/description/skill similarity (keyword plus future embeddings). Keep it distinct from interest matches, label combined evidence, and do not substitute language-model-generated scores. New candidate sources lacking OI get "interest match unavailable", not zero.

## 7. Actual archive smoke test

Using the supplied O*NET 31.1 CSV archive, read the OI records; the synthetic example from the Mini-IP research spec has x = [8,18,10,6,7,16] (ICA high points). Verified 923 complete reference profiles and 209 matches at r >= .426. For Data Scientists, y=[2.17,6.98,2.61,1.66,1.71,5.39], r=0.9880527893.

| Rank | O*NET code | Actual occupation title | Pearson r (rounded) | Interest label |
|---:|---|---|---:|---|
| 1 | 15-2051.00 | Data Scientists | .9881 | Best |
| 2 | 15-1254.00 | Web Developers | .9773 | Best |
| 3 | 15-2041.00 | Statisticians | .9636 | Best |
| 4 | 15-2021.00 | Mathematicians | .9494 | Best |
| 5 | 15-1252.00 | Software Developers | .9398 | Best |

These are the unfiltered interest-only results, not necessarily best entry-level jobs for a particular person, India-specific recommendations, labels for training, or evidence of predictive validity. No test of a deployed software service has been performed.

## 8. Future weighted/hybrid ranking (research-only)

When appropriate, consented and representative career-relevance judgements exist, compare the fixed baseline against skill and goal-aware ranking. Use compatible candidate-level features, not raw incomparable assessment totals. A possible learned policy:

    score(j) = w_interest*f_interest(j)
             + w_skill*f_skill(j) + w_goal*f_goal(j)
             + other feature terms only after construct validation

Define transformations and missingness indicators in the model version; constrain weights where justified, fit on training folds rather than arbitrarily assign percentages, test against interest-only and simple rule baselines. Do not renormalize weights separately per candidate without studying comparability; preserve missingness explicitly. Skills evidence, goals and user-selected constraints are primary candidate features for research. Personality, aptitude and work preferences must first demonstrate incremental benefit, appropriate construct mapping and fairness (not simply correlation with job titles). No use of IPIP or ICAR response datasets for commercial training unless rights and fitness are established.

Possible methods: logistic regression for binary relevance, gradient boosted trees for ranking features, learning-to-rank for graded/ordered labels. Use separate user-held-out train/validation/test splits, prevent target leakage, evaluate out-of-domain occupation and subgroup coverage, and keep a fallback baseline. A separate stage is required for any outcome-prediction claim.

## 9. Evaluation and safeguards

- Scoring tests: all 30 valid values; each score in 0–20; invalid/duplicate response rejected; missing versus zero; fixed ordering; uniform profile; Pearson identical/opposite vectors; boundary values .426/.608/.729; full precision and stable sort.
- Data checks: unique OI rows and code, six complete values, no fabricated scores, valid crosswalk URI, one-to-many handling, no duplicate occupations, missing ESCO mapping, suppressed ratings excluded if relevant, stable results for same snapshot.
- Enrichment: known/explicit-needs/unknown partition sums to essential count, optional skill separated, no evidence inflation, no inappropriate Indian eligibility claims, user-controlled filters resettable.
- Local pilot with qualified career counselors and consented Indian graduates: predefine rating rubric (e.g. 0 irrelevant, 1 worth exploring, 2 highly relevant) with disagreements resolved transparently. Sample candidates from multiple families and score bands to avoid bias toward displayed results. Assess Precision@K, Recall@K (against a defined judged pool only), NDCG@K, coverage, diversity and user relevance; stratify where sample size allows. Review harms and accessibility; neither salary nor job placement alone defines success. Validate assessment interpretation and permission before external release.
- Explanations: display strongest interest dimensions and role evidence, skills already documented and skills to explore; no unsupported causal claim. RAG/LLM can explain authoritative results and create a proposed learning plan using approved sources, but cannot revise correlation, invent qualifications or diagnose personality. Corrections and alternate paths are always available.

## 10. Implementation handoff

**Confirmed implementation architecture:** Career Clarity is a Django app within the shared CareerDON Django project, using the one PostgreSQL database via Django ORM and migrations. Follow the CareerDON project roadmap (sections 7–8 and 12) for modular architecture; the 22 December team decision supersedes its original database choice; no separate backend framework or second database. Implement assessment scoring, occupation repository, candidate matcher, skill evidence mapper, pathway resolver, explanation/report assembler and offline evaluation as ordinary Python service modules within the Django app. Pandas/NumPy handle data and deterministic math; Scikit-learn only where justified. Use Django views/forms/templates, permissions and Chart.js/Matplotlib for reports; expose DRF endpoints in the same Django project only where needed. No pretrained model or separate vector database is required; semantic retrieval, if later pursued, must be reviewed separately without changing the approved stack.

The Django view/form or optional DRF request references participant/profile snapshot ID, program/policy version, authorized assessment attempt IDs, goals, chosen filters and pagination. Django resolves record ownership and organization scope server-side; no client-provided trusted score. The report/view context or optional API response contains status, base and optional filtered list, per occupation ID/title/raw r/fit category, source/version, skill evidence and missingness, pathway status, contextual module references, reason text and policy version. Save reproducible snapshots and permit data minimization/withdrawal policies. Never expose raw sensitive response content to unauthorized counselors or LLM prompts.

Related research/design deliverable: CareerDon_Data_Architecture_and_Feature_Dictionary.md (Django/PostgreSQL-aligned relational data and feature contract). Next finalize MVP and integration boundaries, then implement dataset import via Django management commands, Python scoring and recommendation views/services and optional DRF endpoints in the shared project. The algorithm, thresholds and smoke-test results are unchanged by the switch to PostgreSQL. Verify equivalent imports, full-precision ranking and deterministic tie-breaking on PostgreSQL; the local DB setup is verified but the Career Clarity import/scoring pipeline is not implemented. No training, deployment or final commercial/psychometric clearance is implied.

## Existing research sources
- CareerDon_Future_Expansion_README.md, section 10.
- CareerDon_MiniIP_RIASEC_Research.md, sections 2–6.
- CareerDon_ONET_Dataset_Audit.md; CareerDon_ESCO_Dataset_Audit.md; CareerDon_Crosswalk_NCO_Dataset_Audit.md.
- CareerDon_IPIP50_Instrument_Research.md; CareerDon_IPIP_ICAR_Response_Dataset_Audit.md; CareerDon_WorkValues_Research.md; CareerDon_Aptitude_Assessment_Research.md.
- CareerDon_Career_Clarity_Engine_Summary.pdf, sections 4–10 (earlier architecture proposal, now superseded for technology choices).
- CareerDON – Features, Architecture, Technology Stack & Development Roadmap(2).pdf, sections 7–8 and 12 (original scope and modular-monolith design; database choice superseded by the 22 December team decision).
- Existing reviewed official references: https://www.onetcenter.org/dl_files/IP_Career_Returns.pdf ; https://www.onetcenter.org/license_tools.html ; https://www.onetcenter.org/license_db.html ; https://www.onetcenter.org/dictionary/31.1/csv/ ; https://esco.ec.europa.eu/en/about-esco/escopedia/essential ; https://esco.ec.europa.eu/en/about-esco/escopedia/optional .
