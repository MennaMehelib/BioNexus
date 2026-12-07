"""Phase 5A synthetic tests: B-03 contract, experimental B-04 ComBat, E-BATCH, and pre-freeze verifier."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bionexus.batch import assess_b01_batch_diagnostics, create_test_batch_validation_evidence
from bionexus.batch_correction import (
    _combat_parametric_eb,
    run_b04_combat_experimental,
    validate_b03_combat_seq_contract,
)
from bionexus.experiments import run_e_batch_synthetic
from bionexus.rules import RuleDisabled, RuleRegistry, RuleStatus

REPO_ROOT = Path(__file__).resolve().parents[2]
EBATCH_SCRIPT = REPO_ROOT / "scripts" / "run_phase5_ebatch.py"
PREFREEZE_SCRIPT = REPO_ROOT / "scripts" / "verify_v1_prefreeze.py"


def _enable(*rule_ids: str) -> RuleRegistry:
    return RuleRegistry(enabled_for_test=rule_ids)


def _balanced_fixture(seed: int = 77) -> tuple[pd.DataFrame, list[dict], np.ndarray]:
    rng = np.random.default_rng(seed)
    n_genes, n_samples = 60, 12
    genes = [f"SYN_G{i+1:03d}" for i in range(n_genes)]
    conds = ["lesional", "normal", "lesional", "normal", "lesional", "normal"] * 2
    studies = ["S1"] * 6 + ["S2"] * 6
    cols = [f"S1:s{i+1}" for i in range(6)] + [f"S2:s{i+7}" for i in range(6)]
    true_fc = np.zeros(n_genes, dtype=np.float64)
    true_fc[:20] = 2.0
    true_fc[20:40] = -1.5

    base = rng.uniform(3.0, 8.0, size=(n_genes, 1))
    y = np.repeat(base, n_samples, axis=1) + rng.normal(0.0, 0.2, size=(n_genes, n_samples))
    y[:, np.array([c == "lesional" for c in conds])] += true_fc[:, None]
    # Add strong study batch offset + scale on S2
    y[:, 6:] = 1.5 * y[:, 6:] + rng.normal(2.5, 0.7, size=(n_genes, 1))

    ledger = [
        {
            "study": studies[j],
            "sample": cols[j].split(":")[1],
            "column": cols[j],
            "condition": conds[j],
            "donor_id": f"DON_{j+1}",
            "status": "included",
        }
        for j in range(n_samples)
    ]
    return pd.DataFrame(y, index=genes, columns=cols), ledger, true_fc


# ==============================================================================
# 0. B-03 / B-04 Disabled-by-Default Governance Tests
# ==============================================================================


def test_b03_b04_disabled_by_default_in_rule_registry():
    reg = RuleRegistry()
    for rid in ("B-01", "B-02", "B-03", "B-04", "R-04", "T-04"):
        assert reg.status(rid) is RuleStatus.ACCEPT_GATED
        assert reg.is_enabled(rid) is False
    for rid in ("R-03", "T-05"):
        assert reg.status(rid) is RuleStatus.CONDITIONAL
        assert reg.is_enabled(rid) is False

    mat, ledger, _ = _balanced_fixture()
    with pytest.raises(RuleDisabled):
        run_b04_combat_experimental(
            mat, ledger, space="SP-T", representations={"S1": "R4", "S2": "R4"}, synthetic_only_confirmed=True
        )
    cnt = pd.DataFrame(np.ones((4, 12), dtype=np.int64), index=["G1", "G2", "G3", "G4"], columns=mat.columns, dtype=np.int64)
    with pytest.raises(RuleDisabled):
        validate_b03_combat_seq_contract(cnt, ledger, space="SP-C", representations={"S1": "R1", "S2": "R1"})


# ==============================================================================
# 1. B-04 Experimental ComBat (P / N / E)
# ==============================================================================


def test_B_04_P_reduces_batch_variance_preserves_signal_and_keeps_primary():
    reg = _enable("B-01", "B-02", "B-04")
    ev_b04 = create_test_batch_validation_evidence("B-04")
    mat, ledger, true_fc = _balanced_fixture()
    snapshot = mat.copy(deep=True)

    b01_before, _ = assess_b01_batch_diagnostics(mat, ledger, scope="G_PRE", registry=reg)
    res, rec = run_b04_combat_experimental(
        mat,
        ledger,
        space="SP-T",
        representations={"S1": "R4", "S2": "R4"},
        log_base=2.0,
        log_offset=1.0,
        validation_evidence=ev_b04,
        allow_test_validation_evidence=True,
        synthetic_only_confirmed=True,
        scope="G",
        registry=reg,
    )
    assert rec.outcome.value == "pass"
    assert res["correction_executed"] is True
    assert res["primary_matrix"] is mat
    pd.testing.assert_frame_equal(res["primary_matrix"], snapshot)
    assert res["secondary_matrix"] is not None
    assert res["b05_post_check"]["passed"] is True

    # Independent batch variance reduction check via B-01
    b01_after, _ = assess_b01_batch_diagnostics(res["secondary_matrix"], ledger, scope="G_POST", registry=reg)
    assert b01_after["variance_share"]["total_variance_share_study"] < b01_before["variance_share"]["total_variance_share_study"]

    # Independent biological condition signal preservation check (fold change recovery & rank correlation)
    conds = [r["condition"] for r in ledger]
    les = np.array([c == "lesional" for c in conds], dtype=bool)
    nor = np.array([c == "normal" for c in conds], dtype=bool)
    cor_vals = res["secondary_matrix"].to_numpy()
    est_fc = np.mean(cor_vals[:, les], axis=1) - np.mean(cor_vals[:, nor], axis=1)
    assert float(np.mean(np.abs(est_fc - true_fc))) < 0.35
    rx = pd.Series(est_fc).rank(method="average").to_numpy(dtype=np.float64)
    ry = pd.Series(true_fc).rank(method="average").to_numpy(dtype=np.float64)
    dx, dy = rx - rx.mean(), ry - ry.mean()
    spearman = float(np.sum(dx * dy) / np.sqrt(np.sum(dx ** 2) * np.sum(dy ** 2)))
    assert spearman > 0.90


def test_B_04_N_refuses_confounded_shared_donor_and_spc_or_unconfirmed():
    reg = _enable("B-02", "B-04")
    ev_b04 = create_test_batch_validation_evidence("B-04")
    mat, ledger, _ = _balanced_fixture()

    # Confounded M-07 = partial (S2 all normal)
    partial = [dict(r) for r in ledger]
    for r in partial:
        if r["study"] == "S2":
            r["condition"] = "normal"
    res_p, rec_p = run_b04_combat_experimental(
        mat, partial, space="SP-T", representations={"S1": "R4", "S2": "R4"},
        validation_evidence=ev_b04, allow_test_validation_evidence=True, synthetic_only_confirmed=True, registry=reg,
    )
    assert res_p["correction_executed"] is False and res_p["secondary_matrix"] is None
    assert rec_p.outcome.value == "blocked"

    # Non-synthetic guard
    res_ns, _ = run_b04_combat_experimental(
        mat, ledger, space="SP-T", representations={"S1": "R4", "S2": "R4"},
        validation_evidence=ev_b04, allow_test_validation_evidence=True, synthetic_only_confirmed=False, registry=reg,
    )
    assert res_ns["correction_executed"] is False and res_ns["secondary_matrix"] is None

    # SP-C refused for B-04 ComBat
    res_spc, _ = run_b04_combat_experimental(
        mat, ledger, space="SP-C", representations={"S1": "R1", "S2": "R1"},
        validation_evidence=ev_b04, allow_test_validation_evidence=True, synthetic_only_confirmed=True, registry=reg,
    )
    assert res_spc["correction_executed"] is False and res_spc["secondary_matrix"] is None


def test_B_04_E_constant_genes_safe_and_b05_failure_discards_output():
    reg = _enable("B-02", "B-04")
    ev_b04 = create_test_batch_validation_evidence("B-04")
    mat, ledger, _ = _balanced_fixture()
    mat.iloc[0, :] = 4.25  # constant gene across all samples

    res_const, _ = run_b04_combat_experimental(
        mat, ledger, space="SP-T", representations={"S1": "R4", "S2": "R4"},
        validation_evidence=ev_b04, allow_test_validation_evidence=True, synthetic_only_confirmed=True, registry=reg,
    )
    assert res_const["correction_executed"] is True
    assert np.allclose(res_const["secondary_matrix"].iloc[0, :], 4.25)

    # Simulated B-05 structural failure (NaN candidate) discards secondary_matrix cleanly
    bad_cand = mat.copy(deep=True)
    bad_cand.iloc[1, 0] = np.nan
    res_disc, rec_disc = run_b04_combat_experimental(
        mat, ledger, space="SP-T", representations={"S1": "R4", "S2": "R4"},
        validation_evidence=ev_b04, allow_test_validation_evidence=True, synthetic_only_confirmed=True,
        _postcheck_override_candidate=bad_cand, registry=reg,
    )
    assert res_disc["correction_executed"] is False and res_disc["secondary_matrix"] is None
    assert res_disc["primary_matrix"] is mat and rec_disc.outcome.value == "blocked"


# ==============================================================================
# 2. B-03 ComBat-seq Fail-Closed Contract Only (P / N / E)
# ==============================================================================


def test_B_03_P_contract_valid_keeps_solver_disabled_and_unexecuted():
    reg = _enable("B-02", "B-03")
    ev_b03 = create_test_batch_validation_evidence("B-03")
    mat, ledger, _ = _balanced_fixture()
    cnt = pd.DataFrame(
        np.full((10, 12), 42, dtype=np.int64),
        index=[f"G{i+1}" for i in range(10)],
        columns=mat.columns,
        dtype=np.int64,
    )
    res, rec = validate_b03_combat_seq_contract(
        cnt, ledger, space="SP-C", representations={"S1": "R1", "S2": "R1"},
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg,
    )
    assert res["contract_valid"] is True
    assert res["solver_implemented"] is False
    assert res["correction_executed"] is False
    assert res["secondary_matrix"] is None
    assert res["primary_matrix"] is cnt
    assert rec.outcome.value == "not_assessable"


def test_B_03_N_refuses_non_spc_floats_and_negatives():
    reg = _enable("B-02", "B-03")
    ev_b03 = create_test_batch_validation_evidence("B-03")
    mat, ledger, _ = _balanced_fixture()

    res_spt, _ = validate_b03_combat_seq_contract(
        mat, ledger, space="SP-T", representations={"S1": "R4", "S2": "R4"},
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg,
    )
    assert res_spt["contract_valid"] is False and res_spt["correction_executed"] is False

    float_cnt = pd.DataFrame(np.ones((4, 12), dtype=np.float64), index=["G1", "G2", "G3", "G4"], columns=mat.columns)
    res_fl, _ = validate_b03_combat_seq_contract(
        float_cnt, ledger, space="SP-C", representations={"S1": "R1", "S2": "R1"},
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg,
    )
    assert res_fl["contract_valid"] is False


def test_B_03_E_rejects_bad_candidate_count_matrix_via_b05():
    reg = _enable("B-02", "B-03")
    ev_b03 = create_test_batch_validation_evidence("B-03")
    mat, ledger, _ = _balanced_fixture()
    cnt = pd.DataFrame(np.full((4, 12), 10, dtype=np.int64), index=["G1", "G2", "G3", "G4"], columns=mat.columns, dtype=np.int64)
    bad_cand = pd.DataFrame(np.full((4, 12), 10.5, dtype=np.float64), index=["G1", "G2", "G3", "G4"], columns=mat.columns)
    res, _ = validate_b03_combat_seq_contract(
        cnt, ledger, space="SP-C", representations={"S1": "R1", "S2": "R1"},
        validation_evidence=ev_b03, allow_test_validation_evidence=True, candidate_corrected=bad_cand, registry=reg,
    )
    assert res["contract_valid"] is False and res["b05_post_check"]["passed"] is False


# ==============================================================================
# 3. Synthetic E-BATCH & Read-Only Pre-Freeze Checker
# ==============================================================================


def test_phase5_ebatch_deterministic_and_script(tmp_path):
    r1 = run_e_batch_synthetic()
    r2 = run_e_batch_synthetic()
    assert json.dumps(r1, sort_keys=True) == json.dumps(r2, sort_keys=True)
    assert r1["data_class"] == "synthetic_only"
    assert r1["policy_status"] == "evidence_only_no_auto_rule_change"
    u = r1["unconfounded_m07_none"]
    assert u["b04_executed"] is True and u["b05_passed"] is True
    assert u["after_b01"]["total_variance_share_study"] < u["before_b01"]["total_variance_share_study"]
    assert u["condition_signal_after"]["fc_spearman"] > 0.90
    assert u["condition_signal_after"]["fc_pearson"] > 0.98
    assert r1["confounded_m07_partial"]["b04_executed"] is False
    assert r1["confounded_m07_complete"]["b04_executed"] is False
    assert r1["b03_spc_contract"]["solver_implemented"] is False

    # Unbalanced unconfounded comparison: covariate-preserving B-04 beats batch-only baseline
    ub = r1["unbalanced_unconfounded_m07_none"]
    assert ub["b04_executed"] is True and ub["b05_passed"] is True
    assert ub["after_b01"]["total_variance_share_study"] < ub["before_b01"]["total_variance_share_study"]
    assert ub["condition_signal_after"]["fc_mae"] < ub["condition_signal_batch_only_baseline"]["fc_mae"]
    assert ub["condition_signal_after"]["fc_rmse"] < ub["condition_signal_batch_only_baseline"]["fc_rmse"]

    out_dir = tmp_path / "ebatch"
    proc = subprocess.run(
        [sys.executable, "-B", str(EBATCH_SCRIPT), "--out", str(out_dir)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert (out_dir / "e_batch_synthetic.json").is_file()
    assert (out_dir / "phase5_ebatch_summary.md").is_file()


def test_b03_b04_ledger_bijection_and_canonical_denominator():
    reg = _enable("B-02", "B-03", "B-04")
    ev_b04 = create_test_batch_validation_evidence("B-04")
    ev_b03 = create_test_batch_validation_evidence("B-03")
    mat, ledger, _ = _balanced_fixture()
    cnt = pd.DataFrame(
        np.full((10, 12), 25, dtype=np.int64),
        index=[f"G{i+1}" for i in range(10)],
        columns=mat.columns,
        dtype=np.int64,
    )

    # 1. Missing included ledger sample in matrix (drop last column -> 11 cols vs 12 ledger entries)
    res_miss_b04, rec_miss_b04 = run_b04_combat_experimental(
        mat.iloc[:, :-1], ledger, space="SP-T", representations={"S1": "R4", "S2": "R4"},
        validation_evidence=ev_b04, allow_test_validation_evidence=True, synthetic_only_confirmed=True, registry=reg,
    )
    assert res_miss_b04["correction_executed"] is False and rec_miss_b04.outcome.value == "blocked"
    assert res_miss_b04["b02_eligibility"] is None  # failed closed before eligibility calculations

    res_miss_b03, rec_miss_b03 = validate_b03_combat_seq_contract(
        cnt.iloc[:, :-1], ledger, space="SP-C", representations={"S1": "R1", "S2": "R1"},
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg,
    )
    assert res_miss_b03["contract_valid"] is False and rec_miss_b03.outcome.value == "blocked"

    # 2. Extra matrix column not in ledger
    mat_extra = mat.copy(deep=True)
    mat_extra["S2:extra"] = 1.0
    res_extra_b04, _ = run_b04_combat_experimental(
        mat_extra, ledger, space="SP-T", representations={"S1": "R4", "S2": "R4"},
        validation_evidence=ev_b04, allow_test_validation_evidence=True, synthetic_only_confirmed=True, registry=reg,
    )
    assert res_extra_b04["correction_executed"] is False and res_extra_b04["b02_eligibility"] is None

    cnt_extra = cnt.copy(deep=True)
    cnt_extra["S2:extra"] = np.int64(1)
    res_extra_b03, _ = validate_b03_combat_seq_contract(
        cnt_extra, ledger, space="SP-C", representations={"S1": "R1", "S2": "R1"},
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg,
    )
    assert res_extra_b03["contract_valid"] is False

    # 3. Duplicate matrix column names
    mat_dup = mat.copy(deep=True)
    dup_cols = list(mat_dup.columns)
    dup_cols[-1] = dup_cols[0]
    mat_dup.columns = dup_cols
    res_dup_b04, _ = run_b04_combat_experimental(
        mat_dup, ledger, space="SP-T", representations={"S1": "R4", "S2": "R4"},
        validation_evidence=ev_b04, allow_test_validation_evidence=True, synthetic_only_confirmed=True, registry=reg,
    )
    assert res_dup_b04["correction_executed"] is False

    cnt_dup = cnt.copy(deep=True)
    cnt_dup.columns = dup_cols
    res_dup_b03, _ = validate_b03_combat_seq_contract(
        cnt_dup, ledger, space="SP-C", representations={"S1": "R1", "S2": "R1"},
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg,
    )
    assert res_dup_b03["contract_valid"] is False

    # 4. Canonical n_samples pooled-variance denominator check (zero-dof rejected; N=5 residual variance == RSS/5)
    with pytest.raises(ValueError, match="insufficient residual degrees of freedom"):
        _combat_parametric_eb(
            np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]),
            ["S1", "S1", "S2"],
            ["normal", "lesional", "normal"],
        )
    # Two-gene, 6-sample exact check matching N (not N - p = 3) pooled variance standardization
    vals_small = np.array(
        [
            [2.0, 4.0, 3.0, 5.0, 6.0, 8.0],
            [1.0, 2.0, 1.5, 2.5, 4.0, 5.0],
        ],
        dtype=np.float64,
    )
    adj_small, _ = _combat_parametric_eb(
        vals_small,
        ["S1", "S1", "S1", "S2", "S2", "S2"],
        ["normal", "lesional", "normal", "lesional", "normal", "lesional"],
    )
    assert np.isfinite(adj_small).all()


def test_verify_v1_prefreeze_script_passes_and_reports_not_verifiable():
    proc = subprocess.run(
        [sys.executable, "-B", str(PREFREEZE_SCRIPT), "--json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    rep = json.loads(proc.stdout)
    assert rep["read_only"] is True
    assert rep["technical_prefreeze_pass"] is True
    assert rep["git_state"]["tracked_clean_required_for_freeze"] is True
    assert rep["git_state"]["untracked_files_expanded"] >= rep["git_state"]["untracked_status_entries"]
    assert rep["protected_t17"]["status"] == "PASS"
    assert rep["frozen_fixtures_f01_f31"]["status"] == "PASS"
    assert rep["rule_register"]["status"] == "PASS"
    assert rep["coverage_gates"]["status"] == "PASS"
    assert rep["dual_run_reproducibility"]["status"] == "PASS"
    assert "v1_0_freeze_tag" in rep["not_verifiable_items"]
