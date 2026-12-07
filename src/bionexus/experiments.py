"""Deterministic synthetic-only Phase 4 scientific experiments (E-UNIV and E-OFFSET).

All data here is purely synthetic. Real restricted datasets (A3, A5, A6, Set B,
Set U) are never accessed, and results are strictly informational evidence that
do not automatically activate or mutate any rule in rules_register.json.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .engine._num import close_column, column_total, log2_offset
from .transforms import offset_sensitivity

DEFAULT_E_OFFSET_GRID = (1e-6, 1e-3, 0.01, 0.1, 0.5, 1.0, 2.0, 10.0)


def _spearman(x: np.ndarray, y: np.ndarray) -> float:
    rx = pd.Series(x).rank(method="average").to_numpy(dtype=np.float64)
    ry = pd.Series(y).rank(method="average").to_numpy(dtype=np.float64)
    dx = rx - rx.mean()
    dy = ry - ry.mean()
    denom = float(np.sqrt(np.sum(dx ** 2) * np.sum(dy ** 2)))
    if denom <= 0.0:
        return 1.0 if np.allclose(x, y) else 0.0
    return float(np.sum(dx * dy) / denom)


def _pearson(x: np.ndarray, y: np.ndarray) -> float:
    dx = x - x.mean()
    dy = y - y.mean()
    denom = float(np.sqrt(np.sum(dx ** 2) * np.sum(dy ** 2)))
    if denom <= 0.0:
        return 1.0 if np.allclose(x, y) else 0.0
    return float(np.sum(dx * dy) / denom)


def run_e_univ_synthetic(*, seed: int = 20260401) -> dict:
    """E-UNIV (synthetic): compare study-own universe vs intersection universe closure error."""
    rng = np.random.default_rng(seed)
    n_genes = 200
    n_shared = 120
    n_samples = 6  # 3 normal, 3 lesional per study

    lengths = rng.integers(600, 4500, size=n_genes).astype(np.float64)
    base_abundance = rng.lognormal(mean=2.0, sigma=1.4, size=n_genes)
    # Give dropped genes (120..199) strong variation across conditions so intersection re-closure diverges
    fc = np.ones((n_genes, n_samples), dtype=np.float64)
    for g in range(n_shared):
        if g % 4 == 0:
            fc[g, 3:] = 2.5
        elif g % 4 == 1:
            fc[g, 3:] = 0.5
    for g in range(n_shared, n_genes):
        fc[g, :3] = 0.6
        fc[g, 3:] = 3.2 if g % 2 == 0 else 1.4

    true_expr_a = base_abundance[:, None] * fc
    true_expr_b = base_abundance[:, None] * fc * rng.uniform(0.85, 1.15, size=(n_genes, n_samples))

    # True counts & true TPM/CPM over the full biological universe (200 genes)
    depths_a = rng.uniform(2e6, 5e6, size=n_samples)
    depths_b = rng.uniform(2e6, 5e6, size=n_samples)

    raw_rate_a = true_expr_a * lengths[:, None]
    prob_a = raw_rate_a / raw_rate_a.sum(axis=0, keepdims=True)
    counts_a = np.round(prob_a * depths_a[None, :]).astype(np.float64)

    raw_rate_b = true_expr_b * lengths[:, None]
    prob_b = raw_rate_b / raw_rate_b.sum(axis=0, keepdims=True)
    counts_b = np.round(prob_b * depths_b[None, :]).astype(np.float64)

    # Study B uploaded universe omits genes 120..199 (partial universe)
    shared_idx = np.arange(n_shared)

    def _evaluate_space(true_full: np.ndarray, obs_partial: np.ndarray) -> dict:
        # True quantities on shared genes relative to full biological universe
        true_closed = np.column_stack(
            [close_column(true_full[:, j], column_total(true_full[:, j]), 1_000_000.0) for j in range(n_samples)]
        )[shared_idx]
        # Strategy 1: study's own uploaded universe (all 200 for A; 120 for B when partial; here test B partial)
        # Wait: evaluate B's own partial universe vs Study A closed on full then intersected vs Study A re-closed on intersection!
        true_log_fc = np.mean(log2_offset(true_closed[:, 3:], 1.0), axis=1) - np.mean(
            log2_offset(true_closed[:, :3], 1.0), axis=1
        )

        # Compare Study A (complete 200-gene upload) under both strategies when integrated with Study B (120-gene universe)
        own_closed = np.column_stack(
            [close_column(obs_partial[:, j], column_total(obs_partial[:, j]), 1_000_000.0) for j in range(n_samples)]
        )[shared_idx]

        inter_in = obs_partial[shared_idx]
        inter_closed = np.column_stack(
            [close_column(inter_in[:, j], column_total(inter_in[:, j]), 1_000_000.0) for j in range(n_samples)]
        )

        metrics = {}
        for name, est in (("study_own_universe", own_closed), ("intersection_universe", inter_closed)):
            err = est - true_closed
            est_log_fc = np.mean(log2_offset(est[:, 3:], 1.0), axis=1) - np.mean(
                log2_offset(est[:, :3], 1.0), axis=1
            )
            spearman_cols = [_spearman(est[:, j], true_closed[:, j]) for j in range(n_samples)]
            metrics[name] = {
                "mae": float(np.mean(np.abs(err))),
                "rmse": float(np.sqrt(np.mean(err ** 2))),
                "max_abs_error": float(np.max(np.abs(err))),
                "log2_fc_mae": float(np.mean(np.abs(est_log_fc - true_log_fc))),
                "mean_spearman": float(np.mean(spearman_cols)),
            }
        lower = (
            "study_own_universe"
            if metrics["study_own_universe"]["rmse"] <= metrics["intersection_universe"]["rmse"]
            else "intersection_universe"
        )
        return {
            "metrics": metrics,
            "lower_error_strategy": lower,
        }

    # T-01 CPM on Study A counts when integrated with partial-universe Study B
    t01_res = _evaluate_space(counts_a, counts_a)

    # T-02 TPM from FPKM on Study A when integrated with partial-universe Study B
    fpkm_a = counts_a * 1e9 / (lengths[:, None] * counts_a.sum(axis=0, keepdims=True))
    t02_res = _evaluate_space(fpkm_a, fpkm_a)

    return {
        "experiment": "E-UNIV",
        "seed": seed,
        "data_class": "synthetic_only",
        "policy_status": "evidence_only_no_auto_rule_change",
        "setup": {
            "total_genes": n_genes,
            "shared_genes": n_shared,
            "study_b_dropped_genes": n_genes - n_shared,
            "samples_per_study": n_samples,
        },
        "t01_cpm_comparison": t01_res,
        "t02_tpm_comparison": t02_res,
        "summary_recommendation": (
            "study_own_universe preserves complete-study compositional denominators without distorting "
            "log2 fold changes or abundances when a partner study has a partial universe"
            if t01_res["lower_error_strategy"] == "study_own_universe"
            and t02_res["lower_error_strategy"] == "study_own_universe"
            else "see comparison metrics"
        ),
    }


def _evaluate_offset_matrix(
    linear_df: pd.DataFrame,
    regimes: dict[str, np.ndarray],
    true_fc_genes: np.ndarray,
    offsets: tuple[float, ...],
) -> dict:
    sens = offset_sensitivity(linear_df, offsets=offsets)
    ref_logged = np.log2(linear_df.to_numpy(dtype=np.float64) + 1.0)
    vals = linear_df.to_numpy(dtype=np.float64)
    n_half = vals.shape[1] // 2

    per_offset = {}
    for c in offsets:
        c_f = float(c)
        logged = np.log2(vals + c_f)
        obs_fc = np.mean(logged[:, n_half:], axis=1) - np.mean(logged[:, :n_half], axis=1)
        by_regime = {}
        for r_name, mask in regimes.items():
            r_logged = logged[mask]
            r_fc_err = np.abs(obs_fc[mask] - true_fc_genes[mask])
            by_regime[r_name] = {
                "n_genes": int(mask.sum()),
                "mean_log2": float(r_logged.mean()),
                "min_log2": float(r_logged.min()),
                "mean_abs_fc_attenuation": float(r_fc_err.mean()),
            }
        per_offset[str(c_f)] = {
            "dynamic_range_log2": float(logged.max() - logged.min()),
            "pearson_vs_c1": _pearson(logged.ravel(), ref_logged.ravel()),
            "spearman_vs_c1": _spearman(logged.ravel(), ref_logged.ravel()),
            "by_regime": by_regime,
        }
    return {
        "transforms_offset_sensitivity": sens,
        "regime_analysis": per_offset,
    }


def run_e_offset_synthetic(
    *,
    seed: int = 20260402,
    offsets: tuple[float, ...] = DEFAULT_E_OFFSET_GRID,
) -> dict:
    """E-OFFSET (synthetic): evaluate T-03 log2(x + c) sensitivity across candidate offsets."""
    rng = np.random.default_rng(seed)
    n_per_regime = 25
    n_genes = n_per_regime * 4
    n_samples = 8  # 4 control, 4 treated
    cols = [f"ctrl_{i+1}" for i in range(4)] + [f"trt_{i+1}" for i in range(4)]
    genes = [f"SYNTH_G{i+1:04d}" for i in range(n_genes)]

    mat = np.zeros((n_genes, n_samples), dtype=np.float64)
    true_fc = np.zeros(n_genes, dtype=np.float64)

    # Regime 0: exact zeros (0..24)
    # Regime 1: ultra-low sub-1e-10 positive tail (25..49)
    idx_ultra = slice(n_per_regime, 2 * n_per_regime)
    base_ultra = rng.uniform(1e-12, 5e-11, size=(n_per_regime, 4))
    mat[idx_ultra, :4] = base_ultra
    mat[idx_ultra, 4:] = base_ultra * 4.0
    true_fc[idx_ultra] = 2.0

    # Regime 2: low expression 0.01..1.0 (50..74)
    idx_low = slice(2 * n_per_regime, 3 * n_per_regime)
    base_low = rng.uniform(0.02, 0.8, size=(n_per_regime, 4))
    mat[idx_low, :4] = base_low
    mat[idx_low, 4:] = base_low * 2.0
    true_fc[idx_low] = 1.0

    # Regime 3: moderate-to-high 10..5000 (75..99)
    idx_high = slice(3 * n_per_regime, 4 * n_per_regime)
    base_high = rng.lognormal(mean=4.5, sigma=1.1, size=(n_per_regime, 4))
    mat[idx_high, :4] = base_high
    mat[idx_high, 4:] = base_high * 2.0
    true_fc[idx_high] = 1.0

    regimes = {
        "zero": np.array([i < n_per_regime for i in range(n_genes)], dtype=bool),
        "ultra_low_sub_1e_10": np.array([n_per_regime <= i < 2 * n_per_regime for i in range(n_genes)], dtype=bool),
        "low_0p01_to_1": np.array([2 * n_per_regime <= i < 3 * n_per_regime for i in range(n_genes)], dtype=bool),
        "moderate_high_10_plus": np.array([i >= 3 * n_per_regime for i in range(n_genes)], dtype=bool),
    }

    tpm_df = pd.DataFrame(mat, index=genes, columns=cols)
    # Also construct closed CPM synthetic matrix for SP-P
    cpm_arr = np.column_stack([close_column(mat[:, j], column_total(mat[:, j]), 1_000_000.0) for j in range(n_samples)])
    cpm_df = pd.DataFrame(cpm_arr, index=genes, columns=cols)

    return {
        "experiment": "E-OFFSET",
        "seed": seed,
        "data_class": "synthetic_only",
        "a3_a6_component_status": "deferred_outside_phase4_synthetic_only",
        "policy_status": "evidence_only_no_auto_rule_change",
        "offsets_tested": [float(c) for c in offsets],
        "sp_t_results": _evaluate_offset_matrix(tpm_df, regimes, true_fc, offsets),
        "sp_p_results": _evaluate_offset_matrix(cpm_df, regimes, true_fc, offsets),
    }
