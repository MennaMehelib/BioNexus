"""Build AMEND-V1-J02-0.3 ComponentClaim records and Additional Dataset Information requests."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from .geo_sra import discover_geo_sra_for_study
from .inspect import inspect_uploaded_study
from ...provenance import sha256_file

DEFAULT_USER_PURPOSE_ID = "exploratory_analysis_and_pattern_discovery"
DEFAULT_USER_PURPOSE_LABEL = "Exploratory Analysis & Pattern Discovery"
DEFAULT_USER_PURPOSE_SCOPE = (
    "Explore gene-expression patterns, discover shared patterns and differences across studies, "
    "and produce a scientifically assessed integrated matrix. Does NOT establish automatic validity "
    "for pooled Differential Expression, Prediction, or Meta-analysis."
)


def _sha_list(*items: str | None) -> list[str]:
    out: list[str] = []
    for h in items:
        if h and len(h) == 64 and all(c in "0123456789abcdef" for c in h.lower()):
            if h not in out:
                out.append(h.lower())
    return out


def _single_or_summary(vals: list[str]) -> str | None:
    clean = [v.strip() for v in vals if v and v.strip()]
    if not clean:
        return None
    uniq = sorted(set(clean))
    return uniq[0] if len(uniq) == 1 else " | ".join(uniq)


def build_j02_claims_from_discovery(
    inspection: dict[str, Any],
    geo_sra: dict[str, Any] | None = None,
    *,
    declared_representation: str | None = None,
    representation_verification_layer: str | None = None,
    user_adjudications: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build J-02 v0.3 claim dicts, provenance notes, and policy triggers from discovery outputs."""
    mat = inspection.get("matrix") or {}
    meta = inspection.get("metadata") or {}
    provenance_status = mat.get("matrix_provenance_status") or "user_uploaded_matrix"
    verified_scale = (geo_sra or {}).get("verified_matrix_scale") or {}
    policy_triggers: dict[str, Any] = {}

    decl_clean = declared_representation.strip() if isinstance(declared_representation, str) and declared_representation.strip() else None
    if decl_clean == "unknown":
        decl_clean = None

    # Never guess expression scale from numeric patterns or filenames: use authoritative SHA-256
    # verification first, explicit non-guessed user confirmation second, else record unknown/unavailable.
    ver_layer = representation_verification_layer or "unavailable"
    rep_citation: str | None = None
    if verified_scale.get("verified"):
        auth_rep = str(verified_scale["representation"])
        if decl_clean and decl_clean != auth_rep:
            rep_value = decl_clean
            ver_layer = representation_verification_layer or "user_confirmed"
            policy_triggers["scale_contradicted"] = True
            policy_triggers["scale_contradiction_detail"] = (
                f"Declared representation '{decl_clean}' contradicts authoritative NCBI GEO rnaseq_counts "
                f"representation '{auth_rep}' (SHA-256 {verified_scale.get('sha256')})."
            )
        else:
            rep_value = auth_rep
            ver_layer = "source_verified"
            rep_citation = str(verified_scale.get("source_url") or "NCBI GEO rnaseq_counts verified SHA-256")
    elif decl_clean and ver_layer in {"source_verified", "user_confirmed"}:
        rep_value = decl_clean
        rep_citation = f"Confirmed expression representation ({rep_value})"
    else:
        rep_value = "unknown"
        ver_layer = "unavailable"
        rep_citation = None

    sources_checked = (geo_sra or {}).get("sources_checked") or []
    src_hashes = _sha_list(*(s.get("sha256") for s in sources_checked if s.get("status") == "ok"))
    sra_sum = ((geo_sra or {}).get("sra_runinfo") or {}).get("summary") or {}
    read_spec_sum = (geo_sra or {}).get("read_spec") or {}
    read_spec_exps = (geo_sra or {}).get("read_spec_experiments") or {}
    series_info = (geo_sra or {}).get("series_info") or {}
    sra_cov = (geo_sra or {}).get("sra_run_coverage") or {}
    quant_cov = (geo_sra or {}).get("quantified_matrix_coverage") or {}

    all_matched_scope = (
        bool(sra_cov.get("matched"))
        and sra_cov.get("matched") == sra_cov.get("total_geo_samples")
        and not quant_cov.get("excluded_samples")
    )
    sample_scope = "all_included_samples" if all_matched_scope else "partial_or_unverified"

    claims: dict[str, dict[str, Any]] = {}
    adj = dict(user_adjudications or {})

    # 1. Library preparation & instrument platform (from SRA RunInfo or GEO series_matrix)
    sel = _single_or_summary(sra_sum.get("library_selections") or [])
    model = _single_or_summary(sra_sum.get("models") or [])
    if sel or model:
        lib_val = f"{model or 'unknown_platform'} | {sel or 'unknown_selection'}"
        runinfo_srcs = [s for s in sources_checked if "runinfo" in str(s.get("url", "")) and s.get("status") == "ok"]
        lib_hashes = _sha_list(*(s.get("sha256") for s in runinfo_srcs))
        lp_adj = adj.get("library_preparation") or {}
        claims["library_preparation"] = {
            "value": lib_val,
            "citation": runinfo_srcs[0]["url"] if runinfo_srcs else "GEO/SRA record",
            "source_scope": "study",
            "source_level": "sra_runinfo" if runinfo_srcs else "geo_series_matrix",
            "evidence_sha256": lib_hashes,
            "evidence_quality": "source_verified" if lib_hashes else "partially_supported",
            "applicability": "APPLIES",
            "applicability_basis": "Sequencing library preparation and instrument reported per GSM->SRX->SRR in SRA RunInfo.",
            "applicability_evidence": lib_hashes or [s.get("url", "sra_runinfo") for s in runinfo_srcs] or ["geo_sra"],
            "complete": True,
            "sample_scope": sample_scope,
            **(
                {
                    "impact": lp_adj.get("impact"),
                    "impact_basis": lp_adj.get("impact_basis"),
                    "impact_evidence": lp_adj.get("impact_evidence", []),
                    "bounded_limits_purpose": lp_adj.get("bounded_limits_purpose"),
                    "purpose_adjudication_basis": lp_adj.get("purpose_adjudication_basis"),
                    "purpose_adjudication_evidence": lp_adj.get("purpose_adjudication_evidence", []),
                }
                if lp_adj else {}
            ),
        }

    # 2. Library layout (SINGLE vs PAIRED from SRA RunInfo)
    layout = _single_or_summary(sra_sum.get("library_layouts") or [])
    if layout:
        runinfo_srcs = [s for s in sources_checked if "runinfo" in str(s.get("url", "")) and s.get("status") == "ok"]
        l_hashes = _sha_list(*(s.get("sha256") for s in runinfo_srcs))
        ll_adj = adj.get("library_layout") or {}
        claims["library_layout"] = {
            "value": layout,
            "citation": runinfo_srcs[0]["url"] if runinfo_srcs else "SRA RunInfo",
            "source_scope": "study",
            "source_level": "sra_runinfo",
            "evidence_sha256": l_hashes,
            "evidence_quality": "source_verified" if l_hashes else "partially_supported",
            "applicability": "APPLIES",
            "applicability_basis": "Library layout (SINGLE/PAIRED) verified per run in SRA RunInfo.",
            "applicability_evidence": l_hashes or ["sra_runinfo"],
            "complete": True,
            "sample_scope": sample_scope,
            **(
                {
                    "impact": ll_adj.get("impact"),
                    "impact_basis": ll_adj.get("impact_basis"),
                    "impact_evidence": ll_adj.get("impact_evidence", []),
                    "bounded_limits_purpose": ll_adj.get("bounded_limits_purpose"),
                    "purpose_adjudication_basis": ll_adj.get("purpose_adjudication_basis"),
                    "purpose_adjudication_evidence": ll_adj.get("purpose_adjudication_evidence", []),
                }
                if ll_adj else {}
            ),
        }

    # 3. Read length (verified via SINGLE avgLength or PAIRED SRA Experiment XML READ_SPEC; never guessed!)
    avg_lens = sra_sum.get("avg_lengths_bases_per_spot") or []
    mate_structs = read_spec_sum.get("mate_structures") or []
    rl_adj = adj.get("read_length") or {}
    xml_srcs = [s for s in sources_checked if "efetch.fcgi" in str(s.get("url", "")) and s.get("status") == "ok"]
    runinfo_srcs = [s for s in sources_checked if "runinfo" in str(s.get("url", "")) and s.get("status") == "ok"]
    rl_hashes = _sha_list(*(s.get("sha256") for s in (runinfo_srcs + xml_srcs)))

    if mate_structs:
        rl_val = _single_or_summary(mate_structs)
        rl_complete = True
        rl_quality = "source_verified" if rl_hashes else "partially_supported"
        rl_citation = xml_srcs[0]["url"] if xml_srcs else "SRA Experiment XML READ_SPEC + RunInfo"
    elif layout == "SINGLE" and len(avg_lens) == 1:
        rl_val = f"1 x {avg_lens[0]} bp (SINGLE, SRA RunInfo avgLength={avg_lens[0]})"
        rl_complete = True
        rl_quality = "source_verified" if rl_hashes else "partially_supported"
        rl_citation = runinfo_srcs[0]["url"] if runinfo_srcs else "SRA RunInfo"
    elif layout == "PAIRED" and avg_lens:
        # Never infer mate read length from paired avgLength alone when READ_SPEC is missing!
        rl_val = f"PAIRED avgLength={avg_lens[0]} bases/spot (mate read length unverified; READ_SPEC unavailable)"
        rl_complete = False
        rl_quality = "partially_supported"
        rl_citation = runinfo_srcs[0]["url"] if runinfo_srcs else "SRA RunInfo"
    else:
        rl_val = None
        rl_complete = False
        rl_quality = "unavailable"
        rl_citation = None

    if rl_val:
        claims["read_length"] = {
            "value": rl_val,
            "citation": rl_citation,
            "source_scope": "study",
            "source_level": "sra_experiment_xml" if mate_structs else "sra_runinfo",
            "evidence_sha256": rl_hashes,
            "evidence_quality": rl_quality,
            "applicability": "APPLIES" if rl_complete else "UNRESOLVED",
            "applicability_basis": (
                "Per-mate biological read structure verified from SRA Experiment XML READ_SPEC + RunInfo."
                if mate_structs or layout == "SINGLE"
                else None
            ),
            "applicability_evidence": rl_hashes if rl_complete else [],
            "complete": rl_complete,
            "missing_route": None if rl_complete else "need_fact",
            "missing_fact_key": None if rl_complete else "paired_mate_read_length_read_spec",
            "sample_scope": sample_scope,
            **(
                {
                    "impact": rl_adj.get("impact"),
                    "impact_basis": rl_adj.get("impact_basis"),
                    "impact_evidence": rl_adj.get("impact_evidence", []),
                    "bounded_limits_purpose": rl_adj.get("bounded_limits_purpose"),
                    "purpose_adjudication_basis": rl_adj.get("purpose_adjudication_basis"),
                    "purpose_adjudication_evidence": rl_adj.get("purpose_adjudication_evidence", []),
                }
                if rl_adj else {}
            ),
        }

    # 4. Gene-level calculation / scale (never guess from numeric heuristics; record unavailable honestly)
    if rep_value != "unknown" and ver_layer in {"source_verified", "user_confirmed"} and not policy_triggers.get("scale_contradicted"):
        qnorm_adj = adj.get("gene_level_value_calculation_normalization") or {}
        if ver_layer == "source_verified":
            cit = qnorm_adj.get("citation") or rep_citation or (
                "Verified against authoritative NCBI GEO rnaseq_counts source SHA-256"
            )
            qual = "source_verified"
            slevel = "ncbi_geo_rnaseq_counts"
            q_hashes = _sha_list(verified_scale.get("sha256"), *src_hashes)
        else:
            cit = qnorm_adj.get("citation") or rep_citation or f"User-confirmed expression representation ({rep_value})"
            qual = "user_confirmed"
            slevel = "matrix_and_user_confirmation"
            q_hashes = src_hashes
        claims["gene_level_value_calculation_normalization"] = {
            "value": rep_value,
            "citation": cit,
            "source_scope": "study",
            "source_level": slevel,
            "evidence_sha256": q_hashes,
            "evidence_quality": qual,
            "complete": True,
            "sample_scope": sample_scope,
        }
        if verified_scale.get("verified") and "quantification_approach" not in claims:
            claims["quantification_approach"] = {
                "value": "NCBI GEO uniformly processed RNA-seq gene-level pipeline (HISAT2 + Subread featureCounts on GRCh38.p13)",
                "citation": "https://www.ncbi.nlm.nih.gov/geo/info/rnaseqcounts.html",
                "source_scope": "study",
                "source_level": "ncbi_geo_rnaseq_counts",
                "evidence_sha256": q_hashes,
                "evidence_quality": "source_verified",
                "complete": True,
                "sample_scope": sample_scope,
            }

    # Note: Do NOT attribute author !Sample_data_processing to NCBI-reprocessed matrices!
    author_notes = []
    if series_info.get("samples"):
        first_proc = series_info["samples"][0].get("author_data_processing_record") or []
        author_notes = first_proc

    discovery_provenance = {
        "matrix_provenance_status": provenance_status,
        "author_pipeline_quarantined": provenance_status == "ncbi_geo_rnaseq_counts_reprocessed",
        "author_data_processing_excerpt": author_notes[:2],
        "ncbi_methodology_reference": (
            "https://github.com/ncbi/rnaseq_gene_counts"
            if provenance_status == "ncbi_geo_rnaseq_counts_reprocessed"
            else None
        ),
        "captcha_gated_sources_untouched": [
            {
                "url": "https://www.ncbi.nlm.nih.gov/geo/info/rnaseq_counts.html",
                "status": "unavailable_source_blocked",
                "reason": "reCAPTCHA gate (never bypassed)",
            }
        ] if provenance_status == "ncbi_geo_rnaseq_counts_reprocessed" else [],
        "gse": (geo_sra or {}).get("gse"),
        "bioproject": (geo_sra or {}).get("bioproject"),
        "sra_run_coverage": {
            "matched": sra_cov.get("matched", 0),
            "total_geo_samples": sra_cov.get("total_geo_samples", 0),
            "missing_gsm": sra_cov.get("missing_gsm", []),
        },
        "quantified_matrix_coverage": quant_cov,
        "read_spec_verified": bool(read_spec_sum.get("read_spec_verified")),
        "mate_structures": mate_structs,
        "expression_scale_status": rep_value if rep_value != "unknown" else "unknown/unavailable",
        "expression_scale_verification": ver_layer,
        "default_user_purpose": {
            "id": DEFAULT_USER_PURPOSE_ID,
            "label": DEFAULT_USER_PURPOSE_LABEL,
        },
        "sources_checked": [
            {k: v for k, v in s.items() if k != "data"}
            for s in sources_checked
        ],
    }

    # Build base policy triggers for this study
    policy_triggers.update({
        "read_spec_attempted": bool(xml_srcs) or any("efetch.fcgi" in str(s.get("url", "")) for s in sources_checked),
    })

    estimand_class = None
    if rep_value == "counts":
        estimand_class = "E1"
    elif rep_value == "estimated_counts":
        estimand_class = "E2"

    return {
        "j02_claims": claims,
        "discovery_provenance": discovery_provenance,
        "policy_triggers": policy_triggers,
        "estimand_class": estimand_class,
        "verified_representation": rep_value,
        "representation_citation": rep_citation,
        "matrix_provenance_status": provenance_status,
        "representation_verification_layer": ver_layer,
        "biological_model_type": meta.get("biological_model_hint"),
        "cell_line_or_model": meta.get("cell_line_hint"),
        "default_purpose": {
            "id": DEFAULT_USER_PURPOSE_ID,
            "label": DEFAULT_USER_PURPOSE_LABEL,
        },
    }


