"""Phase 1 unit tests (synthetic only): M-05 donor overlap, M-07 all branches, and B-05 post-checks."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bionexus.engine.integrate import (
    assess_donor_overlap,
    integrate_group,
    study_condition_structure,
    validate_corrected_matrix,
)
from bionexus.engine.project import EXIT_OK, run_project, verify_run
from bionexus.engine.spt import prepare_spt_study
from bionexus.engine.synthetic import build_fixture, write_project


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _attach_donor_metadata(meta_src: Path, dest: Path, donor_values: list[str], *, col: str = "donor_id") -> Path:
    df = pd.read_csv(meta_src, sep="\t", dtype=str, keep_default_na=False)
    df[col] = donor_values[: len(df)]
    df.to_csv(dest, sep="\t", index=False, lineterminator="\n")
    return dest


# ==============================================================================
# M-05: Exact study-qualified donor overlap detection & sample ledger annotation
# ==============================================================================


def test_m05_positive_exact_donor_overlap_keeps_all_samples_and_annotates(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    proj_path = write_project(fx, tmp_path / "project.json", mode="integrate")
    doc = json.loads(proj_path.read_text(encoding="utf-8"))
    doc["studies"] = [s for s in doc["studies"] if s["study_id"] in {"S1", "S2"}]

    s1_meta_donor = _attach_donor_metadata(
        tmp_path / "inputs" / "S1_meta.tsv",
        tmp_path / "S1_meta_donor.tsv",
        ["DONOR_01", "DONOR_02", "DONOR_03"],
    )
    s2_meta_donor = _attach_donor_metadata(
        tmp_path / "inputs" / "S2_meta.tsv",
        tmp_path / "S2_meta_donor.tsv",
        ["DONOR_01", "DONOR_04", "DONOR_05"],
    )
    for st, mp in zip(doc["studies"], (s1_meta_donor, s2_meta_donor)):
        st["metadata"] = {
            "path": str(mp),
            "sha256": _sha(mp),
            "sample_column": "sample_id",
            "tissue_column": "tissue",
            "condition_column": "condition",
            "donor_column": "donor_id",
        }
    proj_path.write_text(json.dumps(doc, indent=2), encoding="utf-8")

    run_dir = tmp_path / "run_m05_pos"
    code, res = run_project(proj_path, run_dir, mode="integrate")
    assert code == EXIT_OK
    assert verify_run(run_dir)["passed"] is True

    # All samples kept (zero exclusions for donor overlap) and integrated matrix produced
    g1 = res["groups"][0]
    assert g1["integrated_samples"] == 6
    assert g1["validation_passed"] is True

    ledger = pd.read_csv(run_dir / "groups" / "G1" / "sample_ledger.tsv", sep="\t", dtype=str, keep_default_na=False)
    assert list(ledger.columns) == [
        "study", "sample", "column", "tissue", "condition",
        "tissue_original", "condition_original", "donor_id", "shared_donor", "status", "reason",
    ]
    shared_rows = ledger[ledger["shared_donor"] == "True"]
    assert sorted(shared_rows["column"].tolist()) == ["S1:s1a", "S2:s2a"]
    assert shared_rows["donor_id"].unique().tolist() == ["DONOR_01"]

    manifest = json.loads((run_dir / "groups" / "G1" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["donor_overlap"]["status"] == "overlap_detected"
    assert manifest["donor_overlap"]["shared_donors"] == {"DONOR_01": ["S1", "S2"]}
    assert manifest["donor_overlap"]["joint_inference"] == "limited"
    assert "M-05" in manifest["rules"]
    assert any(l.startswith("M-05:") and "DONOR_01" in l and "J = limited" in l for l in manifest["limitations"])


def test_m05_negative_similar_non_exact_donor_ids_not_linked(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    ups = {u.study_id: u for u in fx["uploads"]}
    import dataclasses

    m1 = _attach_donor_metadata(ups["S1"].metadata_path, tmp_path / "m1.tsv", ["DONOR_01", "DONOR_02", "DONOR_03"])
    # Case/hyphen/whitespace variations look similar but must NOT match exact DONOR_01
    m2 = _attach_donor_metadata(ups["S2"].metadata_path, tmp_path / "m2.tsv", ["donor_01", "DONOR-01", "DONOR_01 "])
    s1 = prepare_spt_study(dataclasses.replace(ups["S1"], metadata_path=m1, donor_column="donor_id"), fx["annotation"])
    s2 = prepare_spt_study(dataclasses.replace(ups["S2"], metadata_path=m2, donor_column="donor_id"), fx["annotation"])

    res = integrate_group({"studies": ["S1", "S2"], "group_id": "G1"}, {"S1": s1, "S2": s2}, 1.0, tmp_path / "g1")
    assert res["donor_overlap"]["status"] == "no_overlap_detected"
    assert res["donor_overlap"]["shared_donors"] == {}
    ledger = pd.read_csv(tmp_path / "g1" / "sample_ledger.tsv", sep="\t", dtype=str, keep_default_na=False)
    assert all(v == "False" for v in ledger["shared_donor"].tolist())
    assert any(l.startswith("M-05:") and "no exact donor ID overlap detected" in l for l in res["limitations"])


def test_m05_edge_absent_donor_ids_and_within_study_repeat(tmp_path):
    # Within-study repeated donor ID must NOT count as cross-study overlap;
    # only one study supplying donor IDs gives status="not_assessed".
    ledger = [
        {"study": "S1", "sample": "a", "column": "S1:a", "donor_id": "D1", "status": "included"},
        {"study": "S1", "sample": "b", "column": "S1:b", "donor_id": "D1", "status": "included"},
        {"study": "S2", "sample": "c", "column": "S2:c", "donor_id": "", "status": "included"},
    ]
    overlap = assess_donor_overlap(ledger)
    assert overlap["status"] == "not_assessed"
    assert overlap["shared_donors"] == {}
    assert overlap["studies_with_donor_ids"] == ["S1"]
    assert overlap["studies_without_donor_ids"] == ["S2"]
    assert overlap["joint_inference"] == "unknown_donor_overlap"
    assert all(row["shared_donor"] is False for row in ledger)


# ==============================================================================
# M-07: Complete structural coverage (none / partial / complete / not_applicable)
# ==============================================================================


@pytest.mark.parametrize(
    "rows,expected_structure",
    [
        (
            [
                {"study": "S1", "condition": "NN", "status": "included"},
                {"study": "S1", "condition": "PP", "status": "included"},
                {"study": "S2", "condition": "NN", "status": "included"},
                {"study": "S2", "condition": "PP", "status": "included"},
            ],
            "none",
        ),
        (
            [
                {"study": "S1", "condition": "NN", "status": "included"},
                {"study": "S1", "condition": "PP", "status": "included"},
                {"study": "S2", "condition": "NN", "status": "included"},
            ],
            "partial",
        ),
        (
            [
                {"study": "S1", "condition": "PP", "status": "included"},
                {"study": "S2", "condition": "NN", "status": "included"},
            ],
            "complete",
        ),
        (
            [
                {"study": "S1", "condition": "PP", "status": "included"},
                {"study": "S1", "condition": "NN", "status": "included"},
            ],
            "not_applicable",
        ),
        (
            [
                {"study": "S1", "condition": "", "status": "included"},
                {"study": "S2", "condition": "", "status": "included"},
            ],
            "not_applicable",
        ),
    ],
)
def test_m07_study_condition_structure_all_branches(rows, expected_structure):
    res = study_condition_structure(rows)
    assert res["rule_id"] == "M-07"
    assert res["structure"] == expected_structure


def test_m07_partial_confounding_emits_limitation_in_group_manifest(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    ups = {u.study_id: u for u in fx["uploads"]}
    import dataclasses

    # Make S2 have only 'normal' while S1 has both 'lesional' and 'normal' -> partial
    m2 = tmp_path / "s2_normal_only.tsv"
    df = pd.read_csv(ups["S2"].metadata_path, sep="\t", dtype=str, keep_default_na=False)
    df["condition"] = "normal"
    df.to_csv(m2, sep="\t", index=False, lineterminator="\n")
    s1 = prepare_spt_study(ups["S1"], fx["annotation"])
    s2 = prepare_spt_study(dataclasses.replace(ups["S2"], metadata_path=m2), fx["annotation"])

    res = integrate_group({"studies": ["S1", "S2"], "group_id": "G1"}, {"S1": s1, "S2": s2}, 1.0, tmp_path / "g1")
    manifest = json.loads((tmp_path / "g1" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["study_condition_structure"]["structure"] == "partial"
    assert any(l.startswith("M-07:") and "partial" in l for l in res["limitations"])


# ==============================================================================
# B-05: Independent deterministic corrected-matrix post-check validator (P/N/E)
# ==============================================================================


def _sample_df(values: list[list[float]], cols=("S1:a", "S2:b"), rows=("G1", "G2")) -> pd.DataFrame:
    return pd.DataFrame(values, index=list(rows), columns=list(cols))


def test_b05_positive_accepts_valid_corrected_and_preserves_uncorrected():
    uncorr_flt = _sample_df([[1.5, 2.5], [3.5, 4.5]])
    corr_flt = _sample_df([[1.6, 2.4], [3.4, 4.6]])
    res_t = validate_corrected_matrix(uncorr_flt, corr_flt, space="SP-T", method="ComBat_candidate")
    assert res_t["rule_id"] == "B-05"
    assert res_t["passed"] is True
    assert res_t["discarded"] is False
    assert res_t["failed_checks"] == []
    assert res_t["primary_matrix"] is uncorr_flt
    assert res_t["secondary_matrix"] is corr_flt

    uncorr_int = _sample_df([[10, 20], [30, 40]])
    corr_int = _sample_df([[0, 22], [29, 41]])
    res_c = validate_corrected_matrix(uncorr_int, corr_int, space="SP-C", method="ComBat_seq_candidate")
    assert res_c["passed"] is True
    assert res_c["checks"]["non_negative_integers"] is True
    assert res_c["secondary_matrix"] is corr_int


@pytest.mark.parametrize(
    "space,mutate,expected_check",
    [
        ("SP-T", lambda _: None, "corrected_provided"),
        ("SP-T", lambda u: _sample_df([[1.0], [2.0]], cols=("S1:a",)), "dimensions_match"),
        ("SP-T", lambda u: pd.DataFrame(u.to_numpy(), index=["G2", "G1"], columns=u.columns), "row_labels_match"),
        ("SP-T", lambda u: pd.DataFrame(u.to_numpy(), index=u.index, columns=["S2:b", "S1:a"]), "column_labels_match"),
        ("SP-T", lambda _: _sample_df([[np.nan, 1.0], [2.0, 3.0]]), "all_finite"),
        ("SP-P", lambda _: _sample_df([[np.inf, 1.0], [2.0, 3.0]]), "all_finite"),
        ("SP-C", lambda _: _sample_df([[-1, 2], [3, 4]]), "non_negative_integers"),
        ("SP-C", lambda _: _sample_df([[1.5, 2.0], [3.0, 4.0]]), "non_negative_integers"),
    ],
)
def test_b05_negative_discards_invalid_corrected_matrix_never_alters_uncorrected(space, mutate, expected_check):
    uncorr = _sample_df([[10.0, 20.0], [30.0, 40.0]])
    snapshot = uncorr.copy(deep=True)
    candidate = mutate(uncorr)
    res = validate_corrected_matrix(uncorr, candidate, space=space)
    assert res["passed"] is False
    assert res["discarded"] is True
    assert expected_check in res["failed_checks"]
    assert res["secondary_matrix"] is None
    assert res["secondary_role"] is None
    assert res["primary_matrix"] is uncorr
    pd.testing.assert_frame_equal(res["primary_matrix"], snapshot)


def test_b05_edge_rejects_invalid_space_and_unusable_dtype():
    uncorr = _sample_df([[1.0, 2.0], [3.0, 4.0]])
    with pytest.raises(ValueError, match="SP-C"):
        validate_corrected_matrix(uncorr, uncorr, space="SP-X")

    bad_dtype = pd.DataFrame([["not_a_number", "1"], ["2", "3"]], index=uncorr.index, columns=uncorr.columns)
    res = validate_corrected_matrix(uncorr, bad_dtype, space="SP-T")
    assert res["passed"] is False
    assert res["discarded"] is True
    assert res["checks"]["all_finite"] is False
    assert res["secondary_matrix"] is None
