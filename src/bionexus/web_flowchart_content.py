"""Beginner-friendly bilingual (Arabic + English) educational guide & verified traceability for the BioNexus Scientific Flowchart."""

from __future__ import annotations

# Verified status categories shown across the pipeline.
IMPLEMENTATION_SUMMARY = (
    ("Implemented (Core)", "active", "Pinning, SP-C/SP-P/SP-T preparation, J-01/J-02/J-04 compatibility, clique planning, integration build, V-01, verify_run, XLSX/ZIP/HTML export."),
    ("Optional (User-Triggered)", "info", "Auto-Discover GEO/SRA evidence lookup and standalone M1 intake check."),
    ("Conditional / Gated", "warn", "ComBat-seq batch correction (B-01..B-04 / B-05: gated off by default; requires verified raw integer counts in SP-C); T-02 R5 closure (requires quantifier_family)."),
    ("Deferred / Rejected", "bad", "TPM-to-count inversion (T-04/R-04 rejected); count-to-TPM effective-length bridge (T-05), constant-sum inference (R-03), custom non-human namespaces (N-04) deferred beyond V1."),
)

# Parent stage learning blocks (all 9 workflow/pipeline stages, Sections A-I).
STAGE_LEARNING: dict[str, dict] = {
    "inputs": {
        "title": "1. Pin Study Inputs & Structural Check",
        "arabic_summary": (
            "في هذه المرحلة يقوم المستخدم برفع جدول التعبير الجيني (gene-expression matrix) وجدول بيانات العينات (sample metadata) لكل دراسة بشكل مستقل داخل Study Card منفصلة، "
            "مع تحديد ملف المرجع الجيني البشري المثبّت (pinned GRCh38 annotation). يقوم BioNexus بحفظ الملفات الأصلية كما هي دون أي تعديل، ويحسب بصمة SHA-256 لكل ملف، "
            "ويتأكد أن أعمدة العينات في المصفوفة تطابق أسماء العينات في الـ metadata الخاصة بتلك الدراسة فقط. "
            "ملاحظة مهمة: نجاح الرفع وحده لا يعني القبول العلمي؛ فالفحص الفعلي لهيكل المشروع والملفات يتم لاحقاً عبر load_project عند تشغيل التقييم أو الدمج."
        ),
        "why": (
            "Prevent cross-study sample confusion, detect truncated or mismatched tables early, and guarantee bit-for-bit input immutability before any scientific calculation runs."
        ),
        "inputs": (
            "1) Gene-expression matrix per study (.tsv, .csv, or .tsv.gz; genes in rows, samples in columns), "
            "2) Sample metadata table per study (requiring sample_id, tissue, condition columns), "
            "3) Pinned human reference annotation (default verified GRCh38 release or custom SHA-256 pinned TSV), "
            "4) Optional approved metadata decision JSON (bionexus.decision_artifact.v1) and optional J-02 claims JSON."
        ),
        "internal": (
            "BioNexusWebService.upload_file validates safe filenames, computes raw byte digests via _write_immutable, stores files under inputs/<slot>/ without altering bytes, "
            "and runs inspect_uploaded_study to inspect numeric tokens, namespace hints, and sample overlap (_compute_sample_matching_summary) strictly inside that study. "
            "On every engine run, load_project validates the bionexus.project.v1 schema, verifies every file's SHA-256 against its pinned digest (and checks approved metadata decisions via apply_metadata_decisions without rewriting the original metadata), and constructs immutable StudyUpload objects."
        ),
        "outputs": (
            "Actual artifacts: immutable files under session inputs/, Study Card state (matrix_sha256, metadata_sha256, sample_matching_summary), and run_manifest.json input pins. "
            "No integrated expression matrix or compatibility verdict is produced here."
        ),
        "concepts": (
            ("Gene-expression matrix", "A table where each row is a gene feature, each column is a biological sample, and each cell measures expression level or read count."),
            ("Sample ID & metadata matching", "Linking each matrix column name (e.g., GSM6547563) to a row in that study's metadata so tissue and condition labels are unambiguous."),
            ("GRCh38 annotation & SHA-256", "The human reference gene catalog used to align gene identifiers, paired with a SHA-256 cryptographic fingerprint proving the file bytes were never altered."),
        ),
        "outcomes": (
            ("Ready / Pinned", "active", "Matrix, metadata, and reference are readable and SHA-256 verified.", "Proceed to optional Source Discovery or Compatibility Assessment."),
            ("Incomplete Study", "warning", "Matrix or metadata is missing or sample IDs do not match.", "Upload the missing file or adjust sample_column mapping on that Study Card."),
            ("Refused / Failed", "bad", "File corrupt, empty, path traversal, or SHA-256 pin mismatch in load_project.", "Replace the broken file or verify the pinned project manifest."),
        ),
        "example": (
            "Illustrative example (not actual run results): Study A and Study B both label their first sample 'Sample_1'. "
            "Because each Study Card keeps its own metadata_path and sample_matching_summary, Study A's 'Sample_1' (lung, tumor) is never mixed with Study B's 'Sample_1' (lung, normal)."
        ),
        "viva_qa": (
            (
                "Why does BioNexus require SHA-256 hashes on every input matrix and metadata file?",
                "To guarantee scientific reproducibility and auditability: if a single byte changes after upload or between assessment and integration, verify_run or load_project immediately detects the mismatch and fails closed.",
                "عشان نضمن إن الملفات الأصلية ما اتعدلتش ولا بايت واحد بين وقت الرفع ووقت التحليل أو المراجعة.",
            ),
            (
                "Why does a successful upload not automatically mean the study is admitted?",
                "Uploading only stores and inspects raw file structure; scientific admission depends on the chosen target space (SP-C, SP-P, or SP-T) during preparation.",
                "الرفع بيتأكد من سلامة الملف لكن القبول العلمي بيعتمد على نوع البيانات ومساحة الدمج المختارة.",
            ),
        ),
        "implementation_status": "Implemented (Core)",
        "trace": {
            "modules": (
                ("web.py", ("upload_file", "preview_study", "run_study_intake", "create_study", "remove_study")),
                ("engine/project.py", ("load_project", "apply_metadata_decisions")),
                ("engine/discovery/inspect.py", ("inspect_uploaded_study", "inspect_metadata_file")),
            ),
            "rules": ("M-01", "M-03", "N-01", "G-02"),
            "tests": ("test_multi_study_cards_independent_pairing_and_provenance", "test_web_ui_upload_and_path_traversal_refusal", "test_invalid_project_is_refused_and_leaves_no_output"),
            "artifacts": ("session.json", "inputs/<slot>/<filename>", "run_manifest.json (input pins)"),
        },
    },
    "evidence": {
        "title": "2. Review Source Evidence & Scale Verification",
        "arabic_summary": (
            "هذه المرحلة اختيارية (Optional) ويبدأها المستخدم عبر زر Auto-Discover GEO/SRA Evidence. "
            "تقوم الأداة بالبحث في مصادر رسمية مثل NCBI GEO وSRA باستخدام رقم الدراسة (GSE) وبصمة SHA-256 للمصفوفة المرفوعة. "
            "إذا اكتشف النظام أن الملف المرفوع يطابق ملفاً رسمياً على NCBI GEO بمقياس تعبير مختلف عن اختيار المستخدم — مثلاً المستخدم اختار Raw Counts بينما الملف الرسمي هو TPM — يظهر قسم Detected Data Information / Representation Mismatch "
            "ليطلب من المستخدم الاختيار بوضوح بين استخدام النوع المكتشف أو مراجعة الملف، دون أن يغير النظام إعلان المستخدم بصمت. وإذا لم يتوفر مصدر موثوق، تبقى المعلومة unknown دون افتراض خطأ."
        ),
        "why": (
            "Catch mislabeled expression units (such as TPM declared as raw counts) using cryptographic byte matching to authoritative repositories rather than brittle numeric heuristics."
        ),
        "inputs": (
            "Matrix SHA-256 digest, filename, extracted GSE/BioProject accessions, user's declared representation (or 'unknown'), and optional network/local GEO cache directories."
        ),
        "internal": (
            "BioNexusWebService.discover_session_evidence calls discover_geo_sra_for_study and verify_ncbi_rnaseq_counts_scale in engine/discovery/geo_sra.py. "
            "It checks FORBIDDEN_ACCESSIONS, fetches or reads cached GEO series_matrix, SRA runinfo, and conditional SRA READ_SPEC XML, and compares uploaded matrix SHA-256 against authoritative NCBI rnaseq_counts checksums. "
            "If an unambiguous SHA-256 match disagrees with user declaration, it populates st['representation_review'] (status='mismatch') and sets policy_triggers['scale_contradicted']=True. "
            "Calling resolve_representation with action='confirm' writes st['representation_resolution'], updates st['representation'] and j02_claims, clears scale_contradicted, and bumps representation_revision so stale runs clear."
        ),
        "outputs": (
            "discovery_provenance dict, updated j02_claims (source_verified vs unavailable), optional representation_review prompt card, or representation_resolution audit record."
        ),
        "concepts": (
            ("Authoritative verification vs heuristic guessing", "BioNexus never guesses TPM vs counts from decimal places alone; it requires cryptographic SHA-256 match to NCBI/source metadata or explicit user confirmation."),
            ("Missing evidence is not incompatibility", "If NCBI GEO cannot verify a file or metadata fields are missing, BioNexus marks them unavailable rather than calling the study incompatible."),
        ),
        "outcomes": (
            ("Source Verified", "active", "Uploaded matrix SHA-256 matched an authoritative file cleanly.", "Scale and method claims attach to study provenance."),
            ("Mismatch Detected", "warning", "Authoritative source scale differs from user declaration.", "User chooses Confirm detected representation or Keep declaration (stays flagged)."),
            ("Uncertain / Unavailable", "warning", "No unambiguous authoritative match found or conflicting source labels exist.", "No silent confirmation allowed; review file or provide user declaration."),
        ),
        "example": (
            "Illustrative example (not actual run results): You upload a GEO file and accidentally select 'counts'. "
            "Auto-Discover compares its SHA-256 against NCBI GEO rnaseq_counts, confirms the exact bytes belong to the *_norm_counts_TPM file, shows the NCBI URL, and lets you switch to TPM cleanly."
        ),
        "viva_qa": (
            (
                "Why doesn't BioNexus silently auto-correct a mislabeled file from TPM to counts?",
                "Silent overrides violate provenance integrity. BioNexus shows the exact declared value, detected value, SHA-256 proof, and clickable source URL so the researcher makes an explicit, audited decision.",
                "التغيير الصامت يفقد الشفافية العلمية؛ النظام بيعرض الدليل والرابط والـ SHA-256 ويخلي الباحث يختار.",
            ),
            (
                "What happens if network access is disabled or GEO has no processed checksum for a study?",
                "Evidence status stays unavailable or uncertain; BioNexus never fabricates provenance and handles missing evidence transparently under J-02.",
                "تظل الحالة غير متوفرة بدون تلفيق أدلة، ولا يتم اعتبار نقص المعلومة تعارضاً تلقائياً.",
            ),
        ),
        "implementation_status": "Optional (User-Triggered)",
        "trace": {
            "modules": (
                ("web.py", ("discover_session_evidence", "resolve_representation")),
                ("engine/discovery/geo_sra.py", ("discover_geo_sra_for_study", "verify_ncbi_rnaseq_counts_scale", "parse_series_matrix_bytes")),
                ("engine/discovery/claim_builder.py", ("build_j02_claims_from_discovery",)),
            ),
            "rules": ("R-02", "J-02", "T-07"),
            "tests": ("test_cancel_then_confirm_preserves_bytes_and_reruns_the_engine", "test_uncertain_or_conflicting_evidence_requires_review", "test_representation_review_includes_rich_source_fields"),
            "artifacts": ("session.json (representation_review, representation_resolution, discovery_provenance)",),
        },
    },
    "prepare": {
        "title": "3. Target Space Dispatch & Per-Study Preparation",
        "arabic_summary": (
            "هنا تبدأ المعالجة العلمية الفعلية في الخلفية! حسب الهدف الذي اختاره المستخدم (SP-C أو SP-P أو SP-T)، يقوم محرك التوزيع run_space_project بإرسال كل دراسة إلى وحدة التحضير المناسبة. "
            "في كل دراسة منفردة، يتم فحص نوع القيم (أرقام صحيحة فقط أم كسور عشرية، وجود قيم سالبة أو NA)، مطابقة أسماء العينات مع الـ metadata، توحيد معرفات الجينات (gene ID mapping) مقابل المرجع GRCh38 (قواعد N-01/N-02/N-03)، "
            "وتطبيق التحويل الرياضي المسموح لكل دراسة على حدة مثل T-01 في SP-P أو T-02 إغلاق RPKM/FPKM إلى TPM داخل نطاق جينات الدراسة نفسها (study-own-universe closure). "
            "أي دراسة تفشل هنا تُستبعد مع توثيق السبب في exclusions.tsv ولا تتوقف بقية الدراسات المؤهلة."
        ),
        "why": (
            "Different expression units obey incompatible mathematical assumptions. Preparing each study strictly within its admissible space ensures fractional counts are never rounded into integers and TPM values are never inverted back into counts."
        ),
        "inputs": (
            "Validated StudyUpload objects, target space ('SP-C', 'SP-P', or 'SP-T'), declared/verified representations, quantifier_family (for R5 T-02), id_namespace, and PinnedAnnotation."
        ),
        "internal": (
            "run_space_project in engine/run.py dispatches each study sequentially to: "
            "prepare_spc_study (engine/spc.py) requiring strict non-negative int64 counts with no closure or log scaling; "
            "prepare_spp_study (engine/spp.py) preparing raw counts, estimated_counts, or CPM to linear CPM via T-01 (and rejecting all-R1 raw count cohorts from SP-P); "
            "or prepare_spt_study (engine/spt.py) verifying TPM printed-precision closure (_close_r4), converting eligible R5 FPKM/RPKM via _t02 (requiring documented quantifier_family), or preserving unknown-scale values verbatim under Exploratory LIMITATION when permitted. "
            "Gene IDs pass through map_ids / map_entrez_ids (engine/mapping.py) and many-to-one aggregation rules (N-03 step 3 sum vs block)."
        ),
        "outputs": (
            "Per-study StudyRun objects (status='admitted' or 'excluded'), retained sample lists, mapped canonical expression arrays in memory, T-01/T-02 closure records, and serialized study_runs.json + study-level rows in exclusions.tsv."
        ),
        "concepts": (
            ("Raw vs Estimated Counts", "Raw counts (R1) are exact non-negative integers from counting aligned reads per gene; estimated counts (R2, e.g., RSEM/Salmon) can be decimals and must NOT be rounded into SP-C."),
            ("TPM, FPKM, RPKM, and CPM", "CPM scales only by sequencing depth; RPKM/FPKM divide by depth and gene length independently per sample; TPM divides by gene length first and then scales each sample to sum to 1,000,000."),
            ("SP-C, SP-P, SP-T", "Three separated integration spaces: SP-C (exact uncorrected int64 counts), SP-P (log2(CPM + c_P) for count-compatible data), and SP-T (log2(TPM + c_T) for length-normalized data)."),
            ("Gene ID harmonization (N-01..N-03)", "Mapping Ensembl IDs, HGNC symbols, or Entrez IDs to one canonical GRCh38 identifier space while handling ambiguous or duplicate IDs deterministically."),
        ),
        "outcomes": (
            ("Admitted", "active", "All space, value, sample-metadata, and gene-mapping rules passed (or passed with non-blocking caveats).", "Study enters pairwise compatibility assessment."),
            ("Excluded (Blocked / Failed / Need Fact)", "bad", "Wrong representation for space (e.g., TPM in SP-C, negative decimals in SP-T, missing quantifier_family for FPKM/RPKM, zero mapped genes).", "Recorded in study_runs.json & exclusions.tsv; other studies still proceed."),
            ("Exploratory Unknown-Scale Limitation", "warning", "In SP-T, if scale is unavailable after discovery, values stay verbatim with explicit R_UNK limitation.", "Proceeds only under Exploratory Analysis scope with warnings."),
        ),
        "example": (
            "Illustrative example (not actual run results): Study A provides raw integer counts and Study B provides TPM. "
            "If you choose SP-T, Study B is admitted for TPM closure, while Study A is excluded with T-05/unsupported count-to-TPM bridge — BioNexus never guesses gene lengths to invent TPM from counts."
        ),
        "viva_qa": (
            (
                "Why does BioNexus refuse to round estimated counts into raw integer counts for SP-C?",
                "Estimated counts are probabilistic isoform-level allocations, not discrete integer read counts (E2 vs E1). Rounding destroys provenance and violates integer count model assumptions.",
                "الكسور في estimated counts جاية من تقدير إحصائي، وتقريبها لأرقام صحيحة بيشوه البيانات ويغير معناها الإحصائي.",
            ),
            (
                "Why does T-02 perform FPKM/RPKM-to-TPM closure over each study's own uploaded gene universe?",
                "Converting before gene intersection preserves the exact denominator of the original expression distribution measured in that study rather than distorting sums with genes missing in another study.",
                "الإغلاق بيتم على جينات كل دراسة الأول قبل التقاطع عشان ما تتغيرش النسب بسبب الجينات اللي مش مشتركة مع دراسة تانية.",
            ),
        ),
        "implementation_status": "Implemented (SP-C / SP-P / SP-T) · Conditional T-02 · Deferred T-05/R-03/N-04",
        "trace": {
            "modules": (
                ("engine/run.py", ("run_space_project",)),
                ("engine/spc.py", ("prepare_spc_study",)),
                ("engine/spp.py", ("prepare_spp_study",)),
                ("engine/spt.py", ("prepare_spt_study", "_t02", "_close_r4")),
                ("engine/mapping.py", ("map_ids", "map_entrez_ids")),
            ),
            "rules": ("T-01", "T-02", "T-04", "T-05", "T-07", "R-02", "R-03", "R-05", "R-06", "N-01", "N-02", "N-03", "N-05"),
            "tests": ("test_spt_t02_harmonized_mixed_scales_and_safeguards", "test_T_07_N_combat_seq_and_non_linear_representations_refused", "test_missing_quantifier_family_excludes_r5_study"),
            "artifacts": ("study_runs.json", "exclusions.tsv"),
        },
    },
    "pairs": {
        "title": "4. Pairwise Compatibility Assessment (T / Q / J)",
        "arabic_summary": (
            "بعد تجهيز الدراسات المقبولة، يقوم BioNexus بمقارنة كل زوج من الدراسات (pairwise comparison) عبر 3 أبعاد علمية منفصلة تماماً: "
            "T (التوافق التقني والتركيبي مثل نفس المساحة ونفس المرجع ووجود أنسجة وجينات مشتركة)، "
            "Q (المقارنة الكمية عبر قائمة J-02 مثل اختلاف أدوات القياس أو غياب معلومات المعالجة)، "
            "و J (صلاحية الاستدلال الإحصائي المشترك مثل تداخل الظروف مع الدراسة M-07 confounding وتداخل المتبرعين M-05). "
            "تذكّر: نقص بيانات تقنية غير متعارضة لا يُعد عدم توافق تلقائي؛ وفي حال نجاح تحويل T-02 بين FPKM وRPKM وعدم وجود تناقض فعلي، يوثق النظام عدم التأكد كـ Limitation ويسمح بالاستمرار."
        ),
        "why": (
            "A single binary 'compatible/incompatible' label hides crucial scientific distinctions: two datasets can be technically mergeable (T) while carrying quantitative caveats (Q) or complete study-condition confounding (J)."
        ),
        "inputs": (
            "Admitted StudyRun objects (canonical genes, tissues, conditions, closures, N-03 decisions) and J-02 component claims + policy triggers."
        ),
        "internal": (
            "all_pairs in engine/compat.py generates every pair of admitted studies and invokes assess_pair. "
            "assess_pair builds _build_policy_context (checking scale verification, contradictions, SP-C counting semantics, and spt_t02_harmonized_mixed_scales), evaluates every J-02 v0.3 component via evaluate_j02_v03_component (src/bionexus/j02.py), "
            "grades J-01 (T, Q, J separately) via grade_j01 (engine/integrate.py), evaluates M-07 study_condition_structure and M-05 donor overlap, and returns a PairAssessment with a State (compatible, compatible_with_warnings, requires_manual_review, or incompatible) and passes_integration_gate boolean."
        ),
        "outputs": (
            "compatibility.json (all pair records, J-01 grades, J-03 L1-L6 structured limitations) and questions.json (ranked actionable unlock questions via _questions & samples_unlocked_by_pairs)."
        ),
        "concepts": (
            ("T vs Q vs J separation", "T = Technical admissibility (can bytes/genes/tissues structurally join?); Q = Quantitative comparability (were scales and methods equivalent?); J = Joint inference suitability (are conditions unconfounded across studies?)."),
            ("Confounding (M-07)", "Occurs when all cases come from Study A and all controls from Study B, making biological difference indistinguishable from technical study batch effects."),
            ("Missing evidence policy", "Unknown metadata alone does not force incompatibility or manual review when T-02 succeeds cleanly and no material contradiction exists."),
        ),
        "outcomes": (
            ("Compatible", "active", "All structural, J-02 method, and tissue checks pass cleanly.", "Compatibility edge opens without quantitative warnings."),
            ("Compatible with Warnings", "warning", "Edge opens (passes_integration_gate=True) with documented J-02/J-03 limitations (e.g., FPKM+RPKM T-02 harmonization or missing non-conflicting metadata).", "Group planning can include this pair cleanly."),
            ("Needs Manual Review", "warning", "Unresolved material difference or unverified critical requirement (e.g., conflicting effective_length_class or missing T-02 provenance).", "Gate stays closed; ranked question explains what resolves it."),
            ("Incompatible", "bad", "Hard blocker: different target spaces, no shared tissue, zero shared genes, or scale contradiction.", "Gate stays closed for this pair."),
        ),
        "example": (
            "Illustrative example (not actual run results): Study A (FPKM, lung) and Study B (RPKM, lung) both complete T-02 closure, share 19,000 genes, and lack upstream quantification_approach text. "
            "BioNexus assigns T='conditional', Q='conditional', J='not_suitable' (if conditions are study-confounded), opens the gate as compatible_with_warnings, and documents the effective-length limitation."
        ),
        "viva_qa": (
            (
                "What is the difference between T, Q, and J in BioNexus?",
                "T checks technical structure (same space, GRCh38 annotation, shared tissue/genes); Q checks quantitative comparability of numbers across pipelines; J evaluates joint statistical suitability such as M-07 study-condition confounding. High technical compatibility never implies biological equivalence.",
                "T بتقيس التوافق التقني، Q بتقيس مقارنة القيم رقمياً، وJ بتقيس صلاحية الاستدلال الإحصائي زي الـ confounding. كل واحد منفصل عن التاني.",
            ),
            (
                "How does BioNexus treat missing technical metadata such as unknown quantification_approach on FPKM + RPKM pairs?",
                "Under owner-approved policy, missing non-contradictory provenance is recorded honestly as unavailable with a quantitative limitation rather than blocking safe exploratory integration when T-02 verification succeeds.",
                "نقص المعلومة لوحده مش بيمنع الدمج الآمن طالما التحويل T-02 سليم ومافيش تناقض فعلي، لكن النظام بيسجل إن المعلومة unavailable كـ limitation.",
            ),
        ),
        "implementation_status": "Implemented (Core J-01 / J-02 v0.3 / J-03 / J-04 / M-07)",
        "trace": {
            "modules": (
                ("engine/compat.py", ("all_pairs", "assess_pair", "_build_policy_context", "_has_verified_t02_conversion", "samples_unlocked_by_pairs")),
                ("j02.py", ("evaluate_j02_v03_component",)),
                ("engine/integrate.py", ("grade_j01", "study_condition_structure", "assess_donor_overlap")),
            ),
            "rules": ("J-01", "J-02", "J-03", "J-04", "M-05", "M-07"),
            "tests": ("test_spt_t02_harmonized_mixed_scales_and_safeguards", "test_J_01_E_q_conditional_remains_separate_from_j_suitable", "test_M_07_N_partial_or_complete_confounding_detected"),
            "artifacts": ("compatibility.json", "questions.json"),
        },
    },
    "plan": {
        "title": "5. Eligible Group Planning & Assessment Gate",
        "arabic_summary": (
            "يستخدم BioNexus الأزواج المفتوحة (open compatibility edges) لبناء مجموعات متوافقة كلياً (cliques) عبر خوارزمية plan_groups، بحيث تكون كل دراسات المجموعة متوافقة مع بعضها وتتقاسم نسيجاً واحداً وجينات مشتركة. "
            "إذا استُبعدت دراسة واحدة بسبب تناقض، لا يمنع ذلك استمرار المجموعة المؤهلة من باقي الدراسات (Eligible subset). "
            "هنا أيضاً يتفرع المسار حسب طلب المستخدم: في وضع التقييم (Assessment Only) يتوقف النظام عند كتابة الخطط والأبعاد المخططة (Planned) دون بناء أي مصفوفة حقيقية أو تشغيل V-01."
        ),
        "why": (
            "Pairwise compatibility is not automatically transitive across 3+ studies (two pairs might share different tissues). Exact clique search and common-tissue intersection ensure every planned group is globally coherent, and separating 'assess' from 'integrate' lets researchers preview feasibility safely."
        ),
        "inputs": (
            "All PairAssessment objects (passes_integration_gate edges), per-study admitted tissue/gene sets, target space, and run mode ('assess' or 'integrate')."
        ),
        "internal": (
            "plan_groups in engine/compat.py runs exact Bron-Kerbosch clique enumeration (_bron_kerbosch) on open pairwise edges (refusing > 20 admitted studies rather than approximating), "
            "checks common tissues and shared mapped genes via group_metrics, and ranks eligible groups by sample count, shared genes, group size, and deterministic IDs. "
            "run_space_project attaches group-level J-01/J-03 records. If mode == 'assess' or no eligible group exists, execution bypasses build_group and writes only planning & diagnostic files."
        ),
        "outputs": (
            "groups.json (planned_groups, group_exclusions, failed group reasons), summary.planned_groups, and Assessment-Only outputs (compatibility.json, report.md) — NO integrated_matrix.tsv and NO V-01 validation."
        ),
        "concepts": (
            ("All-pairs clique", "A subset of studies where every pair inside the group has an open compatibility gate and shares at least one common tissue and common mapped gene."),
            ("Planned vs Actual dimensions", "Assessment Mode reports 'Planned' sample and gene counts from set intersection without materializing a combined matrix file."),
            ("Eligible subset progression", "If Study C fails admission or contradicts Study A/B, BioNexus still allows eligible Studies A+B to form a valid group when rules permit."),
        ),
        "outcomes": (
            ("Eligible Group Found (Assessment)", "active", "At least one compatible clique qualifies; mode='assess' stops cleanly after planning.", "No matrix built; user can review warnings/planned counts and proceed to Integration."),
            ("Eligible Subset Only", "warning", "One or more studies were excluded/unlinked while a valid subset qualified.", "Subset proceeds; excluded studies are documented with unlock questions."),
            ("No Eligible Group (Blocked)", "bad", "Zero qualifying cliques exist (or > 20 admitted studies for exact solver).", "Integration is blocked; no matrix is built."),
        ),
        "example": (
            "Illustrative example (not actual run results): Study A (lung), Study B (lung), and Study C (liver) are uploaded. "
            "Even if Study C passes individual M1 checks, plan_groups excludes C from the lung clique and plans a 2-study eligible group G1 (A + B) on shared lung samples."
        ),
        "viva_qa": (
            (
                "Why is 'Assessment Only' strictly separated from 'Integration'?",
                "Assessment Only evaluates compatibility and computes planned group dimensions without generating an integrated_matrix.tsv or running V-01. Users must explicitly run Integration to create a validated matrix artifact.",
                "التقييم بس بيفحص التوافق ويحسب الأبعاد المتوقعة (Planned) من غير ما يبني مصفوفة ولا يتخطى فحص V-01.",
            ),
            (
                "If one study in a 3-study upload has a conflict, does BioNexus fail the entire project?",
                "No. When two studies form a valid all-pairs clique with common tissue and shared genes, BioNexus admits that eligible subset and documents why the third study was excluded.",
                "لأ، لو في دراستين متوافقتين مع بعض، BioNexus بيكمّل بيهم كـ Eligible subset ويوثق سبب استبعاد الدراسة التالتة.",
            ),
        ),
        "implementation_status": "Implemented (Exact Clique Planner, Limit <= 20 Studies)",
        "trace": {
            "modules": (
                ("engine/compat.py", ("plan_groups", "_bron_kerbosch", "group_metrics")),
                ("engine/integrate.py", ("group_space", "build_j03_limitations")),
                ("engine/run.py", ("run_space_project",)),
            ),
            "rules": ("J-01", "J-03", "M-04"),
            "tests": ("test_assess_mode_builds_no_matrix_but_plans_groups", "test_f10_subgroups_found_when_full_clique_shares_no_tissue", "test_web_ui_material_contradiction_blocks_affected_study_while_eligible_subset_integrates"),
            "artifacts": ("groups.json", "run_manifest.json (planned_groups)", "report.md"),
        },
    },
    "build": {
        "title": "6. Matrix Integration Build & Guarded Operations",
        "arabic_summary": (
            "يتم الدخول هنا فقط عند اختيار Integration مع وجود مجموعة مؤهلة (Eligible group). تقوم الدالة build_group بأخذ الجينات المشتركة والمرتبة بين كل دراسات المجموعة (shared-gene intersection) "
            "وأعمدة العينات التابعة للنسيج المشترك فقط، مع تمييز اسم كل عينة برقم دراستها (study-qualified IDs). "
            "في SP-C تبقى الأعداد الصحيحة int64 كما هي دون تغيير؛ وفي SP-P وSP-T يُطبق التحويل اللوغاريتمي المشترك log2(value + offset). "
            "لا يتم أبداً ملء القيم المفقودة بالأصفار (no zero-fill/imputation)، ولا تطبيق ComBat-seq / تصحيح الدُفعات (batch correction stays disabled by default in V1)."
        ),
        "why": (
            "Prevent missing genes from silently becoming fake zeros, preserve study provenance on every column, apply uniform scale transforms only inside compatible spaces, and keep optional batch correction gated."
        ),
        "inputs": (
            "Admitted StudyRun matrices & retained sample metadata in the planned clique, shared canonical gene intersection, target space, and positive finite log offset (c_T or c_P)."
        ),
        "internal": (
            "run_space_project invokes integrate_group (engine/integrate.py), which calls build_group. "
            "build_group intersects mapped gene sets across all member studies (never zero-filling unmeasured genes), filters metadata to common tissues, qualifies sample column headers (Study::Sample), checks offset positivity (_check_offset), preserves exact int64 arrays in SP-C or computes log2_offset(linear_values, offset) in SP-P/SP-T. "
            "Batch correction (B-01..B-04 / ComBat-seq) remains disabled by default and gated to verified raw integer count paths; validate_corrected_matrix checks corrected candidates if ever invoked without replacing the uncorrected primary matrix."
        ),
        "outputs": (
            "Candidate files per group under groups/<gid>/: integrated_matrix.tsv, presence_table.tsv, sample_ledger.tsv, group_exclusions.tsv, and offset_sensitivity.json (for log spaces)."
        ),
        "concepts": (
            ("Shared-gene intersection", "Keeping only genes present in every member study; avoids inventing zeros for unmeasured genes."),
            ("Shared log2(x + c) transform", "Compresses wide RNA-seq dynamic range using a positive offset c so zeros stay finite (log2(0 + 1) = 0)."),
            ("Batch effects & ComBat-seq gating", "Technical study-to-study shifts remain visible in exploratory matrices; ComBat-seq is strictly gated and disabled by default in V1 because it requires verified raw integer counts."),
        ),
        "outcomes": (
            ("Candidate Matrix Written", "active", "Combined matrix and group ledger files were written cleanly.", "Passes immediately to V-01 mathematical verification."),
            ("Group Execution Blocked / Aborted", "bad", "Offset invalid or group-level constraint failed.", "Aborts group build; no validated matrix emitted."),
            ("Skipped (Assessment Only)", "skipped", "Mode was 'assess' or no eligible group qualified.", "Skips build_group cleanly without creating matrix files."),
        ),
        "example": (
            "Illustrative example (not actual run results): Study A measures TP53 and EGFR (5 samples); Study B measures EGFR and MYC (4 samples) in lung. "
            "The integrated matrix contains only the 1 shared gene row (EGFR) across all 9 study-qualified sample columns — TP53 and MYC are logged in group_exclusions.tsv instead of zero-filled."
        ),
        "viva_qa": (
            (
                "Why doesn't BioNexus use a union of all genes and fill missing genes with zero?",
                "An unmeasured gene is missing information, not zero expression; zero-filling injects artificial dropouts and biases downstream clustering and PCA.",
                "الجين اللي مش متقاس معناه معلومة مش موجودة مش صفر، وتعويضه بصفر بيبوظ التحليل.",
            ),
            (
                "Why is ComBat-seq / batch correction disabled by default in V1, and when is it permitted?",
                "Automatic batch correction can remove real biology when condition and study are confounded (M-07) and ComBat-seq specifically requires verified raw integer counts (SP-C) — never TPM/FPKM/fractional values.",
                "تصحيح الدفعات لو اشتغل تلقائياً مع وجود confounding ممكن يمسح الفروق البيولوجية، كمان ComBat-seq لازم له raw integer counts حقيقية.",
            ),
        ),
        "implementation_status": "Implemented (Uncorrected Matrix) · Batch Correction Gated (B-01..B-04)",
        "trace": {
            "modules": (
                ("engine/integrate.py", ("build_group", "integrate_group", "_check_offset", "validate_corrected_matrix")),
                ("engine/_num.py", ("log2_offset", "close_column")),
                ("engine/run.py", ("run_space_project",)),
            ),
            "rules": ("T-03", "M-03", "B-03", "B-05"),
            "tests": ("test_spc_exact_integer_beyond_float64_precision_end_to_end", "test_f1_v01_uses_row_positions_for_na_rows", "test_B_05_P_valid_corrected_matrix_passes_while_keeping_uncorrected_primary"),
            "artifacts": ("integrated_matrix.tsv", "presence_table.tsv", "sample_ledger.tsv", "group_exclusions.tsv", "offset_sensitivity.json"),
        },
    },
    "validate": {
        "title": "7. Matrix Mathematical Validation (V-01)",
        "arabic_summary": (
            "وجود ملف integrated_matrix.tsv على القرص لا يكفي لإثبات صحته! يقوم اختبار V-01 بإعادة قراءة الملف المكتوب من القرص (round-trip read-back) وإعادة حساب القيم رياضياً من ملفات المصدر الأصلية "
            "عبر recompute_from_sources. يتحقق V-01 من تطابق الأبعاد وترتيب الجينات، عدم تكرار الأعمدة أو المعرفات، تطابق القيم تماماً (أو exact int64 في SP-C حتى للأرقام أكبر من حدود float64)، "
            "ثم يكتب ملف validation.json بالنتيجة النهائية PASS أو FAIL."
        ),
        "why": (
            "Guarantee zero serialization drift, precision truncation, column misalignment, or silent NaN/type corruption between the in-memory computation and the actual file on disk."
        ),
        "inputs": (
            "Written integrated_matrix.tsv, original prepared source arrays in StudyRun, canonical gene list, sample ledger order, presence table, and log offset."
        ),
        "internal": (
            "integrate_group (engine/integrate.py) calls recompute_from_sources to regenerate expected values independently from source StudyRun arrays, parses back the written TSV file from disk, "
            "and checks exact_recomputation_from_sources, exact_linear_recomputation_from_sources, written_file_round_trip_exact, unique_columns, unique_gene_ids, genes_sorted, presence_consistent, and SP-C int64 / log floor checks. "
            "In web presentation (describe_run in engine/run_presentation.py), read_matrix_validation reads validation.json and refuses to mark a matrix 'Matrix built' if validation failed or validation.json is missing."
        ),
        "outputs": (
            "groups/<gid>/validation.json (containing rule_id='V-01', passed bool, checks dict) and distinct outcome['validation'] status ('PASS', 'FAIL', 'NOT APPLICABLE', or 'NOT RUN')."
        ),
        "concepts": (
            ("Validation vs Run Verification vs Export Verification", "Three distinct guarantees: V-01 validates matrix math against raw sources; verify_run verifies SHA-256 integrity of run files on disk; export verification checks XLSX/ZIP packaging."),
            ("Round-trip read-back check", "Re-parsing the serialized text file guarantees no decimal truncation or integer overflow occurred when writing TSV."),
        ),
        "outcomes": (
            ("PASS", "active", "All V-01 checks passed including exact round-trip recomputation.", "Matrix is scientifically validated ('Matrix built')."),
            ("FAIL (V01_FAILED)", "bad", "Recomputed or parsed values differ from sources, NaN/order/type error occurred.", "Execution aborts with V01_FAILED; matrix is never surfaced as validated."),
            ("Skipped / Not Applicable", "skipped", "Assessment-only run or integration blocked before build.", "No matrix built; validation is 'NOT APPLICABLE'."),
        ),
        "example": (
            "Illustrative example (not actual run results): An SP-C count value is 9007199254740993 (exceeding float64 2^53 precision). "
            "If an exporter mistakenly converted it through 64-bit float, V-01 exact_int64_dtype fails instead of silently rounding 9007199254740993 to 9007199254740992."
        ),
        "viva_qa": (
            (
                "Why isn't checking that integrated_matrix.tsv opens cleanly enough to declare success?",
                "A readable TSV file could have misordered columns, truncated integers, or stale contents. V-01 proves mathematical identity against original immutable inputs.",
                "فتح الملف من غير مشاكل مش معناه إن الأرقام صح؛ V-01 بيثبت بالتطابق الرياضي إن المصفوفة مطابقة للأصل.",
            ),
            (
                "Does V-01 PASS prove that two studies are biologically comparable for pooled differential expression?",
                "No! V-01 only proves faithful arithmetic construction of the uncorrected matrix within Exploratory Analysis scope; biological/methodological limits live in J-01/J-02/J-03.",
                "لا، V-01 معناه صحة الحسابات والأرقام لكن الصلاحية الإحصائية والبيولوجية بتتقيم في J-01 وJ-02 وM-07.",
            ),
        ),
        "implementation_status": "Implemented (Mandatory Core Verification V-01)",
        "trace": {
            "modules": (
                ("engine/integrate.py", ("integrate_group", "recompute_from_sources")),
                ("engine/run_presentation.py", ("describe_run", "read_matrix_validation")),
                ("web.py", ("get_run_results", "run_engine")),
            ),
            "rules": ("V-01",),
            "tests": ("test_V_01_P_exact_recomputation_from_sources_matches", "test_V_01_N_source_tampering_after_prepare_fails_recomputation", "test_integration_errors_distinguish_recorded_validation_failure"),
            "artifacts": ("groups/<gid>/validation.json",),
        },
    },
    "verify": {
        "title": "8. Run-File Integrity Verification",
        "arabic_summary": (
            "سواء تم عمل Assessment Only أو Integration كامل، يكتب المحرك ملف run_manifest.json يحتوي على بصمات SHA-256 لكل ملفات المخرجات والمدخلات. "
            "عند عرض النتائج أو طلب التصدير، تستدعي الواجهة الدالة verify_run للتأكد أن كل ملف متوقع موجود على القرص وأن بصمته لم تتغير ولم تتم إضافة ملفات دخيلة أو حذف المصفوفة. "
            "تُعرض نتيجة Run-file verification منفصلة تماماً عن Matrix validation وعن نجاح تنفيذ المهمة."
        ),
        "why": (
            "Protect downstream users and reviewers from partial writes, deleted matrices, out-of-band file edits, or tampered run folders."
        ),
        "inputs": (
            "Completed run directory containing run_manifest.json, per-group manifests, recorded output files, and pinned inputs."
        ),
        "internal": (
            "verify_run (engine/project.py) checks presence and SHA-256 hashes of every output listed in run_manifest.json, group manifests, unexpected files, and input pins. "
            "BioNexusWebService.get_run_results runs verify_run before reading artifacts; if passed=False, get_run_results sets outcome['verification']='FAILED', matrix='Matrix unavailable', and withholds verified artifact downloads."
        ),
        "outputs": (
            "run_manifest.json, verify_run dict (passed, problems list, outputs_checked), and run_presentation 'VERIFIED' / 'FAILED' status."
        ),
        "concepts": (
            ("File integrity vs scientific validity", "verify_run confirms bytes on disk are intact and complete (even for Assessment-Only runs without a matrix); it does NOT substitute for V-01."),
            ("State separation in Results", "Matrix outcome, Integration execution, Matrix validation, and Run-file verification are displayed as four independent fields."),
        ),
        "outcomes": (
            ("VERIFIED", "active", "All expected manifest files and hashes matched cleanly.", "Results details, HTML report, and Export actions become eligible."),
            ("FAILED", "bad", "Missing integrated_matrix.tsv, altered file hash, or unexpected file in run folder.", "Matrix shows 'Matrix unavailable' and verified exports/downloads are blocked."),
        ),
        "example": (
            "Illustrative example (not actual run results): If someone deletes or manually edits integrated_matrix.tsv after a passing V-01 run, "
            "get_run_results calls verify_run, catches the hash/file failure, flips Matrix outcome to 'Matrix unavailable', and blocks ZIP/XLSX export."
        ),
        "viva_qa": (
            (
                "Can Run-file verification pass when no matrix was built?",
                "Yes — in Assessment Only or Blocked integration runs, run_manifest.json and report files are still hashed and verified ('VERIFIED'), while Matrix outcome remains 'Matrix not built' or 'Matrix blocked'.",
                "نعم، ممكن verification الملفات ينجح في Assessment-Only بينما حالة المصفوفة تكون Matrix not built.",
            ),
            (
                "Why does the UI never infer 'Matrix built' just because the API returned HTTP 200 or verify_run passed?",
                "Because an integration request can complete cleanly in blocked mode (no eligible group) or fail V-01; only describe_run verifying both validation.json PASS and a readable matrix declares 'Matrix built'.",
                "لأن نجاح تشغيل البرنامج أو سلامة الملفات مش معناه إن مصفوفة الدمج اتبنت؛ كل حالة ليها مؤشر مستقل.",
            ),
        ),
        "implementation_status": "Implemented (Mandatory Core Integrity Gate)",
        "trace": {
            "modules": (
                ("engine/project.py", ("verify_run",)),
                ("engine/run_presentation.py", ("describe_run",)),
                ("web.py", ("verify_run_api", "get_run_results")),
            ),
            "rules": ("V-01", "M-01"),
            "tests": ("test_verify_run_detects_tampering", "test_run_outcomes_match_artifacts_and_html_report", "test_completed_operation_and_failed_matrix_validation_are_distinct"),
            "artifacts": ("run_manifest.json", "groups/<gid>/manifest.json"),
        },
    },
    "export": {
        "title": "9. Export Generation & Format Verification",
        "arabic_summary": (
            "في المرحلة النهائية، يختار المستخدم توليد ملف Excel (.xlsx) متعدد الصفحات أو حزمة ZIP موثقة أو فتح تقرير HTML التفاعلي، فقط عندما يكون التشغيل مُتحققاً منه (verified). "
            "كل صيغة لها فحص تحقق خاص بها: export_xlsx يتحقق عبر verify_xlsx من بنية OOXML وصلاحية الجداول ومطابقة قيم ورقة Integrated_Matrix حرفياً مع ملف integrated_matrix.tsv (عند وجوده)، "
            "وexport_bundle يبني حزمة ZIP مع bundle_manifest.json ويتحقق منها عبر verify_bundle. أي فشل في التوليد أو الفحص يمنع التحميل فوراً."
        ),
        "why": (
            "Ensure downstream Excel workbooks, ZIP bundles, and standalone HTML reports accurately reflect the verified run without Excel formatting corruption, silent numeric rounding, or ZIP path-traversal bugs."
        ),
        "inputs": (
            "Verified run directory (passing verify_run) and requested format (.xlsx workbook, .zip bundle, HTML report, or direct TSV/JSON artifacts); plus optional uploaded .zip for offline verify_bundle checking."
        ),
        "internal": (
            "export_xlsx_api calls export_xlsx and verify_xlsx (engine/xlsx_export.py), writing strict OOXML (<bookViews>, <dimension>, frozen pane <selection>) and verifying integer/float round-trip parity against integrated_matrix.tsv when present. "
            "export_bundle_api calls export_bundle and verify_bundle (engine/export.py), rendering standalone XSS-escaped HTML (render_html), rejecting symlinks/junctions, and signing bundle_manifest.json. "
            "Verification receipts are tracked per format and cleared whenever inputs or target space change."
        ),
        "outputs": (
            "bionexus_<run_id>.xlsx (with xlsx_verification & xlsx_sha256), tamper-evident bundle .zip (with bundle_manifest.json & bundle_sha256), standalone report.html, and direct verified TSV/JSON artifacts."
        ),
        "concepts": (
            ("Ready vs Verified Export", "Having a verified run makes export controls eligible ('Ready to generate'), which is distinct from actually generating and verifying an XLSX or ZIP file."),
            ("Offline bundle verification", "Allows an external reviewer or defense committee to upload an exported .zip later and prove no file inside was modified."),
        ),
        "outcomes": (
            ("Verified Download Ready", "active", "Format-specific verification (verify_xlsx or verify_bundle) passed.", "Download button activates with SHA-256 receipt."),
            ("Assessment / Findings-Only Export", "active", "Verified run had no matrix (assess/blocked); XLSX omits Integrated_Matrix sheet cleanly.", "Compatibility and warnings export cleanly without inventing matrix data."),
            ("Export Unavailable / Failed", "bad", "Run verification failed, matrix validation failed, cached export tampered, or format check failed.", "Download is withheld; retry only from a verified run."),
        ),
        "example": (
            "Illustrative example (not actual run results): After an SP-T integration passes V-01 and verify_run, clicking Generate Excel builds an 8-sheet .xlsx workbook, "
            "reads back all cells in verify_xlsx against integrated_matrix.tsv, confirms exact parity and valid OOXML <bookViews>/<dimension>, and enables Download Excel."
        ),
        "viva_qa": (
            (
                "How does BioNexus prevent Excel from corrupting large raw integer counts or losing precision?",
                "SP-C raw counts exceeding float64 exact precision or exact integers are preserved carefully in XLSX XML/TSV, and verify_xlsx checks cell parity back against integrated_matrix.tsv.",
                "النظام بيفحص تطابق القيم في ملف الـ Excel مع ملف الـ TSV الأصلي وبيدعم الـ OOXML الصحيح عشان يفتح سليم.",
            ),
            (
                "If a cached .xlsx or .zip file on disk is modified before download, can a user accidentally download it?",
                "No. read_xlsx_bytes and read_bundle_bytes re-run verify_xlsx / verify_bundle right before serving the bytes and return HTTP 409 on tampering.",
                "لأ، حتى عند تحميل الملف المخزن، الخادم بيعيد التحقق من البصمة والفحص قبل الإرسال ولو اتغير بيرفضه.",
            ),
        ),
        "implementation_status": "Implemented (XLSX / ZIP / Standalone HTML / Direct Artifacts)",
        "trace": {
            "modules": (
                ("engine/xlsx_export.py", ("export_xlsx", "verify_xlsx", "_build_sheets")),
                ("engine/export.py", ("export_bundle", "verify_bundle", "render_html")),
                ("web.py", ("export_xlsx_api", "export_bundle_api", "read_xlsx_bytes", "read_bundle_bytes", "verify_uploaded_bundle")),
            ),
            "rules": ("V-01", "M-01"),
            "tests": ("test_export_xlsx_ooxml_bookviews_dimension_selection_and_styles_unchanged", "test_verify_bundle_detects_tampering_missing_extra_and_traversal", "test_web_ui_cached_export_tampering_fails_closed"),
            "artifacts": ("bionexus_<run_id>.xlsx", "bundle_<run_id>.zip", "bundle_manifest.json", "report.html"),
        },
    },
}

