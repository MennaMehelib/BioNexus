"""Gated B-01 (batch diagnostics) and B-02 (structural eligibility) logic.

B-01 and B-02 have status ACCEPT_GATED in rules_register.json and remain disabled
by default. B-03 (ComBat-seq) and B-04 (ComBat) remain disabled and are NOT
executed here.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import weakref
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import rule_versions
from .decisions import VerifiedRuleActivation, is_verified_rule_activation
from .engine.integrate import assess_donor_overlap, study_condition_structure
from .records import AssessmentRecord, Outcome
from .rules import RuleRegistry

_HEX64_RE = re.compile(r"\A[0-9a-f]{64}\Z", re.ASCII)
_NA_STRINGS = frozenset({"na", "nan", "null", "none"})
_TRUSTED_BATCH_VALIDATION: dict[int, tuple[weakref.ref, str]] = {}


def _jacobi_symmetric_eigen(sym: np.ndarray, *, max_sweeps: int = 40, tol: float = 1e-14) -> tuple[np.ndarray, np.ndarray]:
    """Pure-NumPy symmetric eigensolver avoiding external LAPACK DLL delay-load issues on Windows."""
    n = sym.shape[0]
    a = np.array(sym, dtype=np.float64, copy=True)
    v = np.eye(n, dtype=np.float64)
    if n <= 1:
        return np.diag(a).copy(), v
    scale = max(1.0, float(np.max(np.abs(a))))
    eps = tol * scale
    for _ in range(max_sweeps):
        off_max = 0.0
        for p in range(n - 1):
            for q in range(p + 1, n):
                apq = float(a[p, q])
                abs_apq = abs(apq)
                if abs_apq > off_max:
                    off_max = abs_apq
                if abs_apq <= eps:
                    continue
                app = float(a[p, p])
                aqq = float(a[q, q])
                tau = (aqq - app) / (2.0 * apq)
                t = math.copysign(1.0 / (abs(tau) + math.sqrt(1.0 + tau * tau)), tau) if tau != 0.0 else 1.0
                c = 1.0 / math.sqrt(1.0 + t * t)
                s = t * c
                a[p, p] = app - t * apq
                a[q, q] = aqq + t * apq
                a[p, q] = 0.0
                a[q, p] = 0.0
                for r in range(n):
                    if r != p and r != q:
                        arp = float(a[r, p])
                        arq = float(a[r, q])
                        a[r, p] = c * arp - s * arq
                        a[p, r] = a[r, p]
                        a[r, q] = s * arp + c * arq
                        a[q, r] = a[r, q]
                vp = v[:, p].copy()
                vq = v[:, q].copy()
                v[:, p] = c * vp - s * vq
                v[:, q] = s * vp + c * vq
        if off_max <= eps:
            break
    evals = np.maximum(0.0, np.diag(a).astype(np.float64))
    order = np.argsort(-evals, kind="mergesort")
    return evals[order], v[:, order]


def _one_way_anova_r2(values: np.ndarray, labels: list[str]) -> float | None:
    if len(labels) != values.size or values.size < 2:
        return None
    if any(not isinstance(lbl, str) or not lbl.strip() or lbl.strip().casefold() in _NA_STRINGS for lbl in labels):
        return None
    distinct = set(labels)
    if len(distinct) < 2:
        return None
    grand_mean = float(np.mean(values))
    ss_tot = float(np.sum((values - grand_mean) ** 2))
    if ss_tot <= 0.0:
        return None
    ss_between = 0.0
    for grp in distinct:
        grp_vals = values[np.array([lbl == grp for lbl in labels], dtype=bool)]
        if grp_vals.size > 0:
            ss_between += float(grp_vals.size) * float((np.mean(grp_vals) - grand_mean) ** 2)
    return float(min(1.0, max(0.0, ss_between / ss_tot)))


def _align_ledger(
    columns: list[str],
    sample_ledger: list[dict] | pd.DataFrame,
) -> tuple[list[str], list[str], str | None]:
    if isinstance(sample_ledger, pd.DataFrame):
        rows = sample_ledger.to_dict(orient="records")
    elif isinstance(sample_ledger, list):
        rows = sample_ledger
    else:
        return [], [], "sample_ledger must be a list of dicts or DataFrame"

    by_col: dict[str, dict] = {}
    for row in rows:
        if not isinstance(row, dict):
            return [], [], "each sample_ledger entry must be a mapping"
        if row.get("status", "included") != "included":
            continue
        col_key = row.get("column") or row.get("sample")
        if isinstance(col_key, str) and col_key:
            by_col[col_key] = row

    studies: list[str] = []
    conditions: list[str] = []
    for col in columns:
        row = by_col.get(col)
        if row is None:
            return [], [], f"sample column {col!r} missing from included sample_ledger"
        study = row.get("study")
        if not isinstance(study, str) or not study.strip():
            return [], [], f"sample {col!r} missing study identifier"
        studies.append(study.strip())
        cond_raw = row.get("condition")
        conditions.append("" if cond_raw is None else str(cond_raw).strip())
    return studies, conditions, None


def assess_b01_batch_diagnostics(
    matrix: pd.DataFrame,
    sample_ledger: list[dict] | pd.DataFrame,
    *,
    scope: str,
    n_components: int = 2,
    registry: RuleRegistry | None = None,
) -> tuple[dict | None, AssessmentRecord]:
    """B-01 (ACCEPT_GATED): report descriptive PCA, RLE, and study/condition variance share.

    PCA convention (explicit):
    - Input ``matrix`` is genes x samples (rows = genes, columns = samples).
    - Matrix is transposed to ``X`` (n_samples x n_genes) so samples are observations
      and genes are features.
    - Each gene feature is centered by subtracting its mean across samples.
    - Economy SVD computes principal components: explained variance ratio per PC is
      ``s[j]**2 / sum(s**2)``.
    - Deterministic sign convention: for each component ``j``, locate ``argmax(|Vt[j]|)``
      (lowest gene index breaks ties); if ``Vt[j, idx] < 0``, flip signs of both ``Vt[j]``
      and sample scores ``scores[:, j]``.
    - Study and condition R^2 per PC and per non-constant gene are one-way ANOVA
      ``SS_between / SS_total`` ratios. All metrics are strictly descriptive numbers
      without strong/weak cut-offs or correction triggers.
    """
    reg = registry if registry is not None else RuleRegistry()
    reg.require_enabled("B-01")
    b_ver = rule_versions.rule_version("B-01")

    if not isinstance(matrix, pd.DataFrame) or matrix.shape[0] == 0 or matrix.shape[1] < 2:
        return None, AssessmentRecord(
            check_id="B-01.batch_diagnostics",
            rule_id="B-01",
            rule_version=b_ver,
            scope=scope,
            outcome=Outcome.NOT_ASSESSABLE,
            evidence={"reason": "requires genes x samples DataFrame with >= 1 gene and >= 2 samples"},
            confidence=None,
            limitations=(),
            decision_basis="B-01 requires a valid matrix with at least 1 gene and 2 samples",
        )
    if isinstance(n_components, bool) or not isinstance(n_components, int) or n_components < 1:
        raise ValueError("n_components must be a positive integer")
    if any(dt == np.bool_ for dt in matrix.dtypes):
        return None, AssessmentRecord(
            check_id="B-01.batch_diagnostics",
            rule_id="B-01",
            rule_version=b_ver,
            scope=scope,
            outcome=Outcome.NOT_ASSESSABLE,
            evidence={"reason": "boolean matrix columns not supported"},
            confidence=None,
            limitations=(),
            decision_basis="B-01 matrix contains non-numeric boolean dtype",
        )
    try:
        arr = matrix.to_numpy(dtype=np.float64, copy=True)
    except (TypeError, ValueError) as exc:
        return None, AssessmentRecord(
            check_id="B-01.batch_diagnostics",
            rule_id="B-01",
            rule_version=b_ver,
            scope=scope,
            outcome=Outcome.NOT_ASSESSABLE,
            evidence={"error": str(exc)},
            confidence=None,
            limitations=(),
            decision_basis=f"B-01 non-numeric matrix: {exc}",
        )
    if not np.isfinite(arr).all():
        return None, AssessmentRecord(
            check_id="B-01.batch_diagnostics",
            rule_id="B-01",
            rule_version=b_ver,
            scope=scope,
            outcome=Outcome.NOT_ASSESSABLE,
            evidence={"reason": "matrix contains NaN or infinite values"},
            confidence=None,
            limitations=(),
            decision_basis="B-01 requires a complete finite matrix (NaN/inf not assessable)",
        )

    columns = [str(c) for c in matrix.columns]
    studies, conditions, align_err = _align_ledger(columns, sample_ledger)
    if align_err is not None:
        return None, AssessmentRecord(
            check_id="B-01.batch_diagnostics",
            rule_id="B-01",
            rule_version=b_ver,
            scope=scope,
            outcome=Outcome.NOT_ASSESSABLE,
            evidence={"error": align_err},
            confidence=None,
            limitations=(),
            decision_basis=f"B-01 sample ledger misalignment: {align_err}",
        )

    # 1. Sample-level PCA: transpose genes x samples -> samples (observations) x genes (features)
    n_genes, n_samples = arr.shape
    x_obs = arr.T
    x_centered = x_obs - x_obs.mean(axis=0, keepdims=True)
    gram = np.einsum("ik,jk->ij", x_centered, x_centered)
    evals, u_mat = _jacobi_symmetric_eigen(gram)
    total_ss = float(np.sum(evals))
    k = min(n_components, n_genes, n_samples - 1)

    pc_reports: list[dict] = []
    sample_pc_coords: dict[str, dict[str, float]] = {col: {} for col in columns}
    for j in range(k):
        s_j = math.sqrt(max(0.0, float(evals[j])))
        scores_j = (u_mat[:, j] * s_j).copy()
        if s_j > 0.0:
            loadings_j = np.einsum("ji,j->i", x_centered, u_mat[:, j]) / s_j
            max_idx = int(np.argmax(np.abs(loadings_j)))
            if loadings_j[max_idx] < 0.0:
                scores_j = -scores_j
        else:
            max_u = int(np.argmax(np.abs(u_mat[:, j])))
            if u_mat[max_u, j] < 0.0:
                scores_j = -scores_j
        evr = float(evals[j] / total_ss) if total_ss > 0.0 else 0.0
        for s_idx, col in enumerate(columns):
            sample_pc_coords[col][f"PC{j + 1}"] = float(scores_j[s_idx])
        pc_reports.append({
            "component": f"PC{j + 1}",
            "explained_variance_ratio": evr,
            "r2_study": _one_way_anova_r2(scores_j, studies),
            "r2_condition": _one_way_anova_r2(scores_j, conditions),
        })

    # 2. RLE (Relative Log Expression): sample value - per-gene median across samples
    gene_medians = np.median(arr, axis=1, keepdims=True)
    rle = arr - gene_medians
    per_sample_rle: dict[str, dict[str, float]] = {}
    sample_medians: list[float] = []
    sample_iqrs: list[float] = []
    for s_idx, col in enumerate(columns):
        col_rle = rle[:, s_idx]
        med = float(np.median(col_rle))
        q25 = float(np.percentile(col_rle, 25))
        q75 = float(np.percentile(col_rle, 75))
        iqr = float(q75 - q25)
        sample_medians.append(med)
        sample_iqrs.append(iqr)
        per_sample_rle[col] = {
            "median": med,
            "q25": q25,
            "q75": q75,
            "iqr": iqr,
            "min": float(np.min(col_rle)),
            "max": float(np.max(col_rle)),
        }

    # 3. Per-gene variance share by study and by condition
    valid_condition = (
        len({c for c in conditions}) >= 2
        and all(bool(c) and c.casefold() not in _NA_STRINGS for c in conditions)
    )
    valid_study = len(set(studies)) >= 2
    r2_study_list: list[float] = []
    r2_cond_list: list[float] = []
    ss_tot_all = 0.0
    ss_study_all = 0.0
    ss_cond_all = 0.0
    n_constant_excluded = 0

    study_masks = {st: np.array([s == st for s in studies], dtype=bool) for st in sorted(set(studies))}
    cond_masks = (
        {cd: np.array([c == cd for c in conditions], dtype=bool) for cd in sorted(set(conditions))}
        if valid_condition else {}
    )

    for g_idx in range(n_genes):
        row = arr[g_idx]
        g_mean = float(np.mean(row))
        ss_tot = float(np.sum((row - g_mean) ** 2))
        if ss_tot <= 0.0:
            n_constant_excluded += 1
            continue
        ss_tot_all += ss_tot
        if valid_study:
            ss_s = sum(
                float(m.sum()) * float((np.mean(row[m]) - g_mean) ** 2)
                for m in study_masks.values()
                if m.any()
            )
            ss_study_all += ss_s
            r2_study_list.append(float(min(1.0, max(0.0, ss_s / ss_tot))))
        if valid_condition:
            ss_c = sum(
                float(m.sum()) * float((np.mean(row[m]) - g_mean) ** 2)
                for m in cond_masks.values()
                if m.any()
            )
            ss_cond_all += ss_c
            r2_cond_list.append(float(min(1.0, max(0.0, ss_c / ss_tot))))

    diagnostics = {
        "rule_id": "B-01",
        "rule_version": b_ver,
        "interpretation": "descriptive diagnostics only; no thresholds, cut-offs, or automatic correction recommendations (B-01)",
        "methodology": {
            "pca_observation_axis": "samples (matrix transposed from genes x samples)",
            "pca_feature_axis": "genes",
            "pca_centering": "gene mean centered across samples",
            "pca_decomposition": "symmetric Jacobi eigendecomposition of sample Gram matrix (X_centered @ X_centered.T)",
            "pca_explained_variance": "lambda[j] / sum(lambda)",
            "pca_sign_convention": "largest-magnitude gene loading per PC oriented positive",
            "variance_share_method": "one-way ANOVA SS_between / SS_total over non-constant genes",
        },
        "dimensions": {"n_genes": n_genes, "n_samples": n_samples},
        "pca": {
            "components": pc_reports,
            "sample_scores": sample_pc_coords,
        },
        "rle": {
            "per_sample": per_sample_rle,
            "max_abs_sample_median": float(max(abs(m) for m in sample_medians)),
            "iqr_range": float(max(sample_iqrs) - min(sample_iqrs)),
        },
        "variance_share": {
            "n_genes_evaluated": int(n_genes - n_constant_excluded),
            "n_constant_genes_excluded": n_constant_excluded,
            "mean_r2_study": float(np.mean(r2_study_list)) if r2_study_list else None,
            "median_r2_study": float(np.median(r2_study_list)) if r2_study_list else None,
            "total_variance_share_study": float(min(1.0, max(0.0, ss_study_all / ss_tot_all))) if (valid_study and ss_tot_all > 0.0) else None,
            "mean_r2_condition": float(np.mean(r2_cond_list)) if r2_cond_list else None,
            "median_r2_condition": float(np.median(r2_cond_list)) if r2_cond_list else None,
            "total_variance_share_condition": float(min(1.0, max(0.0, ss_cond_all / ss_tot_all))) if (valid_condition and ss_tot_all > 0.0) else None,
        },
    }

    return diagnostics, AssessmentRecord(
        check_id="B-01.batch_diagnostics",
        rule_id="B-01",
        rule_version=b_ver,
        scope=scope,
        outcome=Outcome.PASS,
        evidence=diagnostics,
        confidence=None,
        limitations=(),
        decision_basis="B-01 descriptive batch diagnostics computed without cut-offs or correction",
    )


@dataclass(frozen=True)
class BatchRuleValidationEvidence:
    """Structured freeze and E-BATCH / Set B validation evidence for B-02 condition 6."""

    rule_id: str
    rule_version: str
    frozen: bool
    e_batch_passed: bool
    set_b_passed: bool
    owner_decision_id: str
    od1_approved: bool
    od4_approved: bool
    evidence_sha256: str
    verified_decision: VerifiedRuleActivation | None = None
    test_only_simulation: bool = False

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "rule_version": self.rule_version,
            "frozen": self.frozen,
            "e_batch_passed": self.e_batch_passed,
            "set_b_passed": self.set_b_passed,
            "owner_decision_id": self.owner_decision_id,
            "od1_approved": self.od1_approved,
            "od4_approved": self.od4_approved,
            "evidence_sha256": self.evidence_sha256,
            "verified_decision": self.verified_decision.to_dict() if self.verified_decision else None,
            "test_only_simulation": self.test_only_simulation,
        }


def _evidence_fingerprint(evidence: BatchRuleValidationEvidence) -> str:
    payload = json.dumps(evidence.to_dict(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _register_validation_evidence(evidence: BatchRuleValidationEvidence) -> BatchRuleValidationEvidence:
    oid = id(evidence)
    ref = weakref.ref(evidence, lambda r, key=oid: _TRUSTED_BATCH_VALIDATION.pop(key, None))
    _TRUSTED_BATCH_VALIDATION[oid] = (ref, _evidence_fingerprint(evidence))
    return evidence


def create_test_batch_validation_evidence(
    rule_id: str,
    *,
    owner_decision_id: str = "OD-TEST-B02",
    evidence_sha256: str = "a" * 64,
) -> BatchRuleValidationEvidence:
    """Create registered test-only simulated validation evidence for synthetic B-02 unit tests."""
    if rule_id not in {"B-03", "B-04"}:
        raise ValueError("target batch correction rule must be 'B-03' or 'B-04'")
    ev = BatchRuleValidationEvidence(
        rule_id=rule_id,
        rule_version=rule_versions.rule_version(rule_id),
        frozen=True,
        e_batch_passed=True,
        set_b_passed=True,
        owner_decision_id=owner_decision_id,
        od1_approved=True,
        od4_approved=True,
        evidence_sha256=evidence_sha256,
        verified_decision=None,
        test_only_simulation=True,
    )
    return _register_validation_evidence(ev)


def verify_batch_rule_evidence(
    evidence: object,
    *,
    target_rule_id: str | None,
    registry: RuleRegistry,
    allow_test_simulation: bool = False,
) -> tuple[bool, str]:
    """Verify structured freeze & E-BATCH/Set B validation evidence (rejects bare booleans/forgeries)."""
    if target_rule_id not in {"B-03", "B-04"}:
        return False, "no valid target batch rule (B-03/B-04) from condition 1"
    if not registry.is_enabled(target_rule_id):
        return False, f"target rule {target_rule_id} is disabled in RuleRegistry"
    if not isinstance(evidence, BatchRuleValidationEvidence):
        return False, "condition 6 requires a trusted BatchRuleValidationEvidence instance (bare booleans/dicts rejected)"
    reg_entry = _TRUSTED_BATCH_VALIDATION.get(id(evidence))
    if not (reg_entry and reg_entry[0]() is evidence and reg_entry[1] == _evidence_fingerprint(evidence)):
        return False, "unregistered or modified BatchRuleValidationEvidence rejected"
    if evidence.rule_id != target_rule_id or evidence.rule_version != rule_versions.rule_version(target_rule_id):
        return False, f"evidence rule/version mismatch for {target_rule_id}"
    if not (evidence.frozen and evidence.e_batch_passed and evidence.set_b_passed):
        return False, "rule is not frozen with both E-BATCH and Set B passed"
    if not (evidence.od1_approved and evidence.od4_approved):
        return False, "OD-1 and OD-4 approvals not established"
    if not isinstance(evidence.evidence_sha256, str) or not _HEX64_RE.fullmatch(evidence.evidence_sha256):
        return False, "malformed evidence_sha256"
    if evidence.test_only_simulation:
        if not allow_test_simulation:
            return False, "test-only simulated validation evidence cannot satisfy production B-02 condition 6"
        return True, f"test-only simulated E-BATCH/Set B validation evidence verified for {target_rule_id}"
    if evidence.verified_decision is None or not is_verified_rule_activation(evidence.verified_decision):
        return False, "production B-02 condition 6 requires a verified Decision Artifact activation"
    return True, f"verified freeze and E-BATCH/Set B evidence bound for {target_rule_id}"


def assess_b02_eligibility(
    *,
    space: str,
    representations: dict[str, str],
    sample_ledger: list[dict],
    log_base: float | None = None,
    log_offset: float | None = None,
    study_log_params: dict[str, tuple[float | None, float | None]] | None = None,
    open_fact_requests: int = 0,
    validation_evidence: BatchRuleValidationEvidence | None = None,
    allow_test_validation_evidence: bool = False,
    scope: str = "group",
    registry: RuleRegistry | None = None,
) -> tuple[dict, AssessmentRecord]:
    """B-02 (ACCEPT_GATED): evaluate the 6 structural batch-correction eligibility conditions (Plan §5.3).

    Never executes B-03 (ComBat-seq) or B-04 (ComBat).
    """
    reg = registry if registry is not None else RuleRegistry()
    reg.require_enabled("B-02")
    b_ver = rule_versions.rule_version("B-02")

    included = [r for r in sample_ledger if r.get("status", "included") == "included"]
    included_studies = sorted({str(r["study"]) for r in included if r.get("study")})

    # Condition 1: single space & valid method assignment (SP-C R1 -> ComBat-seq; SP-P/SP-T same base/c -> ComBat)
    c1_ok = False
    c1_reason = ""
    recommended_method: str | None = None
    target_rule_id: str | None = None
    if space == "SP-C":
        if representations and set(included_studies) <= set(representations) and all(
            representations[s] == "R1" for s in included_studies
        ):
            c1_ok = True
            recommended_method = "ComBat-seq"
            target_rule_id = "B-03"
            c1_reason = "single space SP-C with all R1 raw integer counts -> eligible route ComBat-seq (B-03)"
        else:
            c1_reason = "SP-C requires all included studies to have R1 raw integer counts"
    elif space in {"SP-P", "SP-T"}:
        recommended_method = "ComBat"
        target_rule_id = "B-04"
        allowed_classes = {"R1", "R2", "R3"} if space == "SP-P" else {"R4", "R5"}
        if not representations or not (set(included_studies) <= set(representations)) or not all(
            representations[s] in allowed_classes for s in included_studies
        ):
            c1_reason = f"{space} representations incompatible with single-space ComBat route"
        elif study_log_params is not None:
            if not (set(included_studies) <= set(study_log_params)):
                c1_reason = "missing per-study log base/offset parameters"
            else:
                distinct_params = set()
                valid_params = True
                for s in included_studies:
                    base, off = study_log_params[s]
                    if (
                        isinstance(base, bool)
                        or isinstance(off, bool)
                        or not isinstance(base, (int, float))
                        or not isinstance(off, (int, float))
                        or not (math.isfinite(float(base)) and float(base) > 1.0)
                        or not (math.isfinite(float(off)) and float(off) > 0.0)
                    ):
                        valid_params = False
                        break
                    distinct_params.add((float(base), float(off)))
                if valid_params and len(distinct_params) == 1:
                    c1_ok = True
                    c1_reason = f"single space {space} with identical log base and offset -> eligible route ComBat (B-04)"
                else:
                    c1_reason = f"{space} requires identical valid log base and positive offset across studies"
        else:
            if (
                not isinstance(log_base, bool)
                and not isinstance(log_offset, bool)
                and isinstance(log_base, (int, float))
                and isinstance(log_offset, (int, float))
                and math.isfinite(float(log_base))
                and float(log_base) > 1.0
                and math.isfinite(float(log_offset))
                and float(log_offset) > 0.0
            ):
                c1_ok = True
                c1_reason = f"single space {space} with log base={float(log_base)}, offset={float(log_offset)} -> ComBat (B-04)"
            else:
                c1_reason = f"{space} requires explicit finite log_base > 1 and positive log_offset"
    else:
        c1_reason = f"unsupported space {space!r} (must be SP-C, SP-P, or SP-T)"

    # Condition 2: at least two batches (studies), each with at least two samples (MR-16)
    counts_by_study: dict[str, int] = {s: 0 for s in included_studies}
    for row in included:
        counts_by_study[str(row["study"])] += 1
    small_batches = {s: n for s, n in counts_by_study.items() if n < 2}
    c2_ok = len(included_studies) >= 2 and not small_batches
    c2_reason = (
        f"{len(included_studies)} batches each with >= 2 samples"
        if c2_ok
        else (
            f"requires >= 2 batches (found {len(included_studies)})"
            if len(included_studies) < 2
            else f"batch(es) with < 2 samples (MR-16 conservative design constraint): {small_batches}"
        )
    )

    # Condition 3: M-07 study-condition structure == 'none'
    m07 = study_condition_structure(sample_ledger)
    c3_ok = m07["structure"] == "none"
    c3_reason = (
        "M-07 study-condition structure is 'none'"
        if c3_ok
        else f"M-07 study-condition structure is {m07['structure']!r} (only 'none' is eligible)"
    )

    # Condition 4: defined condition variable, no NA, and zero unresolved fact requests
    bad_cond_samples = [
        str(r.get("column") or r.get("sample") or "")
        for r in included
        if not isinstance(r.get("condition"), str)
        or not r["condition"].strip()
        or r["condition"].strip().casefold() in _NA_STRINGS
    ]
    c4_ok = (len(bad_cond_samples) == 0) and (not isinstance(open_fact_requests, bool) and open_fact_requests == 0)
    c4_reason = (
        "defined non-NA condition for all included samples and 0 open fact requests"
        if c4_ok
        else (
            f"{len(bad_cond_samples)} sample(s) lack a defined non-NA condition"
            if bad_cond_samples
            else f"{open_fact_requests} unresolved fact request(s) remain open"
        )
    )

    # Condition 5: no shared donors across studies (conservative: not_assessed is also ineligible)
    m05 = assess_donor_overlap(sample_ledger)
    c5_ok = m05["status"] == "no_overlap_detected"
    c5_reason = (
        "M-05 established no exact donor overlap across studies"
        if c5_ok
        else f"M-05 donor overlap status is {m05['status']!r} (conservative eligibility requires 'no_overlap_detected')"
    )

    # Condition 6: frozen target rule and verified E-BATCH + Set B validation
    c6_ok, c6_reason = verify_batch_rule_evidence(
        validation_evidence,
        target_rule_id=target_rule_id,
        registry=reg,
        allow_test_simulation=allow_test_validation_evidence,
    )

    conditions = {
        "c1_single_space_and_method": {"passed": c1_ok, "reason": c1_reason},
        "c2_min_two_batches_two_samples": {"passed": c2_ok, "reason": c2_reason, "counts_by_study": counts_by_study},
        "c3_m07_structure_none": {"passed": c3_ok, "reason": c3_reason, "m07_structure": m07["structure"]},
        "c4_defined_condition_no_na_no_open_facts": {"passed": c4_ok, "reason": c4_reason},
        "c5_no_shared_donors": {"passed": c5_ok, "reason": c5_reason, "m05_status": m05["status"]},
        "c6_rule_frozen_and_validated": {"passed": c6_ok, "reason": c6_reason},
    }
    failed = [name for name, item in conditions.items() if not item["passed"]]
    eligible = len(failed) == 0

    result = {
        "rule_id": "B-02",
        "rule_version": b_ver,
        "eligible": eligible,
        "recommended_method": recommended_method if c1_ok else None,
        "target_rule_id": target_rule_id if c1_ok else None,
        "conditions": conditions,
        "failed_conditions": failed,
        "correction_executed": False,
    }

    record = AssessmentRecord(
        check_id="B-02.eligibility",
        rule_id="B-02",
        rule_version=b_ver,
        scope=scope,
        outcome=Outcome.PASS if eligible else Outcome.BLOCKED,
        evidence=result,
        confidence=None,
        limitations=(),
        decision_basis=(
            f"B-02 all 6 structural conditions met for {recommended_method} ({target_rule_id}); no correction executed"
            if eligible
            else f"B-02 ineligible: failed {', '.join(failed)}"
        ),
    )
    return result, record
