"""N-study SP-T integration with V-01 exact recomputation (design §8, §10).

Genes: intersection of canonical IDs (sorted); no zero-fill; presence table kept.
Samples: retained samples whose tissue is shared by every study in the group.
Values: T-03 log2(TPM + c_T) with one c_T per group (D4).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .. import rule_versions
from ..provenance import sha256_file, _software_versions
from ..records import Outcome
from ..transforms import offset_sensitivity
from ._num import close_column, column_total, log2_offset, sum_rows
from .model import Exclusion, StudyRun
from .parse import INT64_MAX, exact_int64_sum, read_integer_matrix, read_matrix, write_integer_matrix, write_matrix

TPM_TOTAL = 1_000_000.0
STANDING_LIMITATIONS = (
    "Transformations aligned measurement scale only; they do not establish biological "
    "comparability (J-02/J-03 records state what was assessed).",
    "Cross-study TPM comparisons carry the limits described by Zhao et al. 2020 (plan-cited).",
    "No joint statistical inference was run (J-03).",
    "Batch correction not applied: B-03/B-04 remain disabled until E-BATCH and Set B pass.",
    "Validation status: E-UNIV (closure) and E-OFFSET (c_T) experiments and Set B validation "
    "are pending; results are development outputs.",
)


class GroupError(ValueError):
    """The group cannot produce a matrix; the reason is reported."""


SPP_STANDING_LIMITATIONS = (
    "Transformations aligned measurement scale only; they do not establish biological "
    "comparability (J-02/J-03 records state what was assessed).",
    "SP-P values are log2(CPM + c_P) from counts, estimated counts or per-sample-scaled "
    "normalized counts (T-01); no gene-length or composition correction is applied, and a "
    "source's TMM/DESeq2/UQ composition correction is not carried over (D6).",
    "No joint statistical inference was run (J-03).",
    "Batch correction not applied: B-03/B-04 remain disabled until E-BATCH and Set B pass.",
    "Validation status: E-UNIV (closure) and E-OFFSET (c_P) experiments and Set B validation "
    "are pending; results are development outputs.",
)
SPC_STANDING_LIMITATIONS = (
    "Transformations aligned study universe and identifiers only; they do not establish biological "
    "comparability (J-02/J-03 records state what was assessed).",
    "SP-C outputs uncorrected exact non-negative raw integer counts (R1); no library-size closure, "
    "scaling, normalization, gene-length adjustment, or log transformation is applied.",
    "Downstream statistical modeling must account for library depth and batch covariates; "
    "no joint statistical inference was run (J-03).",
    "Batch correction not applied: B-03/B-04 remain disabled until E-BATCH and Set B pass "
    "(ComBat-seq remains disabled in V1).",
    "Validation status: E-UNIV and Set B validation are pending; SP-C values are exact "
    "unmodified source integer counts over shared canonical genes.",
)
SPACE_VALUE = {"SP-T": ("log2(TPM + c_T)", "offset_c_T", STANDING_LIMITATIONS),
               "SP-P": ("log2(CPM + c_P)", "offset_c_P", SPP_STANDING_LIMITATIONS),
               "SP-C": ("uncorrected raw integer counts", None, SPC_STANDING_LIMITATIONS)}


def group_space(studies: list[str], runs: dict[str, StudyRun]) -> str:
    """J-01: one space per group. All-R1 counts belong to SP-C when run in SP-C."""
    spaces = {runs[s].space for s in studies}
    if len(spaces) != 1:
        raise GroupError(f"studies are prepared in different spaces {sorted(spaces)} (J-01)")
    space = spaces.pop()
    if space == "SP-P" and all(runs[s].representation_class == "R1" for s in studies):
        raise GroupError("every study in the group is R1 counts: the group belongs to SP-C "
                         "(run with space='SP-C'); SP-P is for groups with an R2 or R3 member")
    if space == "SP-C" and any(runs[s].representation_class != "R1" for s in studies):
        raise GroupError("SP-C only integrates uncorrected R1 raw integer count studies (J-01)")
    return space


def _check_offset(offset: float) -> float:
    if isinstance(offset, bool) or not isinstance(offset, (int, float)):
        raise ValueError("T-03 offset c_T must be a positive finite number")
    offset = float(offset)
    if not np.isfinite(offset) or offset <= 0:
        raise ValueError("T-03 offset c_T must be a positive finite number")
    return offset


def build_group(studies: list[str], runs: dict[str, StudyRun], offset: float):
    """Pure computation: returns (primary matrix, linear matrix, presence, ledger, exclusions)."""
    if len(studies) < 2:
        raise GroupError("integration needs at least two studies")
    for s in studies:
        if runs[s].status != "admitted":
            raise GroupError(f"{s} is not an admitted study run")
    if len({runs[s].annotation.sha256 for s in studies}) != 1:
        raise GroupError("studies use different pinned annotations (J-01)")
    space = group_space(studies, runs)
    if space != "SP-C":
        offset = _check_offset(offset)
    tissues = set.intersection(*(runs[s].tissues() for s in studies))
    if not tissues:
        raise GroupError("no tissue shared by every study in the group")
    study_genes = {s: runs[s].genes for s in studies}
    shared = sorted(set.intersection(*(study_genes[s] for s in studies)))
    if not shared:
        raise GroupError("no shared genes; no integrated matrix can be produced")
    ledger, exclusions, blocks = [], [], []
    for s in studies:
        run = runs[s]
        info = run.sample_info
        keep = [smp for smp in run.samples if info.loc[smp, "tissue"] in tissues]
        for smp in run.samples:
            included = smp in keep
            ledger.append({"study": s, "sample": smp, "column": f"{s}:{smp}",
                           "tissue": info.loc[smp, "tissue"],
                           "condition": info.loc[smp, "condition"],
                           "tissue_original": info.loc[smp].get("tissue_original", ""),
                           "condition_original": info.loc[smp].get("condition_original", ""),
                           "donor_id": str(info.loc[smp].get("donor_id", "")),
                           "shared_donor": False,
                           "status": "included" if included else "excluded",
                           "reason": "" if included else
                           "tissue not shared by every study in this group"})
            if not included:
                exclusions.append(Exclusion("sample", s, smp, "M-03", "note",
                                            "tissue not shared by every study in this group",
                                            "a study of this tissue in the same group"))
        if not keep:
            raise GroupError(f"{s} has no sample of the group's common tissue")
        block = run.linear_tpm.loc[shared, keep].copy()
        if space == "SP-C":
            arr_b = block.to_numpy(copy=False)
            if arr_b.dtype == np.bool_ or not np.issubdtype(arr_b.dtype, np.integer):
                raise GroupError(f"{s} linear matrix is not exact integer dtype for SP-C")
            block = block.astype(np.int64, copy=False)
        block.columns = [f"{s}:{smp}" for smp in keep]
        blocks.append(block)
    linear = pd.concat(blocks, axis=1, verify_integrity=True)
    if space == "SP-C":
        linear = linear.astype(np.int64, copy=False)
        logged = linear
    else:
        logged = pd.DataFrame(log2_offset(linear.to_numpy(dtype=np.float64), offset),
                              index=linear.index, columns=linear.columns)
    union = sorted(set().union(*(study_genes[s] for s in studies)))
    presence = pd.DataFrame({s: [g in study_genes[s] for g in union] for s in studies},
                            index=union)
    presence.index.name = "gene_id"
    return logged, linear, presence, ledger, exclusions


def recompute_from_sources(studies: list[str], runs: dict[str, StudyRun], offset: float,
                           genes: list[str], columns: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """V-01: re-derive every integrated value from the hashed source file and run records.

    Independent of the in-memory matrices: re-reads each source, checks its hash,
    re-maps identifiers, re-applies the recorded closure and N-03 decisions.
    Returns (linear TPM/CPM/raw counts, log2(value + c) or exact raw counts for SP-C).
    """
    from .mapping import map_ids

    space = runs[studies[0]].space if studies else "SP-T"
    col_pos = {c: k for k, c in enumerate(columns)}
    if space == "SP-C":
        lin_int = np.empty((len(genes), len(columns)), dtype=np.int64)
        for s in studies:
            run = runs[s]
            if sha256_file(run.upload.matrix_path) != run.matrix_sha256:
                raise AssertionError(f"V-01: {s} source matrix changed since preparation")
            parsed = read_integer_matrix(run.upload.matrix_path, allow_na=bool(run.na_row_positions))
            na_rows = set(run.na_row_positions)
            all_labels = [str(g) for g in parsed.frame.index]
            all_samples = [str(c) for c in parsed.frame.columns]
            keep = [i for i in range(len(all_labels)) if i not in na_rows]
            labels = [all_labels[i] for i in keep]
            raw = parsed.frame.to_numpy(dtype=np.int64, copy=False)[keep]
            mapping = map_ids(labels, run.annotation, run.upload.id_namespace).mapping
            sources: dict[str, list[int]] = {}
            for i, lbl in enumerate(labels):
                if lbl in mapping:
                    sources.setdefault(mapping[lbl], []).append(i)
            closure = {c["sample"]: c for c in run.closure}
            n03 = {d["gene"]: d for d in run.n03_decisions}
            for column in [c for c in columns if c.startswith(f"{s}:")]:
                sample = column[len(s) + 1:]
                col = raw[:, all_samples.index(sample)]
                total = exact_int64_sum(col)
                if total != int(closure[sample]["original_sum"]):
                    raise AssertionError(f"V-01: {column} integer total differs from the run record")
                for g_pos, gene in enumerate(genes):
                    idx = sources[gene]
                    if len(idx) == 1:
                        value = int(col[idx[0]])
                    else:
                        decision = n03[gene]
                        if decision["step"] in (1, 2):
                            value = int(col[idx[[labels[i] for i in idx].index(decision["kept_row"])]])
                        elif decision["step"] == 3:
                            value = exact_int64_sum(col[idx])
                        else:
                            raise AssertionError(f"V-01: {gene} was N-03 step 4 but is integrated")
                    if value < 0 or value > INT64_MAX:
                        raise AssertionError(f"V-01: {gene}/{column} exceeds non-negative int64 range")
                    lin_int[g_pos, col_pos[column]] = value
        return lin_int, lin_int

    lin = np.empty((len(genes), len(columns)), dtype=np.float64)
    for s in studies:
        run = runs[s]
        if sha256_file(run.upload.matrix_path) != run.matrix_sha256:
            raise AssertionError(f"V-01: {s} source matrix changed since preparation")
        parsed = read_matrix(run.upload.matrix_path)
        na_rows = set(run.na_row_positions)
        keep = [i for i in range(len(parsed.row_labels)) if i not in na_rows]
        labels = [parsed.row_labels[i] for i in keep]
        raw = parsed.values[keep]
        mapping = map_ids(labels, run.annotation, run.upload.id_namespace).mapping
        sources: dict[str, list[int]] = {}
        for i, lbl in enumerate(labels):
            if lbl in mapping:
                sources.setdefault(mapping[lbl], []).append(i)
        closure = {c["sample"]: c for c in run.closure}
        n03 = {d["gene"]: d for d in run.n03_decisions}
        for column in [c for c in columns if c.startswith(f"{s}:")]:
            sample = column[len(s) + 1:]
            col = raw[:, parsed.sample_ids.index(sample)]
            total = column_total(col)
            if total != closure[sample]["original_sum"]:
                raise AssertionError(f"V-01: {column} total differs from the run record")
            if run.space == "SP-T" and run.representation_class in {"R4", "R_UNK"} \
                    and closure[sample]["factor"] == 1.0 \
                    and closure[sample]["action"].startswith("unchanged"):
                closed = col.copy()
            else:
                closed = close_column(col, total, TPM_TOTAL)
            for g_pos, gene in enumerate(genes):
                idx = sources[gene]
                if len(idx) == 1:
                    value = closed[idx[0]]
                else:
                    decision = n03[gene]
                    if decision["step"] in (1, 2):
                        value = closed[idx[[labels[i] for i in idx].index(decision["kept_row"])]]
                    elif decision["step"] == 3:
                        value = sum_rows(closed[idx][:, None])[0]
                    else:
                        raise AssertionError(f"V-01: {gene} was N-03 step 4 but is integrated")
                lin[g_pos, col_pos[column]] = value
    return lin, log2_offset(lin, offset)


def study_condition_structure(ledger: list[dict]) -> dict:
    """M-07 (structural, no thresholds): none / partial / complete / not_applicable."""
    levels: dict[str, set[str]] = {}
    for row in ledger:
        if row["status"] == "included" and row["condition"]:
            levels.setdefault(row["condition"], set()).add(row["study"])
    if len({r["study"] for r in ledger if r["status"] == "included"}) < 2 or not levels:
        structure = "not_applicable"
    elif all(len(studies) >= 2 for studies in levels.values()):
        structure = "none"
    elif all(len(studies) == 1 for studies in levels.values()):
        structure = "complete"
    else:
        structure = "partial"
    return {"rule_id": "M-07", "rule_version": rule_versions.rule_version("M-07"),
            "structure": structure,
            "condition_levels": {k: sorted(v) for k, v in sorted(levels.items())},
            "samples_without_condition": sum(1 for r in ledger
                                             if r["status"] == "included" and not r["condition"])}


def assess_donor_overlap(ledger: list[dict]) -> dict:
    """M-05: exact study-qualified donor ID overlap across studies (all samples kept)."""
    included = [row for row in ledger if row.get("status") == "included"]
    studies_all = sorted({row["study"] for row in included})
    by_donor_studies: dict[str, set[str]] = {}
    by_donor_samples: dict[str, list[str]] = {}
    studies_with_ids: set[str] = set()
    for row in included:
        donor_id = row.get("donor_id") or ""
        if donor_id:
            studies_with_ids.add(row["study"])
            by_donor_studies.setdefault(donor_id, set()).add(row["study"])
            by_donor_samples.setdefault(donor_id, []).append(row["column"])

    shared_donors = {
        donor_id: sorted(study_set)
        for donor_id, study_set in sorted(by_donor_studies.items())
        if len(study_set) >= 2
    }
    shared_donor_samples = {
        donor_id: sorted(by_donor_samples[donor_id])
        for donor_id in shared_donors
    }
    for row in ledger:
        donor_id = row.get("donor_id") or ""
        row["shared_donor"] = bool(row.get("status") == "included" and donor_id in shared_donors)

    studies_without_ids = sorted(set(studies_all) - studies_with_ids)
    if shared_donors:
        status = "overlap_detected"
        joint_inference = "limited"
    elif len(studies_with_ids) >= 2 and not studies_without_ids:
        status = "no_overlap_detected"
        joint_inference = "no_exact_overlap_detected"
    else:
        status = "not_assessed"
        joint_inference = "unknown_donor_overlap"

    return {
        "rule_id": "M-05",
        "rule_version": rule_versions.rule_version("M-05"),
        "status": status,
        "shared_donors": shared_donors,
        "shared_donor_samples": shared_donor_samples,
        "studies_with_donor_ids": sorted(studies_with_ids),
        "studies_without_donor_ids": studies_without_ids,
        "joint_inference": joint_inference,
    }


J03_CATALOGUE: dict[str, str] = {
    "L1": "Feature universe / gene-set incompleteness or excluded genes",
    "L2": "Study-condition confounding",
    "L3": "Donor overlap / non-independence across studies",
    "L4": "Upstream methodological / pipeline differences",
    "L5": "Metadata / tissue-evidence projection nuances",
    "L6": "Uncorrected batch and development validation status",
}


def build_group_ledger_preview(studies: list[str], runs: dict[str, StudyRun]) -> list[dict]:
    """Build lightweight common-tissue included sample ledger rows for M-07/M-05 inspection."""
    if not studies:
        return []
    tissues = set.intersection(*(runs[s].tissues() for s in studies))
    if not tissues:
        return []
    rows: list[dict] = []
    for s in sorted(studies):
        run = runs[s]
        info = run.sample_info
        if info is None:
            continue
        for smp in run.samples:
            tissue = str(info.loc[smp, "tissue"])
            if tissue not in tissues:
                continue
            rows.append({
                "study": s,
                "sample": smp,
                "column": f"{s}:{smp}",
                "tissue": tissue,
                "condition": str(info.loc[smp, "condition"]),
                "donor_id": str(info.loc[smp].get("donor_id", "")),
                "status": "included",
            })
    return rows


def grade_j01(
    studies: list[str],
    runs: dict[str, StudyRun],
    *,
    records: list | tuple = (),
    passes_gate: bool,
    structure: dict,
    donor_overlap: dict,
) -> dict:
    """J-01: deterministic T / Q / J grading kept conceptually separate from J-04 state."""
    studies = sorted(studies)
    spaces = {runs[s].space for s in studies}
    annotations = {runs[s].annotation.sha256 for s in studies}
    reps = {runs[s].representation for s in studies}

    tech_records = [r for r in records if r.rule_id in {"M-03", "M-01", "J-01"} and r.check_id not in {"M-03.tissue_evidence", "M-03.biological_model"}]
    has_reclosure = any(
        str(c.get("action", "")).startswith(("reclosed", "re-closed"))
        for s in studies for c in runs[s].closure
    )
    has_t02_conversion = any(
        str(c.get("action", "")).startswith("T-02")
        for s in studies for c in runs[s].closure
    )
    has_n03 = any(bool(runs[s].n03_decisions) for s in studies)
    has_n03_step3 = any(d.get("step") == 3 for s in studies for d in runs[s].n03_decisions)
    has_r5_limit = any(
        r.rule_id == "R-05" and r.outcome is Outcome.LIMITATION
        for s in studies for r in runs[s].records
    )

    # T: Technical admissibility and structural compatibility
    common_tissues = set.intersection(*(runs[s].tissues() for s in studies)) if studies else set()
    if any(r.outcome is Outcome.BLOCKED for r in tech_records) or (
        len(studies) >= 2 and not common_tissues
        and not any(r.check_id == "M-03.common_tissue" and r.outcome is Outcome.NEED_FACT for r in tech_records)
    ):
        t_grade = "incompatible"
        t_basis = "blocked technical admissibility (M-01/M-03)"
    elif (
        any(r.outcome in {Outcome.NEED_FACT, Outcome.NEED_DECISION, Outcome.NOT_ASSESSABLE} for r in tech_records)
        or len(spaces) != 1
        or len(annotations) != 1
    ):
        t_grade = "needs_review"
        t_basis = "different spaces/annotations or unconfirmed biological model/tissue label mapping"
    elif len(reps) > 1 or "unknown" in reps or has_reclosure or has_t02_conversion or has_n03:
        reasons = []
        if len(reps) > 1:
            reasons.append(f"harmonized representations {', '.join(sorted(r or '' for r in reps))}")
        if "unknown" in reps:
            reasons.append("unverified/unknown expression scale preserved verbatim for exploratory analysis")
        if has_reclosure:
            reasons.append("per-sample R-05 universe re-closure")
        if has_t02_conversion:
            reasons.append("deterministic T-02 TPM closure")
        if has_n03:
            reasons.append("N-03 many-to-one identifier resolution")
        t_grade = "conditional"
        t_basis = "technically admissible with deterministic preprocessing: " + "; ".join(reasons)
    else:
        t_grade = "compatible"
        t_basis = "same space, pinned annotation, common tissue, and identical representation without conversion"

    # Q: Quantitative and methodological comparability (decoupled from evidence_completeness, T-02 alone, and L5 alone)
    j02_records = [r for r in records if r.rule_id == "J-02"]
    r5_pair_records = [r for r in records if r.check_id == "R-05.shared_universe"]
    m03_model_records = [r for r in records if r.check_id in {"M-03.tissue_evidence", "M-03.biological_model"}]
    unavailable_components = sorted({
        str(r.evidence.get("component"))
        for r in j02_records
        if isinstance(r.evidence, dict)
        and r.evidence.get("evidence_status") in {"unavailable", "partially_supported", "indirect"}
        and r.evidence.get("component")
    })
    partial_j02 = bool(unavailable_components) or any(
        isinstance(r.evidence, dict) and r.evidence.get("limitation_kind") == "documentation_gap"
        for r in j02_records
    ) or any(
        r.outcome in {Outcome.NEED_FACT, Outcome.NEED_DECISION, Outcome.NOT_ASSESSABLE}
        for r in j02_records
    )
    evidence_completeness = "partial" if partial_j02 else "complete"

    j02_impact_limitations = sorted({
        r.decision_basis
        for r in j02_records
        if r.outcome is Outcome.LIMITATION
        and (
            not isinstance(r.evidence, dict)
            or bool(r.evidence.get("plausible_quantitative_impact", r.evidence.get("limitation_kind") != "documentation_gap"))
        )
    })
    open_q_records = [
        r for r in (j02_records + r5_pair_records)
        if r.outcome in {Outcome.NEED_FACT, Outcome.NEED_DECISION, Outcome.NOT_ASSESSABLE}
    ]
    blocked_q_records = [r for r in (j02_records + r5_pair_records) if r.outcome is Outcome.BLOCKED]

    has_r6_na_loss = any(
        r.rule_id == "R-06" and r.outcome is Outcome.LIMITATION
        for s in studies for r in runs[s].records
    )
    # Note: M-03 L5 cell-line heterogeneity (M-03.biological_model) & T-02 alone do not downgrade Q unless
    # plausible quantitative impact exists; M-03.tissue_evidence nuances and R-06 NA universe loss do condition Q.
    tissue_ev_records = [r for r in records if r.check_id == "M-03.tissue_evidence"]
    model_quant_impact = bool(tissue_ev_records) or has_r6_na_loss or any(
        r.check_id == "M-03.biological_model"
        and isinstance(r.evidence, dict)
        and bool(r.evidence.get("plausible_quantitative_impact", False))
        for r in m03_model_records
    )

    if blocked_q_records:
        q_grade = "incompatible"
        q_basis = "blocked quantitative/universe compatibility check"
    elif open_q_records:
        open_ids = sorted({r.check_id for r in open_q_records})
        q_grade = "not_assessable"
        q_basis = f"open quantitative/methodological evidence required: {', '.join(open_ids)}"
    elif j02_impact_limitations or model_quant_impact or has_r5_limit or has_reclosure or len(reps) > 1 or has_n03_step3:
        q_reasons = []
        if j02_impact_limitations:
            q_reasons.append(f"J-02 observed quantitative differences ({len(j02_impact_limitations)} factor(s))")
        if model_quant_impact:
            q_reasons.append("approved tissue-evidence nuances or R-06 NA gene loss")
        if has_r5_limit or has_reclosure:
            q_reasons.append("R-05 partial/re-closed quantification universe")
        if len(reps) > 1:
            q_reasons.append(f"mixed representations ({', '.join(sorted(r or '' for r in reps))})")
        if has_n03_step3:
            q_reasons.append("N-03 many-to-one sum aggregation")
        q_grade = "conditional"
        q_basis = "quantitative comparability conditioned on: " + "; ".join(q_reasons)
    elif evidence_completeness == "partial":
        q_grade = "uncontradicted_partial_evidence"
        q_basis = (
            "no observed quantitative difference in available evidence, but supporting/optional "
            f"evidence is incomplete ({len(unavailable_components)} component(s)); kept distinct from Q='high' and 'conditional'"
        )
    else:
        q_grade = "high"
        q_basis = "all J-02 methodological checks passed with complete universe, sufficient evidence, and uniform representation"

    # J: Joint statistical inference suitability (strictly independent of Q limitations)
    m07_struct = structure["structure"]
    m05_status = donor_overlap["status"]
    if not passes_gate:
        j_grade = "not_suitable"
        j_basis = f"integration gate is closed; joint inference unsupported (donor overlap status: {m05_status})"
    elif m07_struct == "complete":
        j_grade = "not_suitable"
        j_basis = f"M-07 study-condition structure is 'complete' (fully confounded with study); donor overlap status: {m05_status}"
    elif m07_struct == "partial" or m05_status == "overlap_detected":
        j_causes = []
        if m07_struct == "partial":
            j_causes.append("M-07 study-condition structure is 'partial'")
        if m05_status == "overlap_detected":
            j_causes.append(f"M-05 detected shared donor(s): {', '.join(sorted(donor_overlap['shared_donors']))}")
        else:
            j_causes.append(f"donor overlap status: {m05_status}")
        j_grade = "limited"
        j_basis = "; ".join(j_causes)
    else:
        j_grade = "suitable"
        j_basis = (
            f"integration gate open and M-07 structure is '{m07_struct}' "
            f"(donor overlap status: '{m05_status}'; Q='{q_grade}' kept separate)"
        )

    return {
        "rule_id": "J-01",
        "rule_version": rule_versions.rule_version("J-01"),
        "T": t_grade,
        "Q": q_grade,
        "J": j_grade,
        "definitions": {
            "T": "Technical admissibility and structural compatibility (space, pinned annotation, common tissue, preprocessing route).",
            "Q": "Quantitative and methodological comparability (J-02 checklist, R-05 universe completeness, representation harmonization, tissue-evidence nuances).",
            "J": "Joint statistical inference suitability (integration gate, M-07 study-condition confounding, M-05 detected donor overlap; conceptually separate from Q).",
        },
        "basis": {"T": t_basis, "Q": q_basis, "J": j_basis},
        "evidence": {
            "T": {
                "spaces": sorted(spaces),
                "annotation_sha256s": sorted(annotations),
                "representations": sorted(r or "" for r in reps),
                "common_tissues": sorted(common_tissues),
                "has_reclosure": has_reclosure,
                "has_n03": has_n03,
            },
            "Q": {
                "evidence_completeness": evidence_completeness,
                "unavailable_components": unavailable_components,
                "j02_limitation_count": len(j02_impact_limitations),
                "tissue_evidence_limitation": bool(m03_model_records),
                "r5_reclosure_or_limitation": bool(has_r5_limit or has_reclosure),
                "t02_conversion_applied": has_t02_conversion,
                "mixed_representations": len(reps) > 1,
                "n03_step3_sum": has_n03_step3,
            },
            "J": {
                "passes_gate": passes_gate,
                "m07_structure": m07_struct,
                "donor_overlap_status": m05_status,
                "shared_donors": donor_overlap["shared_donors"],
            },
        },
    }


def build_j03_limitations(
    studies: list[str],
    runs: dict[str, StudyRun],
    *,
    records: list | tuple = (),
    structure: dict,
    donor_overlap: dict,
    space: str | None = None,
    group_exclusions: list | tuple = (),
) -> dict:
    """J-03: provisional structured L1-L6 material limitations (catalogue pending OD-4 review)."""
    studies = sorted(studies)
    target_space = space or (runs[studies[0]].space if studies else "SP-T")
    items: list[dict[str, str]] = []

    def add(code: str, rule_id: str, reason: str, *, status: str = "applicable") -> None:
        items.append({
            "code": code,
            "category": J03_CATALOGUE[code],
            "rule_id": rule_id,
            "status": status,
            "reason": reason,
        })

    # L1: Feature universe / gene-set incompleteness or excluded genes
    for s in studies:
        for r in runs[s].records:
            if r.rule_id == "R-05" and r.outcome is Outcome.LIMITATION:
                add("L1", "R-05", f"{s}: {r.decision_basis}")
        gene_excl = [e for e in runs[s].exclusions if e.level == "gene"]
        if gene_excl:
            add("L1", gene_excl[0].rule_id, f"{s}: {len(gene_excl)} gene-level exclusion(s) recorded")
    group_gene_excl = [e for e in group_exclusions if getattr(e, "level", None) == "gene"]
    if group_gene_excl:
        add("L1", group_gene_excl[0].rule_id, f"{len(group_gene_excl)} group gene-level exclusion(s) recorded")

    # L2: Study-condition confounding (M-07)
    if structure["structure"] in {"partial", "complete"}:
        add("L2", "M-07", f"M-07 study-condition structure is '{structure['structure']}'")

    # L3: Donor overlap vs unassessed donor links (M-05; strictly distinguished)
    if donor_overlap["status"] == "overlap_detected":
        donors = ", ".join(sorted(donor_overlap["shared_donors"]))
        add(
            "L3",
            "M-05",
            f"shared donors detected across studies ({donors}); samples retained and annotated; J = limited",
            status="detected_overlap",
        )
    elif donor_overlap["status"] == "not_assessed":
        add(
            "L3",
            "M-05",
            "donor overlap across studies could not be assessed (no shared study-qualified donor links across all studies); undetected overlap remains unknown",
            status="not_assessed",
        )

    # L4: Upstream methodological / pipeline differences
    for r in records:
        if r.rule_id == "J-02" and r.outcome is Outcome.LIMITATION:
            add("L4", "J-02", r.decision_basis)
    reps = sorted({runs[s].representation or "" for s in studies})
    if len(reps) > 1:
        add("L4", "T-01" if target_space == "SP-P" else "T-02",
            f"mixed source representations harmonized into {target_space}: {', '.join(reps)}")
    if target_space == "SP-T":
        add("L4", "T-02", "Cross-study TPM comparisons carry scale-only harmonization limits (Zhao et al. 2020)")
    elif target_space == "SP-P":
        add("L4", "T-01", "SP-P count proportions do not adjust for gene length or carry over TMM/DESeq2/UQ composition factors (D6)")
    elif target_space == "SP-C":
        add("L4", "T-07", "SP-C integrates uncorrected raw integer counts without library-size normalization, gene-length adjustment, or batch correction")

    # L5: Metadata / tissue-evidence projection nuances & biological model heterogeneity
    for r in records:
        if r.check_id in {"M-03.tissue_evidence", "M-03.biological_model"} and r.outcome is Outcome.LIMITATION:
            for lim in r.limitations:
                add("L5", "M-03", lim)
    for s in studies:
        if runs[s].upload is not None:
            for lim in runs[s].upload.metadata_limitations:
                add("L5", "M-03", f"{s}: {lim}")
        cond_missing = sum(1 for r in runs[s].records if r.check_id == "M-03.condition")
        if cond_missing:
            add("L5", "M-03", f"{s}: {cond_missing} sample(s) integrated with missing optional condition (E-8)")

    # L6: Uncorrected batch, default exploratory purpose, & development validation status
    add("L6", "B-03/B-04", "Batch correction not applied: B-03/B-04 remain disabled until E-BATCH and Set B pass")
    add("L6", "J-01/J-03", "Default V1 purpose: Exploratory Analysis & Pattern Discovery; technical integration does not imply biological equivalence or automatic validity of pooled differential expression, prediction, or meta-analysis without study/batch modeling")
    if target_space == "SP-C":
        add("L6", "J-03", "Validation status: E-UNIV and Set B validation pending; SP-C values are uncorrected integer counts and no joint statistical inference was run")
    else:
        add("L6", "J-03", f"Validation status: E-UNIV, E-OFFSET ({target_space}), and Set B validation pending; no joint statistical inference run")

    # Deterministic deduplication and sorting
    seen: set[tuple[str, str, str, str]] = set()
    unique: list[dict[str, str]] = []
    for item in items:
        key = (item["code"], item["rule_id"], item["status"], item["reason"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    unique.sort(key=lambda x: (x["code"], x["rule_id"], x["status"], x["reason"]))

    return {
        "rule_id": "J-03",
        "rule_version": rule_versions.rule_version("J-03"),
        "catalogue_validation_status": "owner_approved_v1_active",
        "legacy_od4_status": "retired_as_v1_blocker_by_owner",
        "categories_defined": sorted(J03_CATALOGUE),
        "items": unique,
    }


def validate_corrected_matrix(
    uncorrected: pd.DataFrame,
    corrected: pd.DataFrame | None,
    *,
    space: str,
    method: str = "unspecified",
) -> dict:
    """B-05 independent structural post-check validator (does not execute batch correction)."""
    if space not in {"SP-C", "SP-P", "SP-T"}:
        raise ValueError(f"space must be 'SP-C', 'SP-P', or 'SP-T', got {space!r}")
    if not isinstance(uncorrected, pd.DataFrame):
        raise ValueError("uncorrected must be a pandas DataFrame")

    if not isinstance(corrected, pd.DataFrame):
        checks: dict[str, bool | str] = {
            "corrected_provided": False,
            "dimensions_match": False,
            "row_labels_match": False,
            "column_labels_match": False,
            "all_finite": False,
            "non_negative_integers": False if space == "SP-C" else "not_applicable",
        }
    else:
        dims_ok = corrected.shape == uncorrected.shape
        rows_ok = list(corrected.index) == list(uncorrected.index)
        cols_ok = list(corrected.columns) == list(uncorrected.columns)
        try:
            vals = corrected.to_numpy(dtype=np.float64)
            finite_ok = bool(np.isfinite(vals).all())
        except (TypeError, ValueError):
            vals = None
            finite_ok = False
        if space == "SP-C":
            nonneg_int_ok: bool | str = bool(
                vals is not None
                and finite_ok
                and (vals >= 0).all()
                and np.equal(vals, np.floor(vals)).all()
            )
        else:
            nonneg_int_ok = "not_applicable"
        checks = {
            "corrected_provided": True,
            "dimensions_match": dims_ok,
            "row_labels_match": rows_ok,
            "column_labels_match": cols_ok,
            "all_finite": finite_ok,
            "non_negative_integers": nonneg_int_ok,
        }

    failed = [name for name, val in checks.items() if val is False]
    passed = not failed
    return {
        "rule_id": "B-05",
        "rule_version": rule_versions.rule_version("B-05"),
        "space": space,
        "method": method,
        "passed": passed,
        "discarded": not passed,
        "failed_checks": failed,
        "checks": checks,
        "primary_matrix": uncorrected,
        "secondary_matrix": corrected if passed else None,
        "primary_role": "uncorrected",
        "secondary_role": "batch_corrected" if passed else None,
    }


def _write_tsv(rows: list[dict], path: Path, columns: list[str]) -> None:
    pd.DataFrame(rows, columns=columns).to_csv(path, sep="\t", index=False, lineterminator="\n")


def integrate_group(group: dict, runs: dict[str, StudyRun], offset: float,
                    out_dir: Path, *, pair_records: list | tuple = ()) -> dict:
    """Integrate one planned group, verify it (V-01), write artifacts, return a summary."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    studies = list(group["studies"])
    space = group_space(studies, runs)
    if space != "SP-C":
        offset = _check_offset(offset)
    logged, linear, presence, ledger, exclusions = build_group(studies, runs, offset)
    value_label, offset_key, standing = SPACE_VALUE[space]

    donor_overlap = assess_donor_overlap(ledger)
    matrix_path = out_dir / "integrated_matrix.tsv"
    if space == "SP-C":
        write_integer_matrix(linear, matrix_path)
    else:
        write_matrix(logged, matrix_path)
    presence.to_csv(out_dir / "presence_table.tsv", sep="\t", lineterminator="\n")
    _write_tsv(ledger, out_dir / "sample_ledger.tsv",
               ["study", "sample", "column", "tissue", "condition", "tissue_original",
                "condition_original", "donor_id", "shared_donor", "status", "reason"])
    _write_tsv([e.to_dict() for e in exclusions], out_dir / "group_exclusions.tsv",
               ["level", "study", "item", "rule_id", "outcome", "reason", "unlock"])
    if space == "SP-C":
        sensitivity = {
            "rule_id": "T-03",
            "applicable": False,
            "space": "SP-C",
            "note": "Log offset sensitivity does not apply to SP-C uncorrected raw integer counts",
        }
    else:
        sensitivity = offset_sensitivity(linear)
    (out_dir / "offset_sensitivity.json").write_text(
        json.dumps(sensitivity, indent=2, sort_keys=True), encoding="utf-8")

    # V-01 checks.
    genes, columns = list(logged.index), list(logged.columns)
    re_linear, recomputed = recompute_from_sources(studies, runs, offset, genes, columns)
    if space == "SP-C":
        reread_int = read_integer_matrix(matrix_path, allow_na=False)
        lin_arr = linear.to_numpy(dtype=np.int64, copy=False)
        reread_arr = reread_int.frame.to_numpy(dtype=np.int64, copy=False)
        checks = {
            "dimensions": list(linear.shape),
            "unique_gene_ids": linear.index.is_unique,
            "unique_columns": linear.columns.is_unique,
            "genes_sorted": genes == sorted(genes),
            "non_negative_int64": bool(lin_arr.dtype == np.int64 and (lin_arr >= 0).all()),
            "exact_int64_dtype": bool(re_linear.dtype == np.int64 and reread_arr.dtype == np.int64),
            "presence_consistent": bool(presence.loc[genes].all(axis=None)),
            "exact_linear_recomputation_from_sources": bool(np.array_equal(re_linear, lin_arr)),
            "exact_recomputation_from_sources": bool(np.array_equal(recomputed, lin_arr)),
            "written_file_round_trip_exact": bool(
                list(reread_int.frame.index) == genes
                and list(reread_int.frame.columns) == columns
                and np.array_equal(reread_arr, lin_arr)
            ),
        }
    else:
        reread = read_matrix(matrix_path)
        checks = {
            "dimensions": list(logged.shape),
            "unique_gene_ids": logged.index.is_unique,
            "unique_columns": logged.columns.is_unique,
            "genes_sorted": genes == sorted(genes),
            "all_finite": bool(np.isfinite(logged.to_numpy()).all()),
            "no_value_below_log2_c": bool((logged.to_numpy() >= np.log2(offset)).all()),
            "presence_consistent": bool(presence.loc[genes].all(axis=None)),
            "exact_linear_recomputation_from_sources": bool(np.array_equal(re_linear, linear.to_numpy())),
            "exact_recomputation_from_sources": bool(np.array_equal(recomputed, logged.to_numpy())),
            "written_file_round_trip_exact": bool(
                list(reread.row_labels) == genes and list(reread.sample_ids) == columns
                and np.array_equal(reread.values, logged.to_numpy())),
        }
    passed = all(v for k, v in checks.items() if k != "dimensions")
    (out_dir / "validation.json").write_text(json.dumps(
        {"rule_id": "V-01", "rule_version": rule_versions.rule_version("V-01"),
         "passed": passed, "checks": checks}, indent=2, sort_keys=True), encoding="utf-8")
    if not passed:
        raise AssertionError(f"V-01 failed for {group.get('group_id')}: {checks}")

    structure = study_condition_structure(ledger)
    limitations = list(standing)
    if structure["structure"] in {"partial", "complete"}:
        limitations.append(f"M-07: study-condition structure is '{structure['structure']}'; "
                           "condition effects are partly or fully confounded with study")
    if donor_overlap["status"] == "overlap_detected":
        donor_list = ", ".join(sorted(donor_overlap["shared_donors"]))
        limitations.append(
            f"M-05: shared donors detected across studies ({donor_list}); all samples kept "
            "and donor-annotated; joint inference J = limited"
        )
    elif donor_overlap["status"] == "no_overlap_detected":
        limitations.append(
            "M-05: no exact donor ID overlap detected across studies; undetected overlap "
            "without matching study-qualified identifiers stays unknown"
        )
    else:
        limitations.append(
            "M-05: donor overlap across studies was not assessed (no study-qualified "
            "donor links supplied); undetected overlap stays unknown"
        )
    for s in studies:
        limitations.extend(runs[s].limitations)
    j01_grades = grade_j01(
        studies,
        runs,
        records=pair_records,
        passes_gate=True,
        structure=structure,
        donor_overlap=donor_overlap,
    )
    j03_limitations = build_j03_limitations(
        studies,
        runs,
        records=pair_records,
        structure=structure,
        donor_overlap=donor_overlap,
        space=space,
        group_exclusions=exclusions,
    )
    outputs = sorted(p.name for p in out_dir.iterdir() if p.name != "manifest.json")
    manifest = {
        "group_id": group.get("group_id"), "role": group.get("role"), "space": space,
        "value": value_label,
        **({offset_key: offset, "base": 2} if offset_key is not None else {"base": None}),
        "studies": studies, "common_tissues": group.get("common_tissues"),
        "study_condition_structure": structure,
        "donor_overlap": donor_overlap,
        "j01_grades": j01_grades,
        "j03_limitations": j03_limitations,
        "integrated_samples": len(columns), "shared_genes": len(genes),
        "inputs": [{"study": s, "matrix": str(runs[s].upload.matrix_path),
                    "matrix_sha256": runs[s].matrix_sha256,
                    "metadata": str(runs[s].upload.metadata_path) if runs[s].upload.metadata_path else None,
                    "metadata_sha256": runs[s].metadata_sha256,
                    "representation": runs[s].representation,
                    "representation_class": runs[s].representation_class} for s in studies],
        "annotation": runs[studies[0]].annotation.to_dict(),
        "rules": {r: rule_versions.rule_version(r) for r in
                  ("G-04", "M-01", "M-03", "M-05", "R-05", "R-06", "T-01", "T-02", "T-03", "N-01", "N-02",
                   "N-03", "N-05", "J-01", "J-02", "J-03", "J-04", "V-01", "V-02")},
        "software_versions": _software_versions(),
        "limitations": limitations,
        "outputs": {name: sha256_file(out_dir / name) for name in outputs},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True),
                                           encoding="utf-8")
    return {**group, "integrated_samples": len(columns), "shared_genes": len(genes),
            "validation_passed": passed, "output_dir": str(out_dir),
            "matrix_sha256": manifest["outputs"]["integrated_matrix.tsv"],
            "donor_overlap": donor_overlap,
            "j01_grades": j01_grades,
            "j03_limitations": j03_limitations,
            "group_exclusions": [e.to_dict() for e in exclusions], "limitations": limitations}
