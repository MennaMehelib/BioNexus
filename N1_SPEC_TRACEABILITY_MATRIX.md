# N1 — Spec traceability matrix

**Input files:** `AGENT_INSTRUCTIONS.md` (spec §1–§63), `BIONEXUS_V1_CONSOLIDATED_PLAN.md` (plan), `BIONEXUS_V1_RULE_CARDS.md` (rule cards).  
**Constraint applied:** `PREPROCESSING_DECISION_MAP.md` is not relied on. No U1–U3 data accessed. No project file edited; nothing declared consistent or approved — rows report candidates only.

| spec § | quote (≤20 words) | plan location / rule ID | status |
|---|---|---|---|
| §1 | BioNexus is a bioinformatics platform for assessing whether multiple preprocessed gene-expression datasets can be scientifically harmonized | — (no plan section or rule card restates project identity/core idea) | not addressed |
| §2 | The datasets selected during development are NOT the scope of BioNexus. | Plan §4 (4.1–4.2, dataset lifecycle A→B→U; lines 205–236); rule G-01 (plan §3.2 line 145; rule cards line 10, scope gate per OC-1) | addressed |
| §3 | BioNexus v1 focuses on preprocessed gene-expression matrices. | Plan §2 (2.1–2.8, preprocessing strategy; lines 47–125); rule G-01 | addressed |
| §4 | V1 must support: | Plan §3.2 rule register (G, M, R, N, T, B, J/V groups; lines 143–189); §7.2 M1 scope (lines 337–342) | addressed |
| §5 | Do NOT implement these as v1 requirements: | Plan §7.3 (lines 362–363: "Out of scope for now: ... anything FASTQ, anything microarray except boundary tests"). Covers FASTQ exclusions; RAG / AI-prediction / clinical items of §5 not restated in plan | addressed (partial) |
| §6 | After v1 is stable: | Plan §4.2 (lifecycle stages incl. B and U evaluation; lines 221–233); §7.3 (M2–M6 orientation; lines 362–363) | addressed |
| §7 | Every automatic modification must: be deterministic | Plan §2 (2.2 outcome categories, lines 53–62; 2.6 execution order, lines 89–91); rules G-04 (rule cards line 16, originals preserved), V-02 (line 71, provenance) | addressed |
| §8 | If orientation is unambiguous: AUTO-FIX by creating a derived transposed artifact. | Plan §2.6 (line 91), §7.2 M1 (lines 337–342); rule G-03 (rule cards line 14) | addressed |
| §9 | BioNexus must detect, when possible: raw integer counts, normalized values, TPM | Plan §2.3/§2.4 (lines 63–78); rules R-01 (rule cards line 32), R-02 (33), R-03 (34), R-04 (35), R-05 (36) | addressed |
| §10 | The system must distinguish, when possible, between: linear RPKM/FPKM, log-transformed RPKM/FPKM | Plan §2.2 (R6 inversion, line 71); rules R-02 (rule cards line 33), R-04 (35) | addressed |
| §11 | Detect: Ensembl gene IDs, Entrez Gene IDs, gene symbols, probe IDs | Plan §2.4/§2.6 (gene ID mapping steps); rules N-01 (rule cards line 42), N-02 (43) | addressed |
| §12 | Before integration, datasets must be mapped to a common gene namespace | Plan §2.6 (line 91, step 3); rules N-01 (rule cards line 42), N-02 (43), N-03 (44), N-05 (45) | addressed |
| §13 | Detect whether the expression matrix contains: mRNA/protein-coding features, lncRNA, miRNA | Rule X-02 REJECTED (rule cards line 76: auto-filtering rejected; V1 reports only). No feature-type detection/reporting rule found in plan or rule cards | not addressed |
| §14 | Check: organism, tissue, cell source, disease, healthy/control status | Plan §2.2 (C1–C5 categories, lines 55–62), §2.5 scenario routes P-01–P-16 (lines 95–112); rules M-05 (rule cards line 25), M-06 (26), M-07 (27), J-01, J-02 (71) | addressed |
| §15 | If plaque psoriasis can be reliably identified: isolate the relevant samples | Rule M-06 (rule cards line 26: no subtype inference; "lesional skin" not turned into subtype) | addressed |
| §16 | Tier 1 — Exact matching. Exact string match. | Rules M-01 (rule cards line 21), M-02 (22); plan §3.2 lines 149–150 | addressed |
| §17 | The system must detect: missing metadata, duplicate metadata identifiers, unmatched samples | Plan §2 (metadata steps); rules M-01–M-07 (rule cards lines 21–27) | addressed |
| §18 | Do NOT automatically impute missing expression values in v1. | Rule R-06 (rule cards line 37: complete-case genes, no imputation); plan §2.7 P-14 (line 110) | addressed |
| §19 | Detect genes whose expression is zero across all samples. | Rule R-01 (rule cards line 32: records "ratio of zeros"); rule G-04 (line 16: originals preserved). No dedicated all-zero reporting/deletion rule found | addressed (partial) |
| §20 | Detect: duplicate sample names, duplicate sample IDs, duplicate gene IDs | Rule M-04 (rule cards line 24) | addressed |
| §21 | The system must NOT treat these as directly interchangeable. | Plan §2.2 (C5, line 61), §2.5 (P-05 line 101, P-08 line 104); rule T-07 (rule cards line 57) | addressed |
| §22 | Do NOT apply ComBat-seq to RPKM or FPKM. | CONFLICT: spec §22 line 752 "…only when scientifically justified and with explicit user approval" vs Plan §5.2 lines 258–260 "…only through a rule-defined route that has passed the rule lifecycle" (proposed amendment to §22). Plan §5 (lines 239–290) makes batch correction automatic when eligible | conflicts |
| §23 | Every dataset comparison/project must use exactly one of these states: compatible | Rules J-04 (fixed combination order), J-05 (rule-gap record; rule cards line 71); plan §2.2 outcome categories C1–C5 (lines 55–62) | addressed |
| §24 | Assess at minimum: organism, tissue/cell source, biological condition | Rules J-01 (T/Q/J grading), J-02 (Q checklist; rule cards line 71); rules M-05–M-07 (lines 25–27); plan §2.5 | addressed |
| §25 | If condition and batch are strongly/confounded: WARNING or REQUIRES_MANUAL_REVIEW depending on severity | Rule M-07 (rule cards line 27); plan §2.7 P-11 (line 107); plan §5.3 eligibility condition 3 (line 277) | addressed |
| §26 | Integration means combining compatible datasets into a common gene-by-sample expression matrix. | Plan §2.6 execution order (lines 89–91); rules N-05 (rule cards line 45), V-01 (71) | addressed |
| §27 | Use appropriate diagnostics such as: PCA, RLE where appropriate, study/batch separation | Rule B-01 (rule cards line 62); plan §5 (lines 264–290) | addressed |
| §28 | Batch correction must NEVER be automatic. The user must explicitly approve correction. | CONFLICT: spec §28 lines 917–919 vs Plan §5 title "Batch-correction policy (automatic when eligible)" (line 239) and Plan §5.2 line 258 "When every eligibility condition of an approved rule is met, BioNexus applies it automatically and records it" (proposed amendment to §28 first two sentences) | conflicts |
| §29 | Validation must consider: whether samples remain correctly labeled, whether metadata alignment is preserved | Rules B-01 (rule cards line 62), B-05 (65: structural post-checks, uncorrected matrix kept) | addressed |
| §30 | AUTO-FIX — Use only when the correction is unambiguous and does not change scientific interpretation. | Plan §6.1 (scientific vs technical decisions; lines 294–303), §5 (eligibility-gated automatic correction); rule J-04 (rule cards line 71) | addressed |
| §31 | Always preserve: original uploaded files, original expression matrix, original metadata | Rule G-04 (rule cards line 16: SHA-256, outputs separate, originals read-only) | addressed |
| §32 | Every transformation must record: input file, input checksum, output file | Rule V-02 (rule cards line 71: provenance per derived file — input hash, rule id+version, parameters, software versions) | addressed |
| §33 | Do not store large biological matrices directly inside PostgreSQL. | — (no storage-layer discussion in plan or rule cards) | not addressed |
| §34 | Recommended architecture: Frontend / Simple Web UI, FastAPI, Job Service, BioNexus Core | — (architecture listed as owner task, Plan §6.1 line 301; no component mapping in plan or rule cards) | not addressed |
| §35 | Backend: Python, FastAPI | — (not restated in plan or rule cards) | not addressed |
| §36 | Keep the following conceptual entities distinct: Project, Study, Biological Sample | — (not restated in plan or rule cards) | not addressed |
| §37 | At minimum consider: project, study, biological_sample, file, expression_dataset | — (not restated in plan or rule cards) | not addressed |
| §38 | Potential v1 endpoints: POST /api/projects | — (not restated in plan or rule cards) | not addressed |
| §39 | The final v1 workbook should contain: README, Integrated_Expression, Sample_Metadata | — (Plan §7.3 line 362 lists "Excel export polish" as out of scope for now; M1 excludes export, line 358) | not addressed |
| §40 | You must act as a: Bioinformatics Data Analyst + Scientific Data Engineer + QA/Test Engineer | Plan §6 (division of work; §6.2 Nemotron does extraction/checking, never decides science; lines 292–328) | addressed |
| §41 | Step 1 — Inventory. List all files. | Plan §7.2 M1 (lines 337–342: intake covers inventory through representation); rules G-01–R-06, M-01–M-07, J-01–J-05 cover later steps; §7.3 defers compatibility to M2+ | addressed (partial) |
| §42 | 01_dataset_inventory.md, 02_study_summary.md, 03_expression_analysis.md | — (no report-file naming in plan or rule cards) | not addressed |
| §43 | Every scientific conclusion must contain: Finding, Evidence, Interpretation, Confidence | Plan §1 (evidence labels [M], [E], [O], [H], [P]; line 10); rule card format includes Evidence/assumptions (line 5) | addressed |
| §44 | When determining biological facts, prefer: 1. Original study documentation | Plan source check lines 11–13 cites AGENT_INSTRUCTIONS.md, dataset_sources.md, rule_coverage_update.md, unresolved_scientific_questions.md, VALIDATION_PLAN.md but does not restate the §44 ranked priority | not addressed |
| §45 | When manual review is required, do not simply say: "Manual review required." | Plan §2 (user interaction limited to missing-fact requests; line 114); rules M-02 (rule cards line 22), M-03 (23), R-02 (33), J-05 (71: rule-gap record) | addressed |
| §46 | Use three categories: A. Development datasets, B. Unseen datasets, C. Synthetic edge cases | Plan §4.2 (lifecycle stages 1–7 with gates; lines 221–233); rule cards Tests/Validation fields; plan §3 register "Validation required" column (lines 143–189) | addressed |
| §47 | Do not create a rule merely because one dataset behaved a certain way. | Plan §3.1 status vocabulary (lines 129–138), §3.4 stopping rule (lines 197–201); rule cards header (lines 3–5) | addressed |
| §48 | Technical issue — Example: wrong orientation — Potentially auto-fixable. | Plan §6.1 division of work (scientific vs technical decisions; lines 294–303) | addressed |
| §49 | Prefer: transparent + reproducible + conservative over: fully automatic + opaque | Plan §2 (user interaction limited to F requests; line 114); §5 (eligibility-gated automatic correction) | addressed |
| §50 | For every development stage: 1. Explain the goal. 2. Define inputs. | Plan §4.2 staged lifecycle with gates (lines 221–233); §7 milestones M0–M6 (lines 332–363) | addressed |
| §51 | Stage 1 — Requirements and dataset selection. | Plan §4.2 lifecycle maps to stages; §7 M0–M6 orientation (lines 332–363) | addressed |
| §52 | A stage is complete only when: implementation exists, tests exist, expected behavior is defined | Plan §3.4 stopping rule, deadlines, freeze (lines 197–201); §4.2 gates (lines 221–233) | addressed |
| §53 | Use: clear Python, type hints where useful, modular functions | — (no coding-style rules in plan or rule cards) | not addressed |
| §54 | Never invent biological thresholds casually. | Rules B-01 (rule cards line 62: no cut-offs), B-06 REJECTED numeric threshold (66), J-02 (71: no score); plan §5.3 line 284 "no cut-off is invented" | addressed |
| §55 | Do NOT train an AI model to decide whether datasets are scientifically compatible in v1. | Plan §6.2 (Nemotron never decides science; lines 319–320) but does not restate the §55 v1 AI-training prohibition | not addressed |
| §56 | A user should be able to reproduce a result from: original inputs, checksums, parameters | Rules G-04 (rule cards line 16: SHA-256), V-02 (71: provenance); plan §7.2 AC1/AC2 (lines 348–349: hash-locked fixtures, byte-identical originals) | addressed |
| §57 | Whenever we discover something important about a dataset, do not leave the knowledge only in chat. | Plan §8 decision register (OD-1–OD-5; lines 370–385) covers recording decisions, but §57's general documentation rule is not restated | not addressed |
| §58 | Do NOT start coding immediately. First respond with: ## Dataset Intake Summary | Plan §6.2 Nemotron tasks (lines 309–318); §7.2 M1 intake (lines 337–342) | addressed |
| §59 | Classify it as: AUTO-FIX, WARNING, REQUIRES_MANUAL_REVIEW, INCOMPATIBLE | Plan §3.4 (defect → new rule; lines 197–200), §6.3 (reject/fix logged in register; line 326); rules J-04/J-05 (rule cards line 71) | addressed |
| §60 | Use explicit labels: ASSUMPTION, OPEN QUESTION, REQUIRES VERIFICATION | Plan §1 uses different evidence labels [M], [E], [O], [H], [P] and [NV] (line 10); §60 labels not restated | not addressed |
| §61 | The final BioNexus v1 product should allow a user to: 1. Create an integration project. | Plan §7 milestones M0–M6 map to product goal (lines 332–363) | addressed |
| §62 | Do not optimize for making every dataset integrate. | Plan §2.1 (declare non-integrable when no valid route; lines 49–51); §5.3 eligibility constraints (lines 273–281) | addressed |
| §63 | When a decision has biological consequences: explain it, show the evidence, give the alternatives | Plan §6 (division of work; Nemotron reports candidates, never decides science; lines 319–328) | addressed |

**Summary:** 63 of 63 spec sections present. Status counts: addressed 46, not addressed 15, conflicts 2 (§22 and §28, both concerning Plan §5's proposed shift from explicit user approval to eligibility-gated automatic execution). All "not addressed" rows are listed above for review.