# Node-specific precision overlays (for all 35 flowchart nodes in web_flowchart.NODES).
NODE_OVERRIDES: dict[str, dict[str, str]] = {
    "input": {
        "status_badge": "Implemented · I/O",
        "arabic_note": "نقطة الدخول الأولى: جدول التعبير الجيني (matrix) + بيانات العينات (metadata) الخاصة بكل دراسة + المرجع البشري GRCh38.",
    },
    "pin": {
        "status_badge": "Implemented · Security/Provenance",
        "arabic_note": "تُحفظ الملفات الأصلية كما هي مع حساب SHA-256 لكل ملف، وتُعزل بطاقة كل دراسة (Study Card) عن الأخرى تماماً.",
    },
    "source": {
        "status_badge": "Optional Decision",
        "arabic_note": "هل طلب المستخدم البحث التلقائي في GEO/SRA؟ هذا الفحص اختياري تماماً ولا يعمل تلقائياً في الخلفية عند التقييم العادي.",
    },
    "lookup": {
        "status_badge": "Optional · External/Cache",
        "arabic_note": "مقارنة بصمة SHA-256 للملف المرفوع مع ملفات NCBI GEO الرسمية وسجلات SRA/READ_SPEC المخزنة أو المتاحة.",
    },
    "conflict": {
        "status_badge": "Conditional Decision",
        "arabic_note": "هل يوجد تعارض موثق بين إعلان المستخدم والمصدر الرسمي؟ إذا كان متأكد بـ SHA-256 يظهر طلب تأكيد؛ وإذا كان غير مؤكد يبقى للعرض فقط.",
    },
    "review": {
        "status_badge": "Interactive User Decision",
        "arabic_note": "يختار المستخدم هنا: إما اعتماد المقياس المكتشف وإعادة التقييم، أو الإبقاء على إعلانه مع إبقاء التحذير مفتوحاً.",
    },
    "project": {
        "status_badge": "Implemented Gate",
        "arabic_note": "تتحقق load_project أن ملفات المشروع صالحة ومثبتة بالـ SHA-256 قبل التوزيع على مسارات المعالجة.",
    },
    "target": {
        "status_badge": "Implemented Branch",
        "arabic_note": "التوجيه الحصري حسب مساحة التكامل المختارة: SP-C للأعداد الصحيحة، SP-P لـ CPM، أو SP-T لـ TPM/FPKM/RPKM.",
    },
    "spc": {
        "status_badge": "Implemented · Exact int64",
        "arabic_note": "يقبل فقط raw integer counts غير سالبة ويحافظ عليها بدقة int64 كاملة بدون تطبيع أو لوغاريتم.",
    },
    "spp": {
        "status_badge": "Implemented · Linear CPM",
        "arabic_note": "يحضر raw/estimated counts أو CPM عبر T-01 إلى مقياس CPM خطي (يرفض مجموعات كل دراساتها raw counts R1 في SP-P).",
    },
    "spt": {
        "status_badge": "Implemented · TPM & T-02",
        "arabic_note": "يقبل TPM أو يحوّل FPKM/RPKM عبر T-02 داخل نطاق جينات الدراسة نفسها (يتطلب quantifier_family)؛ أو يوثق المقياس المجهول كـ exploratory limitation.",
    },
    "admit": {
        "status_badge": "Implemented Gate",
        "arabic_note": "هل نجحت الدراسة في القراءة، مطابقة العينات، فحص القيم، ومطابقة المرجع الجيني (N-01..N-05)؟",
    },
    "exclude": {
        "status_badge": "Implemented · Non-Blocking",
        "arabic_note": "الدراسة المرفوضة تُسجل في exclusions.tsv مع السبب، بينما تستمر باقي الدراسات المقبولة في التحليل.",
    },
    "pairs": {
        "status_badge": "Implemented · J-01 / J-02 / J-04",
        "arabic_note": "تقييم كل زوج مقبول عبر ثلاثة محاور مستقلة: T (التقني)، Q (الكمي)، و J (الاستدلال المشترك وM-07).",
    },
    "gate": {
        "status_badge": "Implemented Gate",
        "arabic_note": "تفتح البوابة فقط لحالتي compatible أو compatible_with_warnings (بما فيها FPKM+RPKM بعد T-02 عند غياب التناقض).",
    },
    "evidence": {
        "status_badge": "Implemented · Diagnostic Output",
        "arabic_note": "تُحفظ سجلات الزوج والقيود وأسئلة الفتح (Unlock Questions) في compatibility.json وquestions.json حتى لو أُغلقت البوابة.",
    },
    "groups": {
        "status_badge": "Implemented · Bron-Kerbosch",
        "arabic_note": "تبحث plan_groups عن مجموعات متوافقة كلياً تشترك في نسيج واحد وجينات مشتركة (حد أقصى 20 دراسة مقبولة في V1).",
    },
    "eligible": {
        "status_badge": "Implemented Gate",
        "arabic_note": "هل وجدت مجموعة واحدة مؤهلة على الأقل؟ إن وُجدت يبدأ فحص الوضع (assess أم integrate).",
    },
    "mode": {
        "status_badge": "Implemented Branch",
        "arabic_note": "التفريق الحاسم: Assessment Only يتوقف عند التقارير والأبعاد المخططة، بينما Integration ينتقل لبناء المصفوفة.",
    },
    "planout": {
        "status_badge": "Implemented · Assessment Output",
        "arabic_note": "تُكتب خطط المجموعات ونتائج التوافق في groups.json وreport.md مع تمييز الأبعاد بـ Planned وعدم بناء أي مصفوفة.",
    },
    "build": {
        "status_badge": "Implemented · Log / Exact Join",
        "arabic_note": "تقاطع الجينات المشتركة (بدون zero-fill)، تأهيل أسماء العينات، وتطبيق log2(x+c) في SP-T/SP-P فقط (ComBat-seq معطل افتراضياً).",
    },
    "artifact": {
        "status_badge": "Implemented · Candidate Output",
        "arabic_note": "يُكتب ملف integrated_matrix.tsv المؤقت وجدول الحضور، لكنه يعتبر مرشحاً فقط قبل اجتياز V-01.",
    },
    "v01": {
        "status_badge": "Mandatory Validation Gate",
        "arabic_note": "إعادة قراءة integrated_matrix.tsv من القرص وإعادة الحساب من الصفر مقابل المصادر الأصلية لإصدار validation.json.",
    },
    "failed": {
        "status_badge": "Implemented · Fail-Closed",
        "arabic_note": "عند فشل load_project أو فشل V-01، يتم إيقاف الإجراء ورفض اعتماد المصفوفة.",
    },
    "manifest": {
        "status_badge": "Implemented · SHA-256 Pinning",
        "arabic_note": "تسجيل بصمات SHA-256 لكل ملفات التشغيل في run_manifest.json للتقييم والدمج على حد سواء.",
    },
    "verify": {
        "status_badge": "Implemented Integrity Check",
        "arabic_note": "تأكد verify_run أن ملفات المخرجات مطابقة لبصماتها قبل إتاحة النتائج والتنزيلات.",
    },
    "available": {
        "status_badge": "Implemented Outcome Check",
        "arabic_note": "تحدد describe_run نتيجة المصفوفة الحقيقية منفصلة عن التنفيذ والتحقق: built أم not built أم blocked أم unavailable.",
    },
    "reports": {
        "status_badge": "Implemented · Reports Only",
        "arabic_note": "تشغيل سليم للتقييم أو الإغلاق يتيح تصدير تقارير التوافق والأدلة دون وجود مصفوفة مدمجة.",
    },
    "blocked": {
        "status_badge": "Implemented Fail-Closed UI",
        "arabic_note": "فشل verify_run أو فشل V-01 يمنع تحميل المصفوفة أو توليد ملفات التصدير الموثقة.",
    },
    "export": {
        "status_badge": "User Action Choice",
        "arabic_note": "يختار المستخدم توليد Excel (.xlsx) أو حزمة ZIP أو تقرير HTML؛ الجاهزية للتصدير لا تعني أن الملف قد تم توليده بعد.",
    },
    "ready": {
        "status_badge": "Neutral · Awaiting Request",
        "arabic_note": "لم يطلب المستخدم توليد الملف بعد؛ اضغط زر التوليد لإنشاء وفحص النسخة النهائية.",
    },
    "make": {
        "status_badge": "Implemented · Package Builder",
        "arabic_note": "توليد ملف .xlsx أو .zip من التشغيل الموثق أو التحقق من النسخة المخزنة مؤقتاً قبل تسليمها.",
    },
    "check": {
        "status_badge": "Implemented · Format Verifiers",
        "arabic_note": "يتحقق verify_xlsx من بنية OOXML وتطابق الأرقام مع TSV؛ ويتحقق verify_bundle من كل ملف وبصمته داخل الـ ZIP.",
    },
    "download": {
        "status_badge": "Implemented · Verified Artifact",
        "arabic_note": "تتفعّل أزرار التنزيل فقط بعد نجاح الفحص الخاص بالصيغة، مع عرض SHA-256 للملف المُنزّل.",
    },
    "exportfail": {
        "status_badge": "Implemented · Error Isolation",
        "arabic_note": "عند فشل توليد أو فحص التصدير يُمسح إيصال النجاح السابق لهذه الصيغة ويُطلب التصحيح.",
    },
}
