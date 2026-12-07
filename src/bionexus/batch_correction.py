"""Isolated, disabled-by-default batch correction interfaces (B-03 contract, experimental B-04 ComBat).

CRITICAL GOVERNANCE CONSTRAINTS:
- Both B-03 and B-04 have status ACCEPT_GATED in rules_register.json and MUST remain
  disabled by default. Every public entrypoint checks RuleRegistry.require_enabled(...)
  and raises RuleDisabled unless explicitly enabled.
- Neither function is wired into run_project(), CLI commands, or Web UI handlers.
- B-03 (ComBat-seq) is implemented strictly as a fail-closed contract validator with NO
  negative-binomial solver, NO R invocation, and NO SciPy dependency.
- B-04 (ComBat) runs strictly after passing B-02 structural eligibility and trusted
  BatchRuleValidationEvidence, preserves the uncorrected primary matrix unconditionally,
  and enforces B-05 structural post-checks (discarding any failed candidate).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import rule_versions
from .batch import BatchRuleValidationEvidence, assess_b02_eligibility
from .engine.integrate import validate_corrected_matrix
from .engine.parse import INT64_MAX
from .records import AssessmentRecord, Outcome
from .rules import RuleRegistry


def _solve_linear_system(a_mat: np.ndarray, b_vec: np.ndarray) -> np.ndarray:
    """Pure-Python/NumPy Gaussian elimination with partial pivoting (avoids BLAS/LAPACK DLLs)."""
    n = a_mat.shape[0]
    aug = np.zeros((n, n + 1), dtype=np.float64)
    aug[:, :n] = a_mat
    aug[:, n] = b_vec
    for col in range(n):
        piv = col + int(np.argmax(np.abs(aug[col:, col])))
        if abs(float(aug[piv, col])) <= 1e-14:
            raise ValueError("singular design matrix in ComBat covariate regression")
        if piv != col:
            tmp = aug[col].copy()
            aug[col] = aug[piv]
            aug[piv] = tmp
        diag = float(aug[col, col])
        aug[col, col:] = aug[col, col:] / diag
        for row in range(n):
            if row != col:
                factor = float(aug[row, col])
                if factor != 0.0:
                    aug[row, col:] = aug[row, col:] - factor * aug[col, col:]
    return aug[:, n]


def _combat_parametric_eb(
    values: np.ndarray,
    batches: list[str],
    conditions: list[str],
    *,
    max_iter: int = 200,
    conv_tol: float = 1e-6,
) -> tuple[np.ndarray, dict]:
    """Parametric empirical Bayes ComBat (Johnson, Li & Rabinovic 2007) preserving conditions."""
    n_genes, n_samples = values.shape
    batch_levels = sorted(set(batches))
    cond_levels = sorted(set(conditions))
    n_batches = len(batch_levels)

    # Design matrix D: batch indicators [0..k-1] + condition covariates [k..p-1]
    cond_covs = [c for c in cond_levels[1:]]
    n_cols = n_batches + len(cond_covs)
    design = np.zeros((n_samples, n_cols), dtype=np.float64)
    batch_indices: list[np.ndarray] = []
    for i, b in enumerate(batch_levels):
        mask = np.array([x == b for x in batches], dtype=bool)
        design[mask, i] = 1.0
        batch_indices.append(np.flatnonzero(mask))
    for r, cond in enumerate(cond_covs):
        mask = np.array([x == cond for x in conditions], dtype=bool)
        design[mask, n_batches + r] = 1.0

    dof = n_samples - n_cols
    if dof < 1:
        raise ValueError(f"insufficient residual degrees of freedom (samples={n_samples}, params={n_cols})")

    dtd = np.einsum("si,sj->ij", design, design)
    b_hat = np.zeros((n_genes, n_cols), dtype=np.float64)
    for g in range(n_genes):
        rhs = np.einsum("si,s->i", design, values[g])
        b_hat[g] = _solve_linear_system(dtd, rhs)

    batch_sizes = np.array([len(idx) for idx in batch_indices], dtype=np.float64)
    grand_mean = np.einsum("i,gi->g", batch_sizes / float(n_samples), b_hat[:, :n_batches])
    stand_mean = np.repeat(grand_mean[:, None], n_samples, axis=1)
    if cond_covs:
        cond_part = np.einsum("gr,sr->gs", b_hat[:, n_batches:], design[:, n_batches:])
        stand_mean = stand_mean + cond_part

    fitted = np.einsum("gp,sp->gs", b_hat, design)
    resid = values - fitted
    var_pooled = np.sum(resid ** 2, axis=1) / float(n_samples)

    non_const = var_pooled > 1e-12
    out = values.copy()
    if not non_const.any():
        return out, {
            "n_genes_adjusted": 0,
            "n_constant_genes_unchanged": n_genes,
            "max_eb_iterations": 0,
        }

    eval_idx = np.flatnonzero(non_const)
    sd_pooled = np.sqrt(var_pooled[eval_idx])
    s_data = (values[eval_idx] - stand_mean[eval_idx]) / sd_pooled[:, None]

    n_eval = len(eval_idx)
    gamma_hat = np.zeros((n_batches, n_eval), dtype=np.float64)
    delta_hat = np.zeros((n_batches, n_eval), dtype=np.float64)
    for i, idx_s in enumerate(batch_indices):
        sub = s_data[:, idx_s]
        gamma_hat[i] = np.mean(sub, axis=1)
        delta_hat[i] = np.var(sub, axis=1, ddof=1)

    gamma_star = np.zeros_like(gamma_hat)
    delta_star = np.zeros_like(delta_hat)
    max_iters_seen = 0
    for i, idx_s in enumerate(batch_indices):
        n_b = float(len(idx_s))
        g_bar = float(np.mean(gamma_hat[i]))
        tau2 = max(1e-8, float(np.var(gamma_hat[i], ddof=1)) if n_eval > 1 else 1e-8)
        m_d = float(np.mean(delta_hat[i]))
        v_d = max(1e-8, float(np.var(delta_hat[i], ddof=1)) if n_eval > 1 else 1e-8)
        lam = (2.0 * v_d + m_d ** 2) / v_d
        theta = (m_d * (m_d ** 2 + v_d)) / v_d

        g_old = gamma_hat[i].copy()
        d_old = np.maximum(1e-8, delta_hat[i].copy())
        sub = s_data[:, idx_s]
        for it in range(1, max_iter + 1):
            g_new = (tau2 * n_b * gamma_hat[i] + d_old * g_bar) / (n_b * tau2 + d_old)
            sum_sq = np.sum((sub - g_new[:, None]) ** 2, axis=1)
            d_new = np.maximum(1e-8, (theta + 0.5 * sum_sq) / (0.5 * n_b + lam - 1.0))
            diff = max(
                float(np.max(np.abs(g_new - g_old) / np.maximum(1e-8, np.abs(g_old)))),
                float(np.max(np.abs(d_new - d_old) / np.maximum(1e-8, np.abs(d_old)))),
            )
            g_old = g_new
            d_old = d_new
            max_iters_seen = max(max_iters_seen, it)
            if diff < conv_tol:
                break
        gamma_star[i] = g_old
        delta_star[i] = d_old

    s_adj = np.zeros_like(s_data)
    for i, idx_s in enumerate(batch_indices):
        s_adj[:, idx_s] = (s_data[:, idx_s] - gamma_star[i][:, None]) / np.sqrt(delta_star[i])[:, None]

    out[eval_idx] = s_adj * sd_pooled[:, None] + stand_mean[eval_idx]
    return out, {
        "n_genes_adjusted": int(n_eval),
        "n_constant_genes_unchanged": int(n_genes - n_eval),
        "max_eb_iterations": int(max_iters_seen),
        "batches": batch_levels,
        "condition_covariates": cond_levels,
    }


def _validate_ledger_bijection(
    matrix: pd.DataFrame,
    sample_ledger: list[dict],
) -> tuple[dict[str, dict] | None, str | None]:
    """Enforce exact 1:1 bijection between matrix columns and included ledger samples."""
    if not isinstance(matrix, pd.DataFrame) or matrix.shape[0] == 0 or matrix.shape[1] == 0:
        return None, "matrix must be a non-empty DataFrame matching included ledger samples"
    if not isinstance(sample_ledger, list):
        return None, "sample_ledger must be a list of dicts"
    cols = [str(c) for c in matrix.columns]
    if len(cols) != len(set(cols)):
        seen_c: set[str] = set()
        dups = sorted({c for c in cols if c in seen_c or seen_c.add(c)})
        return None, f"duplicate matrix columns not permitted: {dups[:5]}"
    by_col: dict[str, dict] = {}
    for row in sample_ledger:
        if not isinstance(row, dict):
            return None, "each sample_ledger entry must be a dict"
        if row.get("status", "included") != "included":
            continue
        col_key = str(row.get("column") or row.get("sample") or "")
        if not col_key:
            return None, "included sample_ledger row is missing sample/column identifier"
        if col_key in by_col:
            return None, f"duplicate included sample_ledger key {col_key!r}"
        by_col[col_key] = row
    missing_in_matrix = sorted(set(by_col) - set(cols))
    extra_in_matrix = sorted(set(cols) - set(by_col))
    if missing_in_matrix or extra_in_matrix or len(cols) != len(by_col):
        return None, (
            f"matrix/ledger sample bijection failed "
            f"(missing_in_matrix={missing_in_matrix[:5]}, extra_in_matrix={extra_in_matrix[:5]})"
        )
    return by_col, None


def _fail_closed_b04(
    matrix: pd.DataFrame,
    *,
    scope: str,
    b4_ver: str,
    reason: str,
    b02_result: dict | None = None,
    b05_result: dict | None = None,
) -> tuple[dict, AssessmentRecord]:
    result = {
        "rule_id": "B-04",
        "rule_version": b4_ver,
        "method": "ComBat",
        "executed": False,
        "correction_executed": False,
        "primary_matrix": matrix,
        "secondary_matrix": None,
        "primary_role": "uncorrected",
        "secondary_role": None,
        "b02_eligibility": b02_result,
        "b05_post_check": b05_result,
        "reason": reason,
    }
    rec = AssessmentRecord(
        check_id="B-04.combat_experimental",
        rule_id="B-04",
        rule_version=b4_ver,
        scope=scope,
        outcome=Outcome.BLOCKED,
        evidence={
            "method": "ComBat",
            "executed": False,
            "reason": reason,
            "b02_eligible": b02_result["eligible"] if b02_result else False,
            "b05_passed": b05_result["passed"] if b05_result else None,
        },
        confidence=None,
        limitations=(),
        decision_basis=f"B-04 experimental ComBat refused/discarded: {reason}",
    )
    return result, rec


def run_b04_combat_experimental(
    matrix: pd.DataFrame,
    sample_ledger: list[dict],
    *,
    space: str,
    representations: dict[str, str],
    log_base: float | None = 2.0,
    log_offset: float | None = 1.0,
    study_log_params: dict[str, tuple[float | None, float | None]] | None = None,
    open_fact_requests: int = 0,
    validation_evidence: BatchRuleValidationEvidence | None = None,
    allow_test_validation_evidence: bool = False,
    synthetic_only_confirmed: bool = False,
    _postcheck_override_candidate: pd.DataFrame | None = None,
    scope: str = "group",
    registry: RuleRegistry | None = None,
) -> tuple[dict, AssessmentRecord]:
    """B-04 (ACCEPT_GATED): experimental synthetic-only ComBat on SP-T/SP-P behind B-02 + B-05."""
    reg = registry if registry is not None else RuleRegistry()
    reg.require_enabled("B-02")
    reg.require_enabled("B-04")
    b4_ver = rule_versions.rule_version("B-04")

    if not synthetic_only_confirmed:
        return _fail_closed_b04(
            matrix,
            scope=scope,
            b4_ver=b4_ver,
            reason="experimental B-04 execution is restricted to explicitly declared synthetic_only runs",
        )

    by_col, bij_err = _validate_ledger_bijection(matrix, sample_ledger)
    if bij_err is not None or by_col is None:
        return _fail_closed_b04(
            matrix,
            scope=scope,
            b4_ver=b4_ver,
            reason=bij_err or "matrix/ledger bijection failed",
        )

    b02_res, _ = assess_b02_eligibility(
        space=space,
        representations=representations,
        sample_ledger=sample_ledger,
        log_base=log_base,
        log_offset=log_offset,
        study_log_params=study_log_params,
        open_fact_requests=open_fact_requests,
        validation_evidence=validation_evidence,
        allow_test_validation_evidence=allow_test_validation_evidence,
        scope=scope,
        registry=reg,
    )
    if not b02_res["eligible"] or b02_res["target_rule_id"] != "B-04":
        return _fail_closed_b04(
            matrix,
            scope=scope,
            b4_ver=b4_ver,
            reason=(
                "B-02 structural eligibility failed or did not select B-04 (ComBat): "
                + ", ".join(b02_res["failed_conditions"] or [str(b02_res["target_rule_id"])])
            ),
            b02_result=b02_res,
        )

    cols = [str(c) for c in matrix.columns]
    batches = [str(by_col[c]["study"]) for c in cols]
    conditions = [str(by_col[c]["condition"]).strip() for c in cols]

    vals = matrix.to_numpy(dtype=np.float64, copy=True)
    if not np.isfinite(vals).all():
        return _fail_closed_b04(
            matrix,
            scope=scope,
            b4_ver=b4_ver,
            reason="input matrix contains non-finite values",
            b02_result=b02_res,
        )

    if _postcheck_override_candidate is not None:
        candidate = _postcheck_override_candidate
        eb_stats = {"overridden_for_b05_test": True}
    else:
        corrected_arr, eb_stats = _combat_parametric_eb(vals, batches, conditions)
        candidate = pd.DataFrame(corrected_arr, index=matrix.index.copy(), columns=matrix.columns.copy())

    b05_res = validate_corrected_matrix(matrix, candidate, space=space, method="ComBat")
    if not b05_res["passed"]:
        return _fail_closed_b04(
            matrix,
            scope=scope,
            b4_ver=b4_ver,
            reason=f"B-05 post-check failed and discarded corrected matrix: {b05_res['failed_checks']}",
            b02_result=b02_res,
            b05_result=b05_res,
        )

    result = {
        "rule_id": "B-04",
        "rule_version": b4_ver,
        "method": "ComBat",
        "executed": True,
        "correction_executed": True,
        "primary_matrix": matrix,
        "secondary_matrix": b05_res["secondary_matrix"],
        "primary_role": "uncorrected",
        "secondary_role": "batch_corrected",
        "user_notice": "A batch-corrected version is also provided (method ComBat). Your uncorrected matrix is the primary result.",
        "eb_stats": eb_stats,
        "b02_eligibility": b02_res,
        "b05_post_check": {k: v for k, v in b05_res.items() if k not in {"primary_matrix", "secondary_matrix"}},
    }
    rec = AssessmentRecord(
        check_id="B-04.combat_experimental",
        rule_id="B-04",
        rule_version=b4_ver,
        scope=scope,
        outcome=Outcome.PASS,
        evidence={
            "method": "ComBat",
            "space": space,
            "eb_stats": eb_stats,
            "b05_passed": True,
            "primary_uncorrected_preserved": True,
        },
        confidence=None,
        limitations=("Experimental synthetic-only ComBat output; uncorrected primary matrix preserved",),
        decision_basis="B-04 experimental ComBat completed after B-02 and B-05 validation passed",
    )
    return result, rec


def validate_b03_combat_seq_contract(
    matrix: pd.DataFrame,
    sample_ledger: list[dict],
    *,
    space: str,
    representations: dict[str, str],
    open_fact_requests: int = 0,
    validation_evidence: BatchRuleValidationEvidence | None = None,
    allow_test_validation_evidence: bool = False,
    candidate_corrected: pd.DataFrame | None = None,
    scope: str = "group",
    registry: RuleRegistry | None = None,
) -> tuple[dict, AssessmentRecord]:
    """B-03 (ACCEPT_GATED): fail-closed ComBat-seq contract validator ONLY (no NB solver, no R/SciPy)."""
    reg = registry if registry is not None else RuleRegistry()
    reg.require_enabled("B-02")
    reg.require_enabled("B-03")
    b3_ver = rule_versions.rule_version("B-03")

    if space != "SP-C":
        reason = f"B-03 ComBat-seq contract applies strictly to SP-C raw integer counts (got {space!r})"
        return {
            "rule_id": "B-03",
            "rule_version": b3_ver,
            "method": "ComBat-seq",
            "contract_valid": False,
            "solver_implemented": False,
            "correction_executed": False,
            "primary_matrix": matrix,
            "secondary_matrix": None,
            "reason": reason,
        }, AssessmentRecord(
            check_id="B-03.combat_seq_contract",
            rule_id="B-03",
            rule_version=b3_ver,
            scope=scope,
            outcome=Outcome.BLOCKED,
            evidence={"space": space, "solver_implemented": False},
            confidence=None,
            limitations=(),
            decision_basis=reason,
        )

    # Validate exact non-negative int64 counts without float coercion
    is_exact_int64 = (
        isinstance(matrix, pd.DataFrame)
        and matrix.shape[0] > 0
        and matrix.shape[1] > 0
        and not matrix.dtypes.apply(lambda dt: dt == np.bool_).any()
        and all(np.issubdtype(dt, np.integer) for dt in matrix.dtypes)
    )
    if is_exact_int64:
        arr = matrix.to_numpy(copy=False)
        min_v = int(arr.min())
        max_v = int(arr.max())
        int_range_ok = (min_v >= 0) and (max_v <= INT64_MAX)
    else:
        int_range_ok = False

    if not (is_exact_int64 and int_range_ok):
        reason = "B-03 ComBat-seq contract requires non-empty exact non-negative int64 matrix (no floats/negatives/booleans)"
        return {
            "rule_id": "B-03",
            "rule_version": b3_ver,
            "method": "ComBat-seq",
            "contract_valid": False,
            "solver_implemented": False,
            "correction_executed": False,
            "primary_matrix": matrix,
            "secondary_matrix": None,
            "reason": reason,
        }, AssessmentRecord(
            check_id="B-03.combat_seq_contract",
            rule_id="B-03",
            rule_version=b3_ver,
            scope=scope,
            outcome=Outcome.BLOCKED,
            evidence={"exact_int64": is_exact_int64, "int_range_ok": int_range_ok, "solver_implemented": False},
            confidence=None,
            limitations=(),
            decision_basis=reason,
        )

    _, bij_err = _validate_ledger_bijection(matrix, sample_ledger)
    if bij_err is not None:
        return {
            "rule_id": "B-03",
            "rule_version": b3_ver,
            "method": "ComBat-seq",
            "contract_valid": False,
            "solver_implemented": False,
            "correction_executed": False,
            "primary_matrix": matrix,
            "secondary_matrix": None,
            "reason": bij_err,
        }, AssessmentRecord(
            check_id="B-03.combat_seq_contract",
            rule_id="B-03",
            rule_version=b3_ver,
            scope=scope,
            outcome=Outcome.BLOCKED,
            evidence={"matrix_ledger_bijection": False, "reason": bij_err, "solver_implemented": False},
            confidence=None,
            limitations=(),
            decision_basis=bij_err,
        )

    b02_res, _ = assess_b02_eligibility(
        space=space,
        representations=representations,
        sample_ledger=sample_ledger,
        open_fact_requests=open_fact_requests,
        validation_evidence=validation_evidence,
        allow_test_validation_evidence=allow_test_validation_evidence,
        scope=scope,
        registry=reg,
    )
    if not b02_res["eligible"] or b02_res["target_rule_id"] != "B-03":
        reason = "B-02 structural eligibility failed for B-03 ComBat-seq: " + ", ".join(b02_res["failed_conditions"])
        return {
            "rule_id": "B-03",
            "rule_version": b3_ver,
            "method": "ComBat-seq",
            "contract_valid": False,
            "solver_implemented": False,
            "correction_executed": False,
            "primary_matrix": matrix,
            "secondary_matrix": None,
            "b02_eligibility": b02_res,
            "reason": reason,
        }, AssessmentRecord(
            check_id="B-03.combat_seq_contract",
            rule_id="B-03",
            rule_version=b3_ver,
            scope=scope,
            outcome=Outcome.BLOCKED,
            evidence={"b02_eligible": False, "failed_conditions": b02_res["failed_conditions"], "solver_implemented": False},
            confidence=None,
            limitations=(),
            decision_basis=reason,
        )

    b05_res = None
    if candidate_corrected is not None:
        b05_res = validate_corrected_matrix(matrix, candidate_corrected, space="SP-C", method="ComBat-seq")
        if not b05_res["passed"]:
            reason = f"B-05 SP-C count post-validation failed: {b05_res['failed_checks']}"
            return {
                "rule_id": "B-03",
                "rule_version": b3_ver,
                "method": "ComBat-seq",
                "contract_valid": False,
                "solver_implemented": False,
                "correction_executed": False,
                "primary_matrix": matrix,
                "secondary_matrix": None,
                "b02_eligibility": b02_res,
                "b05_post_check": {k: v for k, v in b05_res.items() if k not in {"primary_matrix", "secondary_matrix"}},
                "reason": reason,
            }, AssessmentRecord(
                check_id="B-03.combat_seq_contract",
                rule_id="B-03",
                rule_version=b3_ver,
                scope=scope,
                outcome=Outcome.BLOCKED,
                evidence={"b05_passed": False, "failed_checks": b05_res["failed_checks"], "solver_implemented": False},
                confidence=None,
                limitations=(),
                decision_basis=reason,
            )

    return {
        "rule_id": "B-03",
        "rule_version": b3_ver,
        "method": "ComBat-seq",
        "contract_valid": True,
        "solver_implemented": False,
        "correction_executed": False,
        "primary_matrix": matrix,
        "secondary_matrix": None,
        "b02_eligibility": b02_res,
        "b05_post_check": (
            {k: v for k, v in b05_res.items() if k not in {"primary_matrix", "secondary_matrix"}}
            if b05_res is not None else None
        ),
        "reason": "B-03 contract satisfied (SP-C exact int64, B-02 eligible, B-05 ready); ComBat-seq solver intentionally not implemented in V1",
    }, AssessmentRecord(
        check_id="B-03.combat_seq_contract",
        rule_id="B-03",
        rule_version=b3_ver,
        scope=scope,
        outcome=Outcome.NOT_ASSESSABLE,
        evidence={"contract_valid": True, "solver_implemented": False, "correction_executed": False},
        confidence=None,
        limitations=("B-03 ComBat-seq solver not implemented in V1 (no R/SciPy backend); primary uncorrected int64 counts kept",),
        decision_basis="B-03 structural contract valid, but ComBat-seq execution remains disabled/unimplemented in V1",
    )
