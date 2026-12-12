"""Source-linked learning content for the scientific workflow explorer."""

from html import escape


# id, name, purpose, inputs, operations, decisions, outputs, terms, example, trace
STAGES = (
    ("inputs", "Pin study inputs",
     "Keep each expression matrix paired with its own metadata and an identifiable reference.",
     "A gene-by-sample expression table, sample metadata and a pinned human reference annotation. Optional approved metadata decisions and method claims are separate inputs.",
     "The web service stores uploaded bytes and their SHA-256, keyed by study and file role. Its preview compares sample IDs within one study. On a run, load_project checks pinned inputs and can stage approved metadata projections without rewriting the originals.",
     "An upload receipt is not scientific admission. Files can be missing, invalid, mismatched or replaced. M1 intake is a separate optional check. A regular run rechecks admission through the selected preparation path.",
     "Study records, immutable input files and hashes, and preview or intake evidence when requested.",
     "A matrix row is a measured gene feature. Each column is a sample. Metadata says what that sample represents. An annotation release catalogs genes on a reference assembly. SHA-256 fingerprints the exact bytes.",
     "Study A and Study B both call a sample s1. Keep both names in their own study and match each one to that study’s metadata.",
     "web.py: BioNexusWebService.upload_file, preview_study, run_study_intake · engine/project.py: load_project, apply_metadata_decisions · M-01, M-03, N-01 · test_multi_study_cards_independent_pairing_and_provenance"),
    ("evidence", "Review source evidence",
     "Check what the values mean before applying a transformation that depends on their units.",
     "An uploaded matrix and its hash, GEO or BioProject identifiers when available, source documents and any existing user declaration.",
     "The optional discovery action looks for source evidence. The scale verifier compares bytes against authoritative candidate artifacts and requires an unambiguous match. A confirmed mismatch resolution preserves the old declaration and source evidence, sets the active representation and triggers a new UI assessment.",
     "Missing or ambiguous evidence stays unknown. A verified contradiction remains open if the user keeps the original declaration. J-02 may record a limitation or require a specific fact or adjudication depending on materiality. General discovery is user-triggered, not part of every assessment.",
     "Discovery provenance, claim records, a review prompt or resolution receipt. No integrated matrix.",
     "Raw counts are integer assignments. Estimated counts can be fractional. CPM scales by an expression total. TPM first accounts for feature length. FPKM and RPKM use length and depth normalization with different denominator conventions from TPM.",
     "Study A is declared TPM but matches an authoritative counts file byte for byte. Confirming counts changes which preparation rules apply without guaranteeing that A and B can be combined.",
     "web.py: discover_session_evidence, resolve_representation · engine/discovery/geo_sra.py: verify_ncbi_rnaseq_counts_scale · J-02 · test_cancel_then_confirm_preserves_bytes_and_reruns_the_engine"),
    ("prepare", "Prepare each study",
     "Establish a compatible numerical space and canonical gene identities before comparing studies.",
     "Pinned matrices and metadata, declared or verified representation, chosen target, and the reference annotation.",
     "run_space_project dispatches to a target-specific prepare function in both assess and integrate modes. The branch checks representation and parses inputs, resolves retained samples, applies value and missingness checks, prepares linear values where allowed, maps IDs and handles collisions by the registered rules. The group log transform comes later.",
     "SP-C accepts admissible raw integer counts and preserves exact int64. SP-P prepares admissible raw or estimated counts or CPM as linear CPM. All-R1 groups are rejected in SP-P. SP-T uses TPM or eligible FPKM/RPKM conversion. T-02 requires documented representation and an identified quantifier family for R5. That differs from the J-02 quantification approach claim. SP-T can record an unknown scale as an exploratory limitation and preserve the per-study values without assuming a scale. Downstream checks still apply. Fractions are never rounded and missing values are not filled.",
     "Per-study prepared values in memory, sample and gene records, rule outcomes and exclusions reflected in study_runs.json and exclusions.tsv.",
     "Closure rescales each sample over the study’s applicable feature universe before taking the shared-gene intersection. Canonical IDs let two studies refer to the same gene even when their submitted labels differ.",
     "Study A supplies eligible FPKM and B supplies TPM. SP-T can prepare both under its rules, but evidence about their quantification and measurement comparability still matters.",
     "engine/run.py: run_space_project · engine/spc.py: prepare_spc_study · engine/spp.py: prepare_spp_study · engine/spt.py: prepare_spt_study, _t02 · engine/mapping.py: map_ids · N-01–N-03, R-06, T-01, T-02, T-07 · test_spt_t02_harmonized_mixed_scales_and_safeguards"),
    ("pairs", "Assess compatibility",
     "Separate whether data can be combined from how comparable it is and what joint analysis it can support.",
     "Admitted per-study runs, representation and mapping evidence, common tissue and genes, and method claims.",
     "all_pairs enumerates admitted pairs and assess_pair evaluates the active checks, including J-02 policy for method evidence. J-01 grading evaluates technical fit, quantitative comparability and joint inference separately. Pair dispositions and rule evidence are retained.",
     "Compatible and compatible with warnings can open an edge. Manual review calls for a specific fact or decision. An incompatible result records a blocking conflict. Unknown evidence is not a pass or a contradiction by itself. Positive evidence, policy triggers and relevance determine what can proceed safely.",
     "compatibility.json, pair states and questions.json with reported routes for resolving blockers.",
     "T is technical compatibility. Q is quantitative comparability of values across studies. J is suitability for joint inference. Study-condition confounding occurs when study membership and a biological condition cannot be separated cleanly.",
     "Two skin studies can share genes and open a compatibility edge while differences in tissue sampling still limit how their measurements should be compared.",
     "engine/compat.py: all_pairs, assess_pair · engine/integrate.py: grade_j01, study_condition_structure · J-01, J-02, J-04, M-07 · test_web_ui_demo_all_four_outcomes_assess_integrate_verify_and_export"),
    ("plan", "Plan eligible groups",
     "Find compatible subsets and report what could be built for the selected target.",
     "Pair edges, per-study retained samples/tissues and mapped genes, and the target space.",
     "plan_groups searches exact all-pairs-compatible groups, requires common tissue and shared genes, and ranks valid groups by samples, then genes, group size and identifiers. run_space_project applies group-space checks and records J-01/J-03 grades and limitations on eligible plans.",
     "A pairwise edge alone does not establish a group-wide shared tissue. The planner can search smaller groups when a larger clique lacks a common tissue. An affected or ungrouped study need not block another eligible subset. The exact planner currently refuses more than 20 admitted studies instead of switching to an approximation.",
     "groups.json with plan and exclusions, planned dimensions and limitations in the run summary. Assessment stops before matrix writing, group log transformation or V-01.",
     "A clique is a set where every pair passes the gate. Planned samples are those associated with tissue shared by all members. Planned genes are the intersection of mapped gene sets.",
     "If A and B share skin and canonical genes, their plan can be eligible. If B has no compatible tissue with A, no two-study group is formed.",
     "engine/compat.py: plan_groups, group_metrics · engine/run.py: run_space_project · engine/integrate.py: group_space, build_j03_limitations · J-01, J-03 · test_assess_mode_builds_no_matrix_but_plans_groups, test_web_ui_material_contradiction_blocks_affected_study_while_eligible_subset_integrates"),
    ("build", "Build matrices",
     "Produce a reproducible, uncorrected matrix only when integration is explicitly requested and a group qualifies.",
     "Current run inputs and target, eligible groups, and a positive finite log offset for SP-P/SP-T.",
     "Integration reruns preparation and compatibility planning. build_group selects samples of common tissue and sorted shared genes, concatenates the blocks with study-qualified sample IDs, and keeps exact counts for SP-C or applies the shared log₂(value + offset) for SP-P/SP-T.",
     "The UI requires a current eligible plan. Engine group failures are recorded and can stop the affected group. There is no automatic zero-filling, imputation, rounding, count reconstruction or batch correction. ComBat-seq requires appropriate raw integer counts and is gated here. Selecting SP-C leaves it gated.",
     "integrated_matrix.tsv, presence_table.tsv, sample_ledger.tsv, group_exclusions.tsv and offset_sensitivity.json per executed group. The run may contain additional groups beyond the primary one.",
     "Shared-gene intersection retains only genes measured in every group member. A positive offset permits a logarithm at zero. Batch effects are systematic non-biological differences that can remain after integration.",
     "A measures genes g1 and g2, B measures g2 and g3. The matrix has one gene row, g2, and separately identified sample columns from A and B.",
     "engine/run.py: run_space_project · engine/integrate.py: build_group, integrate_group · T-03, M-03, B-03 · test_spc_exact_integer_beyond_float64_precision_end_to_end"),
    ("validate", "Validate matrix",
     "Check that the written matrix is reproducible from the source-derived data and obeys structural rules.",
     "The written candidate matrix, group inputs, gene and sample order, presence records, and offset where relevant.",
     "integrate_group invokes recompute_from_sources and reads back the matrix. V-01 checks exact reconstruction and file round-trip, ordering, unique IDs and presence. SP-C requires exact nonnegative int64. Log spaces check finite values and the offset floor.",
     "A failed check writes a false V-01 record and aborts the attempt. Assessment skips V-01, and absence of a record is not a pass. Passing does not make the studies biologically equivalent or validate a pooled statistical analysis.",
     "validation.json with individual checks and verdict, plus the recorded outcome exposed in Results.",
     "Round-trip means reading back the exact file and checking the result against the values and identifiers that were intended.",
     "If A or B’s sample column were reordered during serialization, comparison of identifiers and values could fail even though the file still opened.",
     "engine/integrate.py: integrate_group, recompute_from_sources · engine/run_presentation.py: describe_run · V-01 · test_readable_matrix_without_validation_is_not_validated, test_integration_errors_distinguish_recorded_validation_failure"),
    ("verify", "Verify run files",
     "Check that the recorded files still match their integrity pins independently of scientific matrix validation.",
     "Run manifest, per-group manifests, pinned inputs and generated output files.",
     "run_space_project writes SHA-256 hashes for outputs. verify_run checks output hashes and group manifests, unexpected files, and input/evidence pins checked by the verifier. The web results endpoint performs this check before returning a verified artifact inventory.",
     "Assessment outputs can pass file verification without any matrix. Missing or changed files fail verification, and the web results endpoint withholds downloads for that run view.",
     "run_manifest.json, file verification verdict and problems, and available run artifact references when verification passes.",
     "A checksum detects changed bytes. It does not establish tissue equivalence, biological comparability or V-01 PASS.",
     "A and B have a verified assessment report. The file-verification step can pass even though no matrix exists.",
     "engine/run.py: run_space_project · engine/project.py: verify_run · web.py: get_run_results · test_verify_run_detects_tampering, test_run_outcomes_match_artifacts_and_html_report"),
    ("export", "Generate and verify exports",
     "Deliver traceable, independently checked files from the current verified run.",
     "A verified run and the requested format. Offline ZIP checking takes a previously exported archive instead.",
     "Generate workbook or bundle on demand. The XLSX exporter builds and checks its package and compares the matrix sheet with the TSV when present. The ZIP exporter writes the report and manifest and verifies the bundle. Opening standalone HTML or downloading direct files is a distinct action.",
     "An assessment can export evidence without a matrix sheet. Ready to generate is not verified. A failed retry clears the active success receipt for that format. Reopening a ZIP is a separate integrity check and does not validate the current session’s matrix.",
     "XLSX workbook, ZIP bundle, standalone HTML and available run files, with export-specific verification and hashes.",
     "A generated artifact exists. A validated matrix has passed V-01. A verified export has passed the checks for that delivery format.",
     "After A and B are assessed, export their compatibility findings. After an eligible integration, the workbook can also contain the validated matrix.",
     "engine/xlsx_export.py: export_xlsx, verify_xlsx · engine/export.py: render_html, export_bundle, verify_bundle · web.py: export_xlsx_api, export_bundle_api · test_workbook_download_is_excel_package_and_regenerates_pinned_legacy_cache, test_verify_bundle_detects_tampering_missing_extra_and_traversal"),
)