def detect_cross_study_triggers(studies: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Derive cross-study policy_triggers (layout/length disparity, kit-in-same-class, missing READ_SPEC)."""
    layouts: dict[str, str] = {}
    read_lens: dict[str, str] = {}
    selections: dict[str, str] = {}
    platforms: dict[str, str] = {}

    for st in studies:
        sid = st["study_id"]
        claims = st.get("j02_claims") or {}
        if "library_layout" in claims and claims["library_layout"].get("value"):
            layouts[sid] = str(claims["library_layout"]["value"])
        if "read_length" in claims and claims["read_length"].get("value"):
            read_lens[sid] = str(claims["read_length"]["value"])
        if "library_preparation" in claims and claims["library_preparation"].get("value"):
            lp = str(claims["library_preparation"]["value"])
            if "|" in lp:
                plat, sel = [p.strip() for p in lp.split("|", 1)]
                platforms[sid] = plat
                selections[sid] = sel

    out: dict[str, dict[str, Any]] = {st["study_id"]: dict(st.get("policy_triggers") or {}) for st in studies}
    uniq_layouts = set(layouts.values())
    uniq_lens = set(read_lens.values())
    uniq_sels = set(selections.values())
    uniq_plats = set(platforms.values())

    has_layout_disparity = len(uniq_layouts) > 1 or len(uniq_lens) > 1
    same_sel_diff_kit = len(uniq_sels) == 1 and len(uniq_plats) > 1

    for st in studies:
        sid = st["study_id"]
        trig = out[sid]
        adj = st.get("user_adjudications") or {}
        if same_sel_diff_kit:
            trig["same_selection_class_diff_kit"] = True
        if has_layout_disparity:
            if adj.get("layout_length_decision"):
                trig.pop("layout_length_trigger", None)
                trig.pop("layout_length_reason", None)
            else:
                trig["layout_length_trigger"] = "exploratory_limitation"
                trig["layout_length_reason"] = (
                    f"Sequencing layout/read-length disparity across studies ({sorted(uniq_layouts)}, {sorted(uniq_lens)}) "
                    f"evaluated under default purpose '{DEFAULT_USER_PURPOSE_LABEL}': does not establish incompatibility; "
                    "recorded as transparent quantitative limitation."
                )
    return out


def build_additional_info_requests(
    studies: list[dict[str, Any]],
    *,
    space: str = "SP-T",
) -> list[dict[str, Any]]:
    """Build Additional Dataset Information items ONLY for genuine contradictions or explicit manual adjudication.

    Under the Owner-approved default Exploratory Analysis & Pattern Discovery V1 policy,
    missing/unavailable technical facts (such as unverified scale when authoritative sources have
    no match, or sequencing layout/read-length differences) do NOT generate mandatory user questions.
    """
    requests: list[dict[str, Any]] = []
    cross_triggers = detect_cross_study_triggers(studies)

    for st in studies:
        sid = st["study_id"]
        insp = st.get("inspection") or {}
        mat = insp.get("matrix") or {}
        obs = mat.get("observed_numeric_properties") or {}
        hint = mat.get("inferred_representation_hint") or {}
        disc = st.get("discovery_provenance") or {}
        sources = [s.get("url") for s in (disc.get("sources_checked") or []) if s.get("url")]
        trigs = st.get("policy_triggers") or {}

        # Only ask about scale when an explicit contradiction exists or the user explicitly chose SP-C
        # without verified raw counts.
        if trigs.get("scale_contradicted") or (space == "SP-C" and st.get("representation") != "counts"):
            requests.append({
                "item_id": f"{sid}:representation_confirm",
                "study_id": sid,
                "category": "SCALE_CONTRADICTION" if trigs.get("scale_contradicted") else "NEED_FACT",
                "field": "representation",
                "title": (
                    f"Resolve contradicted expression scale for {sid}"
                    if trigs.get("scale_contradicted")
                    else f"Verify raw integer counts for SP-C integration ({sid})"
                ),
                "why_needed": trigs.get("scale_contradiction_detail") or (
                    "SP-C strict raw integer count space requires verified uncorrected count scale."
                ),
                "sources_checked": sources or ["Uploaded matrix header & numeric summary"],
                "skippable": False,
                "skip_consequence": "Cannot proceed in the affected strict mode while scale contradiction or SP-C requirement remains unresolved.",
                "options": ["TPM", "counts", "FPKM", "RPKM", "FPKM-UQ", "estimated_counts", "CPM"],
                "suggested_value": st.get("representation") or "unknown",
                "filtered_tpm_possible": bool(hint.get("filtered_tpm_possible")),
            })

        # Optional advisory filtered-TPM check only when TPM is explicitly verified/declared with sum < 1e6
        if (
            st.get("representation") == "TPM"
            and (st.get("representation_verification_layer") in {"source_verified", "user_confirmed"})
            and hint.get("filtered_tpm_possible")
            and not st.get("filtered_tpm_universe")
            and not (st.get("user_adjudications") or {}).get("filtered_tpm_reviewed")
        ):
            requests.append({
                "item_id": f"{sid}:filtered_tpm_universe",
                "study_id": sid,
                "category": "NEED_FACT",
                "field": "filtered_tpm_universe",
                "title": f"Optional: confirm filtered-universe TPM status for {sid}",
                "why_needed": (
                    f"Column sum median ({obs.get('column_sum_median')}) is below 1,000,000. Under AMEND-V1-J02-0.3, "
                    "gene-filtered TPM is valid without silent re-normalization when confirmed."
                ),
                "sources_checked": ["Uploaded matrix column sums", *(sources[:2])],
                "skippable": True,
                "skip_consequence": "Matrix retains standard R-04 closure handling if skipped.",
                "options": ["true", "false"],
                "suggested_value": "true",
            })

    # Layout / read-length disparity only asks user when an explicit manual review route is triggered.
    any_manual_layout = any(
        trig.get("layout_length_trigger") == "need_decision"
        for trig in cross_triggers.values()
    )
    if any_manual_layout:
        summary_vals = [
            f"{st['study_id']}: {((st.get('j02_claims') or {}).get('read_length') or {}).get('value') or ((st.get('j02_claims') or {}).get('library_layout') or {}).get('value')}"
            for st in studies
        ]
        requests.append({
            "item_id": "pair:layout_length_adjudication",
            "study_id": "ALL",
            "category": "NEED_DECISION",
            "field": "layout_length_decision",
            "title": "Adjudicate sequencing layout / read-length disparity across studies",
            "why_needed": (
                f"SRA RunInfo / Experiment XML READ_SPEC shows different layouts or read lengths ({'; '.join(summary_vals)})."
            ),
            "sources_checked": ["SRA RunInfo CSV", "NCBI SRA Experiment XML (READ_SPEC)"],
            "skippable": True,
            "skip_consequence": (
                "Evaluated under default Exploratory Analysis & Pattern Discovery purpose."
            ),
            "options": [
                "accept_with_limitations",
                "bounded_does_not_limit_purpose",
                "require_manual_review",
            ],
            "suggested_value": "accept_with_limitations",
        })

    return requests


def discover_study_evidence(
    *,
    study_id: str,
    matrix_path: Path,
    matrix_sha256: str | None = None,
    metadata_path: Path | None = None,
    gse: str | None = None,
    bioproject: str | None = None,
    declared_representation: str | None = None,
    representation_verification_layer: str | None = None,
    cache_dir: Path | None = None,
    local_search_dirs: list[Path] | None = None,
    allow_network: bool = True,
    fetch_read_spec: bool = True,
    fetcher: Any = None,
    user_adjudications: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Full end-to-end discovery pipeline for one study: inspect -> GEO/SRA -> claims."""
    insp = inspect_uploaded_study(matrix_path=matrix_path, metadata_path=metadata_path, study_id=study_id)
    acc = insp.get("accessions") or {}
    ncbi_match = (insp.get("matrix") or {}).get("ncbi_filename_match") or {}
    resolved_gse = gse or ncbi_match.get("gse") or (acc["gse"][0] if acc.get("gse") else None)
    resolved_prj = bioproject or (acc["prjna"][0] if acc.get("prjna") else None)
    mat_samples = (insp.get("matrix") or {}).get("sample_ids") or []
    mat_sha = matrix_sha256 or (sha256_file(Path(matrix_path)) if Path(matrix_path).is_file() else None)

    geo_sra = None
    if resolved_gse or resolved_prj:
        kwargs: dict[str, Any] = {
            "gse": resolved_gse,
            "bioproject": resolved_prj,
            "matrix_sample_ids": mat_samples,
            "matrix_sha256": mat_sha,
            "ncbi_filename_kind": ncbi_match.get("matrix_kind"),
            "genome_build": ncbi_match.get("genome_build"),
            "cache_dir": cache_dir,
            "local_search_dirs": local_search_dirs,
            "allow_network": allow_network,
            "fetch_read_spec": fetch_read_spec,
        }
        if fetcher is not None:
            kwargs["fetcher"] = fetcher
        geo_sra = discover_geo_sra_for_study(**kwargs)

    built = build_j02_claims_from_discovery(
        insp,
        geo_sra,
        declared_representation=declared_representation,
        representation_verification_layer=representation_verification_layer,
        user_adjudications=user_adjudications,
    )
    return {
        "study_id": study_id,
        "gse": resolved_gse,
        "bioproject": (geo_sra or {}).get("bioproject") or resolved_prj,
        "inspection": insp,
        "geo_sra": geo_sra,
        **built,
    }
