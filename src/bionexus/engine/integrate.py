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
from ..transforms import offset_sensitivity
from ._num import close_column, column_total, log2_offset, sum_rows
from .model import Exclusion, StudyRun
from .parse import read_matrix, write_matrix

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
SPACE_VALUE = {"SP-T": ("log2(TPM + c_T)", "offset_c_T", STANDING_LIMITATIONS),
               "SP-P": ("log2(CPM + c_P)", "offset_c_P", SPP_STANDING_LIMITATIONS)}


def group_space(studies: list[str], runs: dict[str, StudyRun]) -> str:
    """J-01: one space per group. An all-R1 group belongs to SP-C (not implemented)."""
    spaces = {runs[s].space for s in studies}
    if len(spaces) != 1:
        raise GroupError(f"studies are prepared in different spaces {sorted(spaces)} (J-01)")
    space = spaces.pop()
    if space == "SP-P" and all(runs[s].representation_class == "R1" for s in studies):
        raise GroupError("every study in the group is R1 counts: the group belongs to SP-C "
                         "(not implemented); SP-P is for groups with an R2 or R3 member")
    return space


def _check_offset(offset: float) -> float:
    if isinstance(offset, bool) or not isinstance(offset, (int, float)):
        raise ValueError("T-03 offset c_T must be a positive finite number")
    offset = float(offset)
    if not np.isfinite(offset) or offset <= 0:
        raise ValueError("T-03 offset c_T must be a positive finite number")
    return offset


def build_group(studies: list[str], runs: dict[str, StudyRun], offset: float):
    """Pure computation: returns (log matrix, linear matrix, presence, ledger, exclusions)."""
    offset = _check_offset(offset)
    if len(studies) < 2:
        raise GroupError("integration needs at least two studies")
    for s in studies:
        if runs[s].status != "admitted":
            raise GroupError(f"{s} is not an admitted study run")
    if len({runs[s].annotation.sha256 for s in studies}) != 1:
        raise GroupError("studies use different pinned annotations (J-01)")
    group_space(studies, runs)
    tissues = set.intersection(*(runs[s].tissues() for s in studies))
    if not tissues:
        raise GroupError("no tissue shared by every study in the group")
    shared = sorted(set.intersection(*(runs[s].genes for s in studies)))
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
        block.columns = [f"{s}:{smp}" for smp in keep]
        blocks.append(block)
    linear = pd.concat(blocks, axis=1, verify_integrity=True)
    logged = pd.DataFrame(log2_offset(linear.to_numpy(dtype=np.float64), offset),
                          index=linear.index, columns=linear.columns)
    union = sorted(set().union(*(runs[s].genes for s in studies)))
    presence = pd.DataFrame({s: [g in runs[s].genes for g in union] for s in studies},
                            index=union)
    presence.index.name = "gene_id"
    return logged, linear, presence, ledger, exclusions


def recompute_from_sources(studies: list[str], runs: dict[str, StudyRun], offset: float,
                           genes: list[str], columns: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """V-01: re-derive every integrated value from the hashed source file and run records.

    Independent of the in-memory matrices: re-reads each source, checks its hash,
    re-maps identifiers, re-applies the recorded closure and N-03 decisions.
    Returns (linear TPM or CPM, log2(value + c)); both spaces close to 1e6.
    """
    from .mapping import map_ids

    lin = np.empty((len(genes), len(columns)), dtype=np.float64)
    col_pos = {c: k for k, c in enumerate(columns)}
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
            if run.space == "SP-T" and run.representation_class == "R4" \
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
                    out_dir: Path) -> dict:
    """Integrate one planned group, verify it (V-01), write artifacts, return a summary."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    studies = list(group["studies"])
    offset = _check_offset(offset)
    logged, linear, presence, ledger, exclusions = build_group(studies, runs, offset)
    space = group_space(studies, runs)
    value_label, offset_key, standing = SPACE_VALUE[space]

    donor_overlap = assess_donor_overlap(ledger)
    matrix_path = out_dir / "integrated_matrix.tsv"
    write_matrix(logged, matrix_path)
    presence.to_csv(out_dir / "presence_table.tsv", sep="\t", lineterminator="\n")
    _write_tsv(ledger, out_dir / "sample_ledger.tsv",
               ["study", "sample", "column", "tissue", "condition", "tissue_original",
                "condition_original", "donor_id", "shared_donor", "status", "reason"])
    _write_tsv([e.to_dict() for e in exclusions], out_dir / "group_exclusions.tsv",
               ["level", "study", "item", "rule_id", "outcome", "reason", "unlock"])
    sensitivity = offset_sensitivity(linear)
    (out_dir / "offset_sensitivity.json").write_text(
        json.dumps(sensitivity, indent=2, sort_keys=True), encoding="utf-8")

    # V-01 checks.
    genes, columns = list(logged.index), list(logged.columns)
    re_linear, recomputed = recompute_from_sources(studies, runs, offset, genes, columns)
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
    outputs = sorted(p.name for p in out_dir.iterdir() if p.name != "manifest.json")
    manifest = {
        "group_id": group.get("group_id"), "role": group.get("role"), "space": space,
        "value": value_label, offset_key: offset, "base": 2,
        "studies": studies, "common_tissues": group.get("common_tissues"),
        "study_condition_structure": structure,
        "donor_overlap": donor_overlap,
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
                   "N-03", "N-05", "J-01", "J-02", "J-04", "V-01", "V-02")},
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
            "group_exclusions": [e.to_dict() for e in exclusions], "limitations": limitations}