_CAUTIONS = {
    "inputs": "Do not assume matching filenames establish sample identity. Check the actual identifiers and tissue assignments.",
    "evidence": "A filename or number pattern is a hint. Check whether the source really identifies the uploaded file before trusting a scale.",
    "prepare": "A transformed value can share a numerical scale with another study while still reflecting a different measurement process.",
    "pairs": "A warning can permit technical integration while limiting interpretation. Read the T, Q and J assessments separately.",
    "plan": "Planned dimensions are not measured output dimensions. Confirm which studies and tissues are in the group before execution.",
    "build": "An unmeasured gene is not a zero. The intersection avoids treating absent features as observed zero expression.",
    "validate": "A readable file is not enough. Check for a recorded V-01 verdict and keep statistical claims within the exploratory scope.",
    "verify": "A good checksum confirms identity, not scientific validity. Check the matrix and validation outcomes separately.",
    "export": "A download button or an exportable run is not evidence that a particular workbook or ZIP has been verified.",
}


def render_workflow_guide(flowchart: str = "") -> str:
    buttons, panels = [], []
    for index, stage in enumerate(STAGES):
        key, title, purpose, inputs, operations, decisions, outputs, terms, example, trace = map(escape, stage)
        visible = index == 0
        buttons.append(
            f'<li><button type="button" class="workflow-node" data-learn-stage="{key}" '
            f'aria-pressed="{str(visible).lower()}" aria-controls="guide-{key}">'
            f'<span class="workflow-number">{index + 1}</span><strong>{title}</strong>'
            '<span class="workflow-state">Pending</span></button></li>'
        )
        panels.append(
            f'<article id="guide-{key}" class="workflow-lesson"{"" if visible else " hidden"}>'
            f'<h4>{title}</h4><p class="workflow-current" data-live-stage="{key}"></p><p>{purpose}</p>'
            f'<p><strong>Outputs</strong> {outputs}</p>'
            f'<p><strong>Before continuing</strong> {escape(_CAUTIONS[key])}</p>'
            f'<details class="tech"><summary>Scientific explanation and operations</summary>'
            f'<dl><dt>Inputs</dt><dd>{inputs}</dd><dt>What happens</dt><dd>{operations}</dd>'
            f'<dt>Decision and failure paths</dt><dd>{decisions}</dd><dt>Terms and why they matter</dt><dd>{terms}</dd></dl></details>'
            f'<details class="tech"><summary>Two-study example</summary><p>Illustrative example. {example}</p></details>'
            f'<details class="tech"><summary>Technical implementation</summary><p>{trace}</p></details></article>'
        )
    return (
        '<section class="workflow-journey" id="scientificWorkflow" aria-labelledby="workflowJourneyTitle">'
        '<h3 id="workflowJourneyTitle" tabindex="-1">Explore the scientific workflow</h3>'
        '<p class="muted">Select a stage to see what it does, what the current session has recorded, and where its evidence comes from.</p>'
        '<p><a href="#scientificFlowTitle">Jump to the Scientific Data Flowchart</a></p>'
        '<p class="workflow-target" id="workflowTarget"></p>'
        f'<ol class="workflow-nodes">{"".join(buttons)}</ol>'
        '<div class="workflow-branches"><p><strong>Assessment →</strong> Prepare, compare and plan. Verify the assessment files. Matrix creation and V-01 are skipped.</p>'
        '<p><strong>Integration →</strong> Reassess, then build and validate eligible groups. A closed gate stops matrix creation.</p></div>'
        '<h3>How BioNexus Works — Step-by-Step Scientific Explanation</h3>'
        f'{"".join(panels)}{flowchart}</section>'
    )

