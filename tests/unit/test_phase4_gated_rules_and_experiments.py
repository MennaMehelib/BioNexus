"""Phase 4 synthetic tests: R-04, T-04, B-01, B-02, disabled-by-default gates, and E-UNIV/E-OFFSET."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bionexus.batch import (
    BatchRuleValidationEvidence,
    assess_b01_batch_diagnostics,
    assess_b02_eligibility,
    create_test_batch_validation_evidence,
    verify_batch_rule_evidence,
)
from bionexus.experiments import run_e_offset_synthetic, run_e_univ_synthetic
from bionexus.log_scale import assess_r04_log_evidence, invert_t04_log_matrix
from bionexus.records import Outcome
from bionexus.rules import RuleDisabled, RuleRegistry, RuleStatus

REPO_ROOT = Path(__file__).resolve().parents[2]
EXP_SCRIPT = REPO_ROOT / "scripts" / "run_phase4_experiments.py"


def _enable(*rule_ids: str) -> RuleRegistry:
    return RuleRegistry(enabled_for_test=rule_ids)


def _eligible_ledger(*, donors=("D1", "D2", "D3", "D4", "D5", "D6")) -> list[dict]:
    return [
        {"study": "S1", "sample": "a1", "column": "S1:a1", "condition": "lesional", "donor_id": donors[0], "status": "included"},
        {"study": "S1", "sample": "a2", "column": "S1:a2", "condition": "normal", "donor_id": donors[1], "status": "included"},
        {"study": "S1", "sample": "a3", "column": "S1:a3", "condition": "lesional", "donor_id": donors[2], "status": "included"},
        {"study": "S2", "sample": "b1", "column": "S2:b1", "condition": "lesional", "donor_id": donors[3], "status": "included"},
        {"study": "S2", "sample": "b2", "column": "S2:b2", "condition": "normal", "donor_id": donors[4], "status": "included"},
        {"study": "S2", "sample": "b3", "column": "S2:b3", "condition": "normal", "donor_id": donors[5], "status": "included"},
    ]


# ==============================================================================
# 0. Disabled-by-default governance checks
# ==============================================================================


def test_phase4_rules_remain_gated_and_disabled_by_default():
    reg = RuleRegistry()
    for gated in ("R-04", "T-04", "B-01", "B-02", "B-03", "B-04"):
        assert reg.status(gated) is RuleStatus.ACCEPT_GATED
        assert reg.is_enabled(gated) is False
    for cond in ("R-03", "T-05"):
        assert reg.status(cond) is RuleStatus.CONDITIONAL
        assert reg.is_enabled(cond) is False

    df = pd.DataFrame([[1.0, 2.0], [3.0, 4.0]], index=["G1", "G2"], columns=["S1:a1", "S2:b1"])
    ledger = [
        {"study": "S1", "sample": "a1", "column": "S1:a1", "condition": "lesional", "status": "included"},
        {"study": "S2", "sample": "b1", "column": "S2:b1", "condition": "normal", "status": "included"},
    ]

    with pytest.raises(RuleDisabled):
        assess_r04_log_evidence(df, scope="S1", documented_base=2, documented_offset=1.0, documentation_citation="doc")
    with pytest.raises(RuleDisabled):
        invert_t04_log_matrix(df, scope="S1", documented_base=2, documented_offset=1.0, documentation_citation="doc")
    with pytest.raises(RuleDisabled):
        assess_b01_batch_diagnostics(df, ledger, scope="group")
    with pytest.raises(RuleDisabled):
        assess_b02_eligibility(space="SP-C", representations={"S1": "R1"}, sample_ledger=ledger)

    # T-04 with only T-04 enabled (without R-04) also fails closed
    with pytest.raises(RuleDisabled):
        invert_t04_log_matrix(
            df, scope="S1", documented_base=2, documented_offset=1.0, documentation_citation="doc",
            registry=_enable("T-04"),
        )


# ==============================================================================
# 1. R-04 Log Base & Offset Evidence (P/N/E)
# ==============================================================================


def test_R_04_P_documented_positive_and_zero_offset_pass():
    reg = _enable("R-04")
    # Case 1: c = 1.0 > 0 with ties at log2(0 + 1) = 0.0
    lin = np.array([[0.0, 4.0, 0.0], [3.0, 7.0, 15.0]], dtype=np.float64)
    logged = pd.DataFrame(np.log2(lin + 1.0), index=["G1", "G2"], columns=["s1", "s2", "s3"])
    rec = assess_r04_log_evidence(
        logged,
        scope="SYN_R04_POS",
        documented_base=2.0,
        documented_offset=1.0,
        documentation_citation="synthetic GEO series matrix log2(TPM + 1)",
        registry=reg,
    )
    assert rec.outcome is Outcome.PASS
    assert rec.evidence["offset_regime"] == "positive_offset"
    assert rec.evidence["supporting_min_ties"]["min_tie_count"] == 2
    assert rec.evidence["supporting_min_ties"]["supporting_evidence_only"] is True

    # Case 2: c = 0.0 with strictly positive linear values
    strict_pos = pd.DataFrame(np.log2(np.array([[0.5, 2.0], [4.0, 8.0]])), index=["G1", "G2"], columns=["s1", "s2"])
    rec0 = assess_r04_log_evidence(
        strict_pos,
        scope="SYN_R04_ZERO",
        documented_base=2.0,
        documented_offset=0.0,
        documentation_citation="synthetic strictly positive log2(TPM)",
        registry=reg,
    )
    assert rec0.outcome is Outcome.PASS
    assert rec0.evidence["offset_regime"] == "zero_offset_strictly_positive"
    assert rec0.evidence["strictly_positive_required"] is True
    assert rec0.evidence["expected_min_at_zero"] is None


def test_R_04_N_missing_docs_contradictions_and_bad_params_never_infer():
    reg = _enable("R-04")
    # Even with exact 0.0 minimum ties, missing base/offset/citation must yield NEED_FACT, never infer
    df = pd.DataFrame([[0.0, 0.0, 3.0], [0.0, 2.0, 4.0]], index=["G1", "G2"], columns=["s1", "s2", "s3"])
    for base, off, cite in [
        (None, 1.0, "doc"),
        (2.0, None, "doc"),
        (2.0, 1.0, None),
        (2.0, 1.0, "   "),
    ]:
        rec = assess_r04_log_evidence(
            df, scope="S", documented_base=base, documented_offset=off, documentation_citation=cite, registry=reg
        )
        assert rec.outcome is Outcome.NEED_FACT
        assert rec.evidence["supporting_min_ties"]["min_tie_count"] == 3

    # Contradiction: documented log2(x + 2) -> expected_min >= 1.0, but observed_min is 0.0
    rec_contra = assess_r04_log_evidence(
        df, scope="S", documented_base=2.0, documented_offset=2.0, documentation_citation="doc", registry=reg
    )
    assert rec_contra.outcome is Outcome.NEED_FACT

    # Invalid base <= 1 or negative offset -> BLOCKED
    rec_neg_off = assess_r04_log_evidence(
        df, scope="S", documented_base=2.0, documented_offset=-0.5, documentation_citation="doc", registry=reg
    )
    assert rec_neg_off.outcome is Outcome.BLOCKED
    rec_bad_base = assess_r04_log_evidence(
        df, scope="S", documented_base=1.0, documented_offset=1.0, documentation_citation="doc", registry=reg
    )
    assert rec_bad_base.outcome is Outcome.BLOCKED


def test_R_04_E_c0_underflow_na_preservation_and_non_finite():
    reg = _enable("R-04")
    # c = 0.0 where log value underflows to 0.0 in float64 -> BLOCKED (violates x > 0)
    df_underflow = pd.DataFrame([[-2000.0, 1.0]], index=["G1"], columns=["s1", "s2"])
    rec_uf = assess_r04_log_evidence(
        df_underflow, scope="S", documented_base=2.0, documented_offset=0.0, documentation_citation="doc", registry=reg
    )
    assert rec_uf.outcome is Outcome.BLOCKED

    # NaNs ignored without imputation when finite values exist -> PASS
    df_na = pd.DataFrame([[np.nan, 1.0], [2.0, 3.0]], index=["G1", "G2"], columns=["s1", "s2"])
    rec_na = assess_r04_log_evidence(
        df_na, scope="S", documented_base=2.0, documented_offset=1.0, documentation_citation="doc", registry=reg
    )
    assert rec_na.outcome is Outcome.PASS

    # Inf / strings -> NOT_ASSESSABLE
    df_inf = pd.DataFrame([[np.inf, 1.0]], index=["G1"], columns=["s1", "s2"])
    assert assess_r04_log_evidence(
        df_inf, scope="S", documented_base=2.0, documented_offset=1.0, documentation_citation="doc", registry=reg
    ).outcome is Outcome.NOT_ASSESSABLE


# ==============================================================================
# 2. T-04 Log Inversion (P/N/E)
# ==============================================================================


def test_T_04_P_exact_inversion_c_positive_and_c_zero_no_mutation():
    reg = _enable("R-04", "T-04")
    # c > 0 (base=2, c=1.0) with NaN preserved
    orig_lin = np.array([[0.0, 3.5], [12.25, np.nan]], dtype=np.float64)
    logged = pd.DataFrame(np.log2(orig_lin + 1.0), index=["G1", "G2"], columns=["s1", "s2"])
    snapshot = logged.copy(deep=True)

    r04 = assess_r04_log_evidence(logged, scope="S", documented_base=2, documented_offset=1.0, documentation_citation="doc", registry=reg)
    inv, rec = invert_t04_log_matrix(
        logged, scope="S", documented_base=2, documented_offset=1.0, documentation_citation="doc", r04_record=r04, registry=reg
    )
    assert rec.outcome is Outcome.PASS and inv is not None
    pd.testing.assert_frame_equal(logged, snapshot)  # input untouched
    assert np.allclose(inv.to_numpy()[~np.isnan(orig_lin)], orig_lin[~np.isnan(orig_lin)], atol=1e-12)
    assert np.isnan(inv.iloc[1, 1])

    # c == 0 strictly positive (base=10, c=0.0)
    pos_lin = np.array([[0.05, 10.0], [100.0, 2500.0]], dtype=np.float64)
    logged10 = pd.DataFrame(np.log10(pos_lin), index=["G1", "G2"], columns=["s1", "s2"])
    inv0, rec0 = invert_t04_log_matrix(
        logged10, scope="S", documented_base=10.0, documented_offset=0.0, documentation_citation="log10 strictly > 0", registry=reg
    )
    assert rec0.outcome is Outcome.PASS and inv0 is not None
    assert (inv0.to_numpy() > 0.0).all()
    assert np.allclose(inv0.to_numpy(), pos_lin, rtol=1e-12)


def test_T_04_N_refuses_missing_docs_failed_r04_and_negative_inversions():
    reg = _enable("R-04", "T-04")
    df = pd.DataFrame([[0.0, 1.0], [2.0, 3.0]], index=["G1", "G2"], columns=["s1", "s2"])

    inv_nf, rec_nf = invert_t04_log_matrix(
        df, scope="S", documented_base=None, documented_offset=1.0, documentation_citation="doc", registry=reg
    )
    assert inv_nf is None and rec_nf.outcome is Outcome.NEED_FACT

    # Contradicting R-04 blocks inversion
    bad_r04 = assess_r04_log_evidence(
        df, scope="S", documented_base=2.0, documented_offset=2.0, documentation_citation="doc", registry=reg
    )
    assert bad_r04.outcome is Outcome.NEED_FACT
    inv_r04, rec_r04 = invert_t04_log_matrix(
        df, scope="S", documented_base=2.0, documented_offset=2.0, documentation_citation="doc", r04_record=bad_r04, registry=reg
    )
    assert inv_r04 is None and rec_r04.outcome is Outcome.NEED_FACT

    # Direct call without r04 where b^y - c < -tol -> BLOCKED
    inv_neg, rec_neg = invert_t04_log_matrix(
        df, scope="S", documented_base=2.0, documented_offset=2.0, documentation_citation="doc", registry=reg
    )
    assert inv_neg is None and rec_neg.outcome is Outcome.BLOCKED


def test_T_04_E_c0_underflow_overflow_and_float_cancellation_clamp():
    reg = _enable("R-04", "T-04")
    # c=0 with underflow to 0.0 -> BLOCKED
    df_uf = pd.DataFrame([[-2000.0, 1.0]], index=["G1"], columns=["s1", "s2"])
    inv_uf, rec_uf = invert_t04_log_matrix(
        df_uf, scope="S", documented_base=2.0, documented_offset=0.0, documentation_citation="doc", registry=reg
    )
    assert inv_uf is None and rec_uf.outcome is Outcome.BLOCKED

    # Overflow -> BLOCKED
    df_of = pd.DataFrame([[5000.0, 1.0]], index=["G1"], columns=["s1", "s2"])
    inv_of, rec_of = invert_t04_log_matrix(
        df_of, scope="S", documented_base=2.0, documented_offset=1.0, documentation_citation="doc", registry=reg
    )
    assert inv_of is None and rec_of.outcome is Outcome.BLOCKED

    # Tiny IEEE-754 negative cancellation at exact log_2(0.3) + (-1e-16) is safely clamped to 0.0
    c_val = 0.3
    y_exact = math.log2(c_val) - 1e-16
    df_cancel = pd.DataFrame([[y_exact, 2.0]], index=["G1"], columns=["s1", "s2"])
    inv_c, rec_c = invert_t04_log_matrix(
        df_cancel, scope="S", documented_base=2.0, documented_offset=c_val, documentation_citation="doc", registry=reg
    )
    assert rec_c.outcome is Outcome.PASS and inv_c is not None
    assert float(inv_c.iloc[0, 0]) == 0.0


# ==============================================================================
# 3. B-01 Descriptive Batch Diagnostics (P/N/E)
# ==============================================================================


def test_B_01_P_pca_rle_variance_share_and_no_cutoffs():
    reg = _enable("B-01")
    # 20 genes x 6 samples: strong study shift (+4.0 in S2), smaller condition shift (+1.0 in lesional)
    rng = np.random.default_rng(123)
    base = rng.normal(loc=5.0, scale=0.3, size=(20, 6))
    # Inject study effect on S2 (cols 3, 4, 5)
    base[:, 3:] += 4.0
    # Inject condition effect on lesional (cols 0, 2, 3)
    base[:, [0, 2, 3]] += 1.0
    # Add one constant gene to test safe exclusion
    base[19, :] = 3.0

    ledger = _eligible_ledger()
    cols = [r["column"] for r in ledger]
    mat = pd.DataFrame(base, index=[f"G{i+1}" for i in range(20)], columns=cols)
    snapshot = mat.copy(deep=True)

    diag1, rec1 = assess_b01_batch_diagnostics(mat, ledger, scope="group_G1", registry=reg)
    diag2, _ = assess_b01_batch_diagnostics(mat, ledger, scope="group_G1", registry=reg)
    pd.testing.assert_frame_equal(mat, snapshot)
    assert rec1.outcome is Outcome.PASS
    assert diag1 == diag2  # deterministic PCA sign and metrics
    assert diag1["methodology"]["pca_observation_axis"].startswith("samples")
    assert len(diag1["pca"]["components"]) == 2
    # Study variance share exceeds condition share on this strong-batch fixture
    vs = diag1["variance_share"]
    assert vs["n_constant_genes_excluded"] == 1
    assert vs["total_variance_share_study"] > vs["total_variance_share_condition"]
    assert diag1["pca"]["components"][0]["r2_study"] > 0.7
    # No strong/weak threshold labels anywhere
    serialized = json.dumps(diag1).lower()
    assert "strong" not in serialized and "weak" not in serialized and "cutoff" not in serialized


def test_B_01_N_rejects_non_finite_and_misaligned_ledger():
    reg = _enable("B-01")
    ledger = _eligible_ledger()[:2]
    mat_nan = pd.DataFrame([[1.0, np.nan]], index=["G1"], columns=["S1:a1", "S1:a2"])
    d_nan, r_nan = assess_b01_batch_diagnostics(mat_nan, ledger, scope="g", registry=reg)
    assert d_nan is None and r_nan.outcome is Outcome.NOT_ASSESSABLE

    mat_bad_col = pd.DataFrame([[1.0, 2.0]], index=["G1"], columns=["S1:a1", "UNKNOWN:x"])
    d_mis, r_mis = assess_b01_batch_diagnostics(mat_bad_col, ledger, scope="g", registry=reg)
    assert d_mis is None and r_mis.outcome is Outcome.NOT_ASSESSABLE


def test_B_01_E_missing_or_single_condition_reports_none_safely():
    reg = _enable("B-01")
    ledger = [
        {"study": "S1", "sample": "a1", "column": "S1:a1", "condition": "", "status": "included"},
        {"study": "S1", "sample": "a2", "column": "S1:a2", "condition": "", "status": "included"},
        {"study": "S2", "sample": "b1", "column": "S2:b1", "condition": "", "status": "included"},
        {"study": "S2", "sample": "b2", "column": "S2:b2", "condition": "", "status": "included"},
    ]
    mat = pd.DataFrame(
        [[1.0, 1.5, 5.0, 5.2], [2.0, 2.2, 6.0, 6.1]],
        index=["G1", "G2"],
        columns=[r["column"] for r in ledger],
    )
    diag, rec = assess_b01_batch_diagnostics(mat, ledger, scope="g", registry=reg)
    assert rec.outcome is Outcome.PASS and diag is not None
    assert diag["variance_share"]["total_variance_share_condition"] is None
    assert diag["pca"]["components"][0]["r2_condition"] is None


# ==============================================================================
# 4. B-02 Structural Batch Correction Eligibility (P/N/E)
# ==============================================================================


def test_B_02_P_all_6_conditions_met_in_test_simulation_for_spc_and_spt():
    reg_spc = _enable("B-02", "B-03")
    ev_b03 = create_test_batch_validation_evidence("B-03")
    res_spc, rec_spc = assess_b02_eligibility(
        space="SP-C",
        representations={"S1": "R1", "S2": "R1"},
        sample_ledger=_eligible_ledger(),
        open_fact_requests=0,
        validation_evidence=ev_b03,
        allow_test_validation_evidence=True,
        registry=reg_spc,
    )
    assert rec_spc.outcome is Outcome.PASS
    assert res_spc["eligible"] is True
    assert res_spc["recommended_method"] == "ComBat-seq"
    assert res_spc["target_rule_id"] == "B-03"
    assert res_spc["correction_executed"] is False

    reg_spt = _enable("B-02", "B-04")
    ev_b04 = create_test_batch_validation_evidence("B-04")
    res_spt, rec_spt = assess_b02_eligibility(
        space="SP-T",
        representations={"S1": "R4", "S2": "R5"},
        sample_ledger=_eligible_ledger(),
        study_log_params={"S1": (2.0, 1.0), "S2": (2.0, 1.0)},
        open_fact_requests=0,
        validation_evidence=ev_b04,
        allow_test_validation_evidence=True,
        registry=reg_spt,
    )
    assert rec_spt.outcome is Outcome.PASS
    assert res_spt["eligible"] is True
    assert res_spt["recommended_method"] == "ComBat"
    assert res_spt["target_rule_id"] == "B-04"


def test_B_02_N_each_of_conditions_1_through_6_failing_individually():
    reg_all = _enable("B-02", "B-03", "B-04")
    ev_b03 = create_test_batch_validation_evidence("B-03")
    ev_b04 = create_test_batch_validation_evidence("B-04")

    # Condition 1 fails: mismatched log offsets in SP-T, or R2 in SP-C
    r1_off, _ = assess_b02_eligibility(
        space="SP-T", representations={"S1": "R4", "S2": "R4"}, sample_ledger=_eligible_ledger(),
        study_log_params={"S1": (2.0, 1.0), "S2": (2.0, 0.5)},
        validation_evidence=ev_b04, allow_test_validation_evidence=True, registry=reg_all,
    )
    assert r1_off["eligible"] is False and "c1_single_space_and_method" in r1_off["failed_conditions"]

    r1_spc, _ = assess_b02_eligibility(
        space="SP-C", representations={"S1": "R1", "S2": "R2"}, sample_ledger=_eligible_ledger(),
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg_all,
    )
    assert r1_spc["eligible"] is False and "c1_single_space_and_method" in r1_spc["failed_conditions"]

    # Condition 2 fails: only 1 study
    one_study = [r for r in _eligible_ledger() if r["study"] == "S1"]
    r2_one, _ = assess_b02_eligibility(
        space="SP-C", representations={"S1": "R1"}, sample_ledger=one_study,
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg_all,
    )
    assert r2_one["eligible"] is False and "c2_min_two_batches_two_samples" in r2_one["failed_conditions"]

    # Condition 3 fails: partial and complete M-07 confounding
    partial_ledger = _eligible_ledger()
    partial_ledger[4]["condition"] = "lesional"  # S2 becomes all-lesional -> partial
    partial_ledger[5]["condition"] = "lesional"
    r3_partial, _ = assess_b02_eligibility(
        space="SP-C", representations={"S1": "R1", "S2": "R1"}, sample_ledger=partial_ledger,
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg_all,
    )
    assert r3_partial["eligible"] is False and "c3_m07_structure_none" in r3_partial["failed_conditions"]

    # Condition 4 fails: NA/empty condition OR open fact request > 0
    na_cond = _eligible_ledger()
    na_cond[0]["condition"] = "NA"
    r4_na, _ = assess_b02_eligibility(
        space="SP-C", representations={"S1": "R1", "S2": "R1"}, sample_ledger=na_cond,
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg_all,
    )
    assert r4_na["eligible"] is False and "c4_defined_condition_no_na_no_open_facts" in r4_na["failed_conditions"]

    r4_open, _ = assess_b02_eligibility(
        space="SP-C", representations={"S1": "R1", "S2": "R1"}, sample_ledger=_eligible_ledger(),
        open_fact_requests=1, validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg_all,
    )
    assert r4_open["eligible"] is False and "c4_defined_condition_no_na_no_open_facts" in r4_open["failed_conditions"]

    # Condition 5 fails: shared donors AND conservatively on not_assessed
    r5_shared, _ = assess_b02_eligibility(
        space="SP-C", representations={"S1": "R1", "S2": "R1"},
        sample_ledger=_eligible_ledger(donors=("SHARED", "D2", "D3", "SHARED", "D5", "D6")),
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg_all,
    )
    assert r5_shared["eligible"] is False and "c5_no_shared_donors" in r5_shared["failed_conditions"]

    r5_unassessed, _ = assess_b02_eligibility(
        space="SP-C", representations={"S1": "R1", "S2": "R1"},
        sample_ledger=_eligible_ledger(donors=("", "", "", "", "", "")),
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg_all,
    )
    assert r5_unassessed["eligible"] is False and "c5_no_shared_donors" in r5_unassessed["failed_conditions"]

    # Condition 6 fails: without test simulation opt-in, or B-03 disabled, or None evidence
    r6_prod, _ = assess_b02_eligibility(
        space="SP-C", representations={"S1": "R1", "S2": "R1"}, sample_ledger=_eligible_ledger(),
        validation_evidence=ev_b03, allow_test_validation_evidence=False, registry=reg_all,
    )
    assert r6_prod["eligible"] is False and "c6_rule_frozen_and_validated" in r6_prod["failed_conditions"]


def test_B_02_E_single_sample_batch_and_forged_boolean_validation_rejected():
    reg_b02_only = _enable("B-02", "B-03")
    ev_b03 = create_test_batch_validation_evidence("B-03")

    # Single-sample batch (S2 has only 1 sample) fails MR-16 conservative condition 2
    single_sample = _eligible_ledger()[:4]
    res_single, _ = assess_b02_eligibility(
        space="SP-C", representations={"S1": "R1", "S2": "R1"}, sample_ledger=single_sample,
        validation_evidence=ev_b03, allow_test_validation_evidence=True, registry=reg_b02_only,
    )
    assert res_single["eligible"] is False
    assert "c2_min_two_batches_two_samples" in res_single["failed_conditions"]

    # Unregistered / forged BatchRuleValidationEvidence OR bare bool must always be rejected
    forged = BatchRuleValidationEvidence(
        rule_id="B-03", rule_version="0.1", frozen=True, e_batch_passed=True, set_b_passed=True,
        owner_decision_id="FORGED", od1_approved=True, od4_approved=True, evidence_sha256="b" * 64,
        verified_decision=None, test_only_simulation=True,
    )
    ok_forged, _ = verify_batch_rule_evidence(forged, target_rule_id="B-03", registry=reg_b02_only, allow_test_simulation=True)
    ok_bool, _ = verify_batch_rule_evidence(True, target_rule_id="B-03", registry=reg_b02_only, allow_test_simulation=True)
    assert ok_forged is False and ok_bool is False


# ==============================================================================
# 5. Synthetic E-UNIV and E-OFFSET Experiments & CLI Runner
# ==============================================================================


def test_phase4_experiments_deterministic_synthetic_only_and_cli(tmp_path):
    u1 = run_e_univ_synthetic()
    u2 = run_e_univ_synthetic()
    assert json.dumps(u1, sort_keys=True) == json.dumps(u2, sort_keys=True)
    assert u1["data_class"] == "synthetic_only"
    assert u1["policy_status"] == "evidence_only_no_auto_rule_change"
    assert u1["t01_cpm_comparison"]["lower_error_strategy"] == "study_own_universe"
    assert u1["t02_tpm_comparison"]["lower_error_strategy"] == "study_own_universe"

    o1 = run_e_offset_synthetic()
    o2 = run_e_offset_synthetic()
    assert json.dumps(o1, sort_keys=True) == json.dumps(o2, sort_keys=True)
    assert o1["data_class"] == "synthetic_only"
    assert o1["a3_a6_component_status"] == "deferred_outside_phase4_synthetic_only"
    assert "sp_t_results" in o1 and "sp_p_results" in o1

    # Invalid offsets rejected by transforms.offset_sensitivity
    with pytest.raises(ValueError):
        run_e_offset_synthetic(offsets=(0.1, 10.0))  # missing c=1.0 reference

    out_dir = tmp_path / "exp_out"
    proc = subprocess.run(
        [sys.executable, "-B", str(EXP_SCRIPT), "--out", str(out_dir)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    summary = json.loads(proc.stdout)
    assert (out_dir / "e_univ_synthetic.json").is_file()
    assert (out_dir / "e_offset_synthetic.json").is_file()
    assert (out_dir / "phase4_experiments_summary.md").is_file()
    assert summary["a3_a6_component_status"] == "deferred_outside_phase4_synthetic_only"
