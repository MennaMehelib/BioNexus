"""Unit tests for M1.5-2 Replayable Decision Artifact (G-04 0.2, R-D1..R-D6)."""

from __future__ import annotations

import copy
import dataclasses
import gc
import gzip
import hashlib
import json
import os
import pickle
import stat
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from bionexus import decisions as dec_mod
from bionexus import rule_versions
from bionexus.decisions import (
    _VERIFIED_OVERRIDE_REFS,
    _VERIFIED_PROJECTION_REFS,
    DECISION_CHECK_ID,
    DecisionResult,
    VerifiedDecisions,
    VerifiedMapping,
    VerifiedOrientationOverride,
    VerifiedProjection,
    _cleanup_verified_override,
    _cleanup_verified_projection,
    is_verified_orientation_override,
    is_verified_projection,
    verify_decisions,
)
from bionexus.provenance import sha256_file
from bionexus.records import AssessmentRecord, Outcome, State, combine_outcomes


def _write_inputs(
    tmp_path: Path,
    matrix_bytes: bytes = b"gene\tS1\tS2\nG1\t1\t2\n",
    meta_bytes: bytes = b"sample_id\tcondition\nS1\tctrl\nS2\ttreated\n",
    *,
    matrix_name: str = "matrix.tsv",
    meta_name: str = "metadata.tsv",
) -> tuple[Path, Path, str, str]:
    m_path = tmp_path / matrix_name
    md_path = tmp_path / meta_name
    m_path.write_bytes(matrix_bytes)
    md_path.write_bytes(meta_bytes)
    return m_path, md_path, sha256_file(m_path), sha256_file(md_path)


def _valid_payload(matrix_sha: str, meta_sha: str, **overrides) -> dict:
    payload: dict = {
        "schema_version": "1.0",
        "decision_id": "dec_study1",
        "status": "approved",
        "approved_by": "owner",
        "approved_at": "2026-11-29T12:30:45Z",
        "study": "GSE0001",
        "inputs": {
            "matrix_sha256": matrix_sha,
            "metadata_sha256": meta_sha,
        },
        "sample_id_mapping": {
            "decision_id": "dec_study1.map_1",
            "pairs": [
                {"matrix_id": "S1_mat", "metadata_id": "S1"},
                {"matrix_id": "S2_mat", "metadata_id": "S2"},
            ],
        },
        "metadata_projections": [
            {
                "decision_id": "dec_study1.proj_cond",
                "target_field": "condition",
                "source_column": "!Sample_characteristics_ch1",
                "mode": "value_map",
                "value_map": {"control_rep1": "control", "control_rep2": "control", "case": "treated"},
            },
            {
                "decision_id": "dec_study1.proj_tissue",
                "target_field": "tissue",
                "source_column": "tissue_raw",
                "mode": "whole_column",
            },
        ],
        "orientation_override": {
            "decision_id": "dec_study1.orient_1",
            "orientation": "as_is",
            "rationale": "confirmed targeted panel layout",
        },
    }
    payload.update(overrides)
    return payload


def _write_artifact(tmp_path: Path, payload: dict, name: str = "decisions.json") -> Path:
    art_path = tmp_path / name
    art_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return art_path


def _assert_blocked_contract(
    res: DecisionResult,
    *,
    expected_reason: str | None = None,
    expected_scope: str | None = None,
) -> AssessmentRecord:
    assert isinstance(res, DecisionResult)
    assert res.decisions is None
    assert isinstance(res.records, tuple)
    assert len(res.records) == 1
    rec = res.records[0]
    assert isinstance(rec, AssessmentRecord)
    assert rec.check_id == DECISION_CHECK_ID
    assert rec.rule_id == "G-04"
    assert rec.rule_version == rule_versions.rule_version("G-04")
    assert rec.outcome is Outcome.BLOCKED
    if expected_scope is not None:
        assert rec.scope == expected_scope
    assert rec.evidence.get("decisions_applied") is False
    assert rec.evidence.get("decisions_verified") is False
    assert rec.evidence.get("scientific_processing") == "not_performed"
    assert isinstance(rec.evidence.get("reason"), str) and rec.evidence["reason"]
    if expected_reason is not None:
        assert rec.evidence["reason"] == expected_reason
    assert isinstance(rec.decision_basis, str) and rec.decision_basis
    assert combine_outcomes(res.records) is State.INCOMPATIBLE
    json.dumps(rec.to_dict(), allow_nan=False)
    return rec


# ------------------------------------------------------------------ R-D1: valid artifact & determinism
def test_G04_P_valid_artifact(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    payload = _valid_payload(m_sha, md_sha)
    art = _write_artifact(tmp_path, payload)

    res = verify_decisions(
        art,
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE0001",
    )
    assert isinstance(res, DecisionResult)
    assert len(res.records) == 1
    rec = res.records[0]
    assert rec.check_id == DECISION_CHECK_ID
    assert rec.rule_id == "G-04"
    assert rec.rule_version == rule_versions.rule_version("G-04")
    assert rec.outcome is Outcome.PASS
    assert rec.scope == str(art)
    assert rec.evidence["decisions_applied"] is False
    assert rec.evidence["decisions_verified"] is True
    assert rec.evidence["decision_id"] == "dec_study1"
    assert rec.evidence["nested_decision_ids"] == [
        "dec_study1.map_1",
        "dec_study1.orient_1",
        "dec_study1.proj_cond",
        "dec_study1.proj_tissue",
    ]
    assert rec.evidence["matrix_sha256"] == m_sha
    assert rec.evidence["metadata_sha256"] == md_sha
    assert combine_outcomes(res.records) is State.COMPATIBLE

    dec = res.decisions
    assert isinstance(dec, VerifiedDecisions)
    assert dec.schema_version == "1.0"
    assert dec.decision_id == "dec_study1"
    assert dec.status == "approved"
    assert dec.approved_by == "owner"
    assert dec.approved_at == "2026-11-29T12:30:45Z"
    assert dec.study == "GSE0001"
    assert dec.matrix_sha256 == m_sha
    assert dec.metadata_sha256 == md_sha

    assert isinstance(dec.sample_id_mapping, VerifiedMapping)
    assert dec.sample_id_mapping.decision_id == "dec_study1.map_1"
    assert dec.sample_id_mapping.as_dict() == {"S1_mat": "S1", "S2_mat": "S2"}

    assert len(dec.metadata_projections) == 2
    cond_proj, tissue_proj = dec.metadata_projections
    assert isinstance(cond_proj, VerifiedProjection)
    assert cond_proj.target_field == "condition"
    assert cond_proj.mode == "value_map"
    assert cond_proj.value_map_dict() == {
        "case": "treated",
        "control_rep1": "control",
        "control_rep2": "control",
    }
    assert tissue_proj.target_field == "tissue"
    assert tissue_proj.mode == "whole_column"
    assert tissue_proj.value_map == ()
    assert tissue_proj.value_map_dict() == {}

    assert isinstance(dec.orientation_override, VerifiedOrientationOverride)
    assert dec.orientation_override.decision_id == "dec_study1.orient_1"
    assert dec.orientation_override.orientation == "as_is"
    assert dec.orientation_override.rationale == "confirmed targeted panel layout"


def test_G04_P_equivalent_serializations_equal(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    p1 = _valid_payload(m_sha, md_sha)
    # Reverse top-level keys, pair order, projection order, value_map key order, and formatting.
    p2 = {
        "orientation_override": {
            "rationale": "confirmed targeted panel layout",
            "orientation": "as_is",
            "decision_id": "dec_study1.orient_1",
        },
        "metadata_projections": [
            {
                "mode": "whole_column",
                "source_column": "tissue_raw",
                "target_field": "tissue",
                "decision_id": "dec_study1.proj_tissue",
            },
            {
                "value_map": {"case": "treated", "control_rep2": "control", "control_rep1": "control"},
                "mode": "value_map",
                "source_column": "!Sample_characteristics_ch1",
                "target_field": "condition",
                "decision_id": "dec_study1.proj_cond",
            },
        ],
        "sample_id_mapping": {
            "pairs": [
                {"metadata_id": "S2", "matrix_id": "S2_mat"},
                {"metadata_id": "S1", "matrix_id": "S1_mat"},
            ],
            "decision_id": "dec_study1.map_1",
        },
        "inputs": {"metadata_sha256": md_sha, "matrix_sha256": m_sha},
        "study": "GSE0001",
        "approved_at": "2026-11-29T12:30:45Z",
        "approved_by": "owner",
        "status": "approved",
        "decision_id": "dec_study1",
        "schema_version": "1.0",
    }
    a1 = tmp_path / "a1.json"
    a2 = tmp_path / "a2.json"
    a1.write_text(json.dumps(p1, indent=4), encoding="utf-8")
    a2.write_text(json.dumps(p2, separators=(",", ":")), encoding="utf-8")

    r1 = verify_decisions(a1, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    r2 = verify_decisions(a2, matrix_path=str(m_path), metadata_path=str(md_path), declared_study="GSE0001")
    r3 = verify_decisions(a1, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")

    assert r1.decisions is not None and r2.decisions is not None
    assert r1.decisions == r2.decisions == r3.decisions
    assert hash(r1.decisions) == hash(r2.decisions) == hash(r3.decisions)


def test_G04_E_empty_optional_sections_omitted_and_cardinalities(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    base = {
        "schema_version": "1.0",
        "decision_id": "dec_min",
        "status": "approved",
        "approved_by": "owner",
        "approved_at": "2026-11-29T00:00:00Z",
        "study": "GSE_MIN",
        "inputs": {"matrix_sha256": m_sha, "metadata_sha256": md_sha},
    }
    res_min = verify_decisions(
        _write_artifact(tmp_path, base, "min.json"),
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE_MIN",
    )
    assert res_min.decisions is not None
    assert res_min.decisions.sample_id_mapping is None
    assert res_min.decisions.metadata_projections == ()
    assert res_min.decisions.orientation_override is None
    assert res_min.records[0].evidence["nested_decision_ids"] == []
    assert res_min.records[0].evidence["n_mapping_pairs"] == 0

    three_proj = dict(
        base,
        metadata_projections=[
            {
                "decision_id": f"dec_min.p_{tf}",
                "target_field": tf,
                "source_column": f"col_{tf}",
                "mode": "whole_column",
            }
            for tf in ("organism", "tissue", "condition")
        ],
    )
    res_3 = verify_decisions(
        _write_artifact(tmp_path, three_proj, "proj3.json"),
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE_MIN",
    )
    assert res_3.decisions is not None
    assert [p.target_field for p in res_3.decisions.metadata_projections] == [
        "condition",
        "organism",
        "tissue",
    ]


def test_G04_E_result_immutability_and_determinism(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha))
    res = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    dec = res.decisions
    assert dec is not None

    with pytest.raises(FrozenInstanceError):
        dec.study = "MUTATED"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        res.decisions = None  # type: ignore[misc]
    assert dec.sample_id_mapping is not None
    with pytest.raises(FrozenInstanceError):
        dec.sample_id_mapping.pairs = ()  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        dec.orientation_override.orientation = "transpose"  # type: ignore[misc, union-attr]

    # Helpers return fresh dict copies; mutating them does not mutate verified state.
    d_copy = dec.sample_id_mapping.as_dict()
    d_copy["injected"] = "bad"
    assert "injected" not in dec.sample_id_mapping.as_dict()

    vm_copy = dec.metadata_projections[0].value_map_dict()
    vm_copy["injected"] = "bad"
    assert "injected" not in dec.metadata_projections[0].value_map_dict()


# ------------------------------------------------------------------ R-D2: schema, types, draft, dup keys
@pytest.mark.parametrize(
    "missing_key",
    ["schema_version", "decision_id", "status", "approved_by", "approved_at", "study", "inputs"],
)
def test_G04_N_missing_field(tmp_path, missing_key):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    payload = _valid_payload(m_sha, md_sha)
    del payload[missing_key]
    res = verify_decisions(
        _write_artifact(tmp_path, payload),
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE0001",
    )
    rec = _assert_blocked_contract(res, expected_reason="missing_required_fields")
    assert missing_key in rec.evidence["missing_fields"]


def test_G04_N_unexpected_field(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    payload = _valid_payload(m_sha, md_sha, unexpected_note="extra")
    res = verify_decisions(
        _write_artifact(tmp_path, payload),
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE0001",
    )
    rec = _assert_blocked_contract(res, expected_reason="unknown_top_level_fields")
    assert "unexpected_note" in rec.evidence["unknown_fields"]


def test_G04_N_unsupported_decision_type(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    payload = _valid_payload(m_sha, md_sha, donor_grouping={"decision_id": "dec_study1.donor"})
    res = verify_decisions(
        _write_artifact(tmp_path, payload),
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE0001",
    )
    rec = _assert_blocked_contract(res, expected_reason="unknown_top_level_fields")
    assert rec.evidence["decision_id"] == "dec_study1"


def test_G04_N_wrong_types(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    # Root is array rather than object
    arr_art = tmp_path / "array.json"
    arr_art.write_text("[1, 2, 3]", encoding="utf-8")
    _assert_blocked_contract(
        verify_decisions(arr_art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="root_not_object",
    )

    bad_cases = [
        ({"schema_version": 1.0}, "invalid_schema_version"),
        ({"schema_version": "2.0"}, "invalid_schema_version"),
        ({"schema_version": True}, "invalid_schema_version"),
        ({"decision_id": 123}, "invalid_decision_id"),
        ({"decision_id": True}, "invalid_decision_id"),
        ({"approved_by": ""}, "invalid_approved_by"),
        ({"approved_by": "   \t "}, "invalid_approved_by"),
        ({"approved_by": "owner\x00"}, "invalid_approved_by"),
        ({"approved_by": 99}, "invalid_approved_by"),
        ({"approved_at": 20261129}, "invalid_timestamp"),
        ({"study": ""}, "invalid_study"),
        ({"study": "   "}, "invalid_study"),
        ({"study": ["GSE0001"]}, "invalid_study"),
        ({"inputs": ["bad"]}, "invalid_inputs_section"),
        ({"inputs": {"matrix_sha256": m_sha}}, "invalid_inputs_section"),
        (
            {"inputs": {"matrix_sha256": m_sha, "metadata_sha256": md_sha, "extra": "x"}},
            "invalid_inputs_section",
        ),
        (
            {"inputs": {"matrix_sha256": m_sha.upper(), "metadata_sha256": md_sha}},
            "invalid_input_hash_format",
        ),
        (
            {"inputs": {"matrix_sha256": "a" * 63, "metadata_sha256": md_sha}},
            "invalid_input_hash_format",
        ),
    ]
    for idx, (override, reason) in enumerate(bad_cases):
        p = _valid_payload(m_sha, md_sha, **override)
        art = _write_artifact(tmp_path, p, f"wrong_type_{idx}.json")
        res = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
        _assert_blocked_contract(res, expected_reason=reason)


@pytest.mark.parametrize("bad_status", ["draft", "pending", "rejected", "APPROVED", "", None, True])
def test_G04_N_draft_rejected(tmp_path, bad_status):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    payload = _valid_payload(m_sha, md_sha, status=bad_status)
    res = verify_decisions(
        _write_artifact(tmp_path, payload),
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE0001",
    )
    _assert_blocked_contract(res, expected_reason="unapproved_status")


def test_G04_N_duplicate_json_keys(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    # Duplicate root key
    root_dup = (
        f'{{"schema_version": "1.0", "schema_version": "1.0", "decision_id": "d1", '
        f'"status": "approved", "approved_by": "o", "approved_at": "2026-11-29T00:00:00Z", '
        f'"study": "S", "inputs": {{"matrix_sha256": "{m_sha}", "metadata_sha256": "{md_sha}"}}}}'
    )
    a1 = tmp_path / "dup_root.json"
    a1.write_text(root_dup, encoding="utf-8")
    rec1 = _assert_blocked_contract(
        verify_decisions(a1, matrix_path=m_path, metadata_path=md_path, declared_study="S"),
        expected_reason="duplicate_json_key",
    )
    assert rec1.evidence["duplicate_key"] == "schema_version"

    # Duplicate nested key inside value_map (e.g., silent override attempt)
    nested_dup = (
        f'{{"schema_version": "1.0", "decision_id": "d1", "status": "approved", '
        f'"approved_by": "o", "approved_at": "2026-11-29T00:00:00Z", "study": "S", '
        f'"inputs": {{"matrix_sha256": "{m_sha}", "metadata_sha256": "{md_sha}"}}, '
        f'"metadata_projections": [{{"decision_id": "d1.p", "target_field": "condition", '
        f'"source_column": "c", "mode": "value_map", "value_map": {{"A": "x", "A": "y"}}}}]}}'
    )
    a2 = tmp_path / "dup_nested.json"
    a2.write_text(nested_dup, encoding="utf-8")
    rec2 = _assert_blocked_contract(
        verify_decisions(a2, matrix_path=m_path, metadata_path=md_path, declared_study="S"),
        expected_reason="duplicate_json_key",
    )
    assert rec2.evidence["duplicate_key"] == "A"


# ------------------------------------------------------------------ R-D3: hash binding & inputs
def test_G04_N_input_hash_mismatch(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art_bad_m = _write_artifact(tmp_path, _valid_payload("0" * 64, md_sha), "bad_m.json")
    rec_m = _assert_blocked_contract(
        verify_decisions(art_bad_m, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="input_hash_mismatch",
    )
    assert rec_m.evidence["mismatched_inputs"] == ["matrix"]
    assert rec_m.evidence["swapped_inputs"] is False

    art_bad_md = _write_artifact(tmp_path, _valid_payload(m_sha, "1" * 64), "bad_md.json")
    rec_md = _assert_blocked_contract(
        verify_decisions(art_bad_md, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="input_hash_mismatch",
    )
    assert rec_md.evidence["mismatched_inputs"] == ["metadata"]
    assert rec_md.evidence["swapped_inputs"] is False


def test_G04_P_hash_binds_compressed_bytes(tmp_path):
    plain_m = b"gene\tS1\nG1\t1\n"
    plain_md = b"sample_id\tcondition\nS1\tctrl\n"
    gz_m = gzip.compress(plain_m, mtime=111)
    gz_md = gzip.compress(plain_md, mtime=222)

    m_path, md_path, gz_m_sha, gz_md_sha = _write_inputs(
        tmp_path, gz_m, gz_md, matrix_name="matrix.tsv.gz", meta_name="metadata.tsv.gz"
    )
    plain_m_sha = hashlib.sha256(plain_m).hexdigest()
    plain_md_sha = hashlib.sha256(plain_md).hexdigest()
    assert gz_m_sha != plain_m_sha

    # Pinning compressed bytes passes; pinning decompressed bytes MUST fail.
    art_gz = _write_artifact(tmp_path, _valid_payload(gz_m_sha, gz_md_sha), "art_gz.json")
    ok = verify_decisions(art_gz, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    assert ok.decisions is not None
    assert ok.records[0].outcome is Outcome.PASS

    art_plain = _write_artifact(tmp_path, _valid_payload(plain_m_sha, plain_md_sha), "art_plain.json")
    bad = verify_decisions(art_plain, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    rec = _assert_blocked_contract(bad, expected_reason="input_hash_mismatch")
    assert rec.evidence["mismatched_inputs"] == ["matrix", "metadata"]


def test_G04_N_swapped_study_inputs(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha))
    # Caller swaps matrix_path and metadata_path at verification time.
    res = verify_decisions(art, matrix_path=md_path, metadata_path=m_path, declared_study="GSE0001")
    rec = _assert_blocked_contract(res, expected_reason="input_hash_mismatch")
    assert rec.evidence["mismatched_inputs"] == ["matrix", "metadata"]
    assert rec.evidence["swapped_inputs"] is True


def test_G04_N_matrix_mutated_after_approval(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha))
    assert verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001").decisions is not None

    m_path.write_bytes(b"gene\tS1\tS2\nG1\t1\t999\n")
    res = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    rec = _assert_blocked_contract(res, expected_reason="input_hash_mismatch")
    assert rec.evidence["mismatched_inputs"] == ["matrix"]


def test_G04_N_metadata_mutated_after_approval(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha))
    assert verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001").decisions is not None

    md_path.write_bytes(b"sample_id\tcondition\nS1\ttreated\nS2\ttreated\n")
    res = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    rec = _assert_blocked_contract(res, expected_reason="input_hash_mismatch")
    assert rec.evidence["mismatched_inputs"] == ["metadata"]


def test_G04_E_source_files_not_modified(tmp_path):
    m_raw = b"gene\tS1\nG1\t1\n"
    md_raw = b"sample_id\nS1\n"
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path, m_raw, md_raw)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha))
    art_before = art.read_bytes()

    verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="WRONG")

    assert art.read_bytes() == art_before
    assert m_path.read_bytes() == m_raw
    assert md_path.read_bytes() == md_raw


# ------------------------------------------------------------------ R-D4: declared-study binding
@pytest.mark.parametrize("declared", ["GSE9999", "gse0001", " GSE0001", "GSE0001 "])
def test_G04_N_declared_study_mismatch(tmp_path, declared):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha, study="GSE0001"))
    res = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study=declared)
    rec = _assert_blocked_contract(res, expected_reason="declared_study_mismatch")
    assert rec.evidence["artifact_study"] == "GSE0001"
    assert rec.evidence["declared_study"] == declared


@pytest.mark.parametrize("blank_study", [None, "", "   ", "\t\n"])
def test_G04_N_blank_declared_study(tmp_path, blank_study):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha, study="GSE0001"))
    res = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study=blank_study)
    _assert_blocked_contract(res, expected_reason="blank_declared_study")


# ------------------------------------------------------------------ R-D5: timestamp & IDs
@pytest.mark.parametrize("ts", ["2024-02-29T23:59:59Z", "2026-11-29T00:00:00Z", "2099-01-01T12:00:00Z"])
def test_G04_P_timestamp_utc_z(tmp_path, ts):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha, approved_at=ts))
    res = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    assert res.decisions is not None
    assert res.decisions.approved_at == ts


@pytest.mark.parametrize(
    "bad_ts",
    [
        "2026-11-29T12:30:45+00:00",
        "2026-11-29T12:30:45+02:00",
        "2026-11-29T12:30:45.123Z",
        "2026-11-29T12:30:45",
        "2026-11-29",
        "2026-11-29 12:30:45Z",
        "2026-11-29t12:30:45z",
        "2025-02-29T12:00:00Z",  # non-leap year Feb 29
        "2026-13-01T00:00:00Z",  # month 13
        "2026-11-29T23:59:60Z",  # leap second rejected by datetime
        "2026-11-29T12:30:45Z\n",  # trailing newline rejected by \Z
        "2026-11-29T12:30:4\u0660Z",  # non-ASCII digit
        "",
        None,
    ],
)
def test_G04_N_timestamp_invalid_forms(tmp_path, bad_ts):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha, approved_at=bad_ts))
    res = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    _assert_blocked_contract(res, expected_reason="invalid_timestamp")


def test_G04_N_duplicate_decision_ids(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    # Cross-section collision between mapping and override
    p1 = _valid_payload(m_sha, md_sha)
    p1["orientation_override"]["decision_id"] = "dec_study1.map_1"
    _assert_blocked_contract(
        verify_decisions(_write_artifact(tmp_path, p1, "d1.json"), matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="duplicate_decision_id",
    )

    # Cross-section collision between mapping and projection
    p2 = _valid_payload(m_sha, md_sha)
    p2["metadata_projections"][0]["decision_id"] = "dec_study1.map_1"
    _assert_blocked_contract(
        verify_decisions(_write_artifact(tmp_path, p2, "d2.json"), matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="duplicate_decision_id",
    )

    # Duplicate between two projections
    p3 = _valid_payload(m_sha, md_sha)
    p3["metadata_projections"][1]["decision_id"] = "dec_study1.proj_cond"
    _assert_blocked_contract(
        verify_decisions(_write_artifact(tmp_path, p3, "d3.json"), matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="duplicate_decision_id",
    )


@pytest.mark.parametrize(
    "bad_nested",
    [
        "other_root.map_1",         # foreign root
        "dec_study1",               # equals root without local
        "dec_study1.",              # empty local
        "dec_study1..map_1",        # local starts with '.' (fails local charset)
        "dec_study1._map_1",        # local starts with '_'
        "dec_study1.-map_1",        # local starts with '-'
        "dec_study1.bad space",     # whitespace inside ID
        "dec_study1." + "a" * 60,   # total > 64 chars
        123,
    ],
)
def test_G04_N_foreign_namespace_nested_id(tmp_path, bad_nested):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    payload = _valid_payload(m_sha, md_sha)
    payload["sample_id_mapping"]["decision_id"] = bad_nested
    res = verify_decisions(
        _write_artifact(tmp_path, payload),
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE0001",
    )
    _assert_blocked_contract(res, expected_reason="invalid_nested_decision_id")


def test_G04_E_dotted_root_id_and_64_char_boundary(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    root_64 = "A" + "b1._-" * 12 + "xyz"  # 1 + 60 + 3 = 64 chars
    assert len(root_64) == 64
    base_64 = {
        "schema_version": "1.0",
        "decision_id": root_64,
        "status": "approved",
        "approved_by": "owner",
        "approved_at": "2026-11-29T00:00:00Z",
        "study": "S1",
        "inputs": {"matrix_sha256": m_sha, "metadata_sha256": md_sha},
    }
    res_ok = verify_decisions(
        _write_artifact(tmp_path, base_64, "r64.json"),
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="S1",
    )
    assert res_ok.decisions is not None and res_ok.decisions.decision_id == root_64

    # 65-char root rejected; invalid first char rejected
    for bad_root in (root_64 + "a", ".starts_dot", "_starts_under", "dec_with_newline\n", "dec_\u0661"):
        p = dict(base_64, decision_id=bad_root)
        _assert_blocked_contract(
            verify_decisions(_write_artifact(tmp_path, p, "badroot.json"), matrix_path=m_path, metadata_path=md_path, declared_study="S1"),
            expected_reason="invalid_decision_id",
        )

    # Dotted root ID works seamlessly when nested ID fits within 64 chars
    dotted = _valid_payload(
        m_sha,
        md_sha,
        decision_id="study.v1",
        sample_id_mapping={
            "decision_id": "study.v1.map_1",
            "pairs": [{"matrix_id": "A", "metadata_id": "B"}],
        },
        metadata_projections=[
            {
                "decision_id": "study.v1.proj_1",
                "target_field": "organism",
                "source_column": "org",
                "mode": "whole_column",
            }
        ],
        orientation_override={
            "decision_id": "study.v1.orient_1",
            "orientation": "transpose",
            "rationale": "ok",
        },
    )
    res_dot = verify_decisions(
        _write_artifact(tmp_path, dotted, "dotted.json"),
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE0001",
    )
    assert res_dot.decisions is not None and res_dot.decisions.decision_id == "study.v1"


# ------------------------------------------------------------------ R-D6: block semantics
def test_G04_N_invalid_mapping_structures(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    bad_mappings = [
        None,
        "not_a_dict",
        {"decision_id": "dec_study1.map_1"},  # missing pairs
        {"decision_id": "dec_study1.map_1", "pairs": [], "extra": 1},
        {"decision_id": "dec_study1.map_1", "pairs": []},  # empty pairs
        {"decision_id": "dec_study1.map_1", "pairs": ["bad"]},
        {"decision_id": "dec_study1.map_1", "pairs": [{"matrix_id": "S1"}]},  # missing metadata_id
        {"decision_id": "dec_study1.map_1", "pairs": [{"matrix_id": "S1", "metadata_id": "S1", "extra": 1}]},  # extra key
        {"decision_id": "dec_study1.map_1", "pairs": [{"matrix_id": "", "metadata_id": "S1"}]},
        {"decision_id": "dec_study1.map_1", "pairs": [{"matrix_id": "S1", "metadata_id": "   "}]},
        {"decision_id": "dec_study1.map_1", "pairs": [{"matrix_id": 1, "metadata_id": "S1"}]},
        {
            "decision_id": "dec_study1.map_1",
            "pairs": [
                {"matrix_id": "M1", "metadata_id": "S1"},
                {"matrix_id": "M1", "metadata_id": "S2"},
            ],
        },  # one-to-many
        {
            "decision_id": "dec_study1.map_1",
            "pairs": [
                {"matrix_id": "M1", "metadata_id": "S1"},
                {"matrix_id": "M2", "metadata_id": "S1"},
            ],
        },  # many-to-one
    ]
    for idx, bad_map in enumerate(bad_mappings):
        payload = _valid_payload(m_sha, md_sha, sample_id_mapping=bad_map)
        res = verify_decisions(
            _write_artifact(tmp_path, payload, f"bad_map_{idx}.json"),
            matrix_path=m_path,
            metadata_path=md_path,
            declared_study="GSE0001",
        )
        _assert_blocked_contract(res, expected_reason="invalid_sample_id_mapping")


def test_G04_N_conflicting_decisions(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    # Two projections targeting the same canonical Tier A field
    conflict = _valid_payload(
        m_sha,
        md_sha,
        metadata_projections=[
            {
                "decision_id": "dec_study1.p1",
                "target_field": "condition",
                "source_column": "c1",
                "mode": "whole_column",
            },
            {
                "decision_id": "dec_study1.p2",
                "target_field": "condition",
                "source_column": "c2",
                "mode": "whole_column",
            },
        ],
    )
    _assert_blocked_contract(
        verify_decisions(_write_artifact(tmp_path, conflict, "c1.json"), matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="conflicting_metadata_projections",
    )

    bad_proj_cases = [
        None,
        [],
        ["not_a_dict"],
        [{"decision_id": "dec_study1.p1"}],  # missing required projection keys
        [{
            "decision_id": "other.p1",
            "target_field": "condition",
            "source_column": "c1",
            "mode": "whole_column",
        }],  # bad nested ID caught inside projection block
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "batch",
            "source_column": "c1",
            "mode": "whole_column",
        }],  # unsupported target field
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "condition",
            "source_column": "   ",
            "mode": "whole_column",
        }],  # blank source column
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "condition",
            "source_column": "c1",
            "mode": "infer_regex",
        }],  # unsupported mode
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "condition",
            "source_column": "c1",
            "mode": "whole_column",
            "extra": "bad",
        }],  # unknown key in whole_column
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "condition",
            "source_column": "c1",
            "mode": "whole_column",
            "value_map": {"a": "b"},
        }],  # value_map forbidden in whole_column
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "condition",
            "source_column": "c1",
            "mode": "value_map",
        }],  # value_map missing in value_map mode
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "condition",
            "source_column": "c1",
            "mode": "value_map",
            "value_map": {"a": "b"},
            "extra": "bad",
        }],  # unknown key in value_map
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "condition",
            "source_column": "c1",
            "mode": "value_map",
            "value_map": {},
        }],  # empty value_map
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "condition",
            "source_column": "c1",
            "mode": "value_map",
            "value_map": {"": "ctrl"},
        }],  # blank raw key
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "condition",
            "source_column": "c1",
            "mode": "value_map",
            "value_map": {"raw": "  "},
        }],  # blank canonical value
        [{
            "decision_id": "dec_study1.p1",
            "target_field": "condition",
            "source_column": "c1",
            "mode": "value_map",
            "value_map": {"raw": 123},
        }],  # non-str value
    ]
    for idx, bad_proj in enumerate(bad_proj_cases):
        p = _valid_payload(m_sha, md_sha, metadata_projections=bad_proj)
        res = verify_decisions(
            _write_artifact(tmp_path, p, f"bad_proj_{idx}.json"),
            matrix_path=m_path,
            metadata_path=md_path,
            declared_study="GSE0001",
        )
        _assert_blocked_contract(res)


def test_G04_N_invalid_override(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    bad_overrides = [
        None,
        "transpose",
        {"decision_id": "dec_study1.o1"},
        {"decision_id": "dec_study1.o1", "orientation": "as_is", "rationale": "ok", "extra": 1},
        {"decision_id": "dec_study1.o1", "orientation": "need_fact", "rationale": "x"},
        {"decision_id": "dec_study1.o1", "orientation": True, "rationale": "x"},
        {"decision_id": "dec_study1.o1", "orientation": "as_is", "rationale": ""},
        {"decision_id": "dec_study1.o1", "orientation": "as_is", "rationale": "   \t"},
        {"decision_id": "dec_study1.o1", "orientation": "as_is", "rationale": "ok\x00bad"},
        {"decision_id": "dec_study1.o1", "orientation": "as_is", "rationale": 123},
        {"decision_id": "other.o1", "orientation": "as_is", "rationale": "ok"},
    ]
    for idx, bad_ov in enumerate(bad_overrides):
        p = _valid_payload(m_sha, md_sha, orientation_override=bad_ov)
        res = verify_decisions(
            _write_artifact(tmp_path, p, f"bad_ov_{idx}.json"),
            matrix_path=m_path,
            metadata_path=md_path,
            declared_study="GSE0001",
        )
        _assert_blocked_contract(res)


# ------------------------------------------------------------------ Audit A / F / G edge cases
def test_G04_N_io_and_malformed_artifact_errors(tmp_path, monkeypatch):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)

    # Missing/blank/NUL artifact paths
    _assert_blocked_contract(
        verify_decisions(None, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="missing_artifact_path",
        expected_scope="<missing_decision_artifact>",
    )
    _assert_blocked_contract(
        verify_decisions("   ", matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="missing_artifact_path",
        expected_scope="<missing_decision_artifact>",
    )
    _assert_blocked_contract(
        verify_decisions("bad\x00.json", matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="invalid_artifact_path",
    )

    # Nonexistent & directory
    _assert_blocked_contract(
        verify_decisions(tmp_path / "missing.json", matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="artifact_read_error",
    )
    d = tmp_path / "subdir"
    d.mkdir()
    _assert_blocked_contract(
        verify_decisions(d, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="artifact_read_error",
    )

    # Empty, whitespace-only, UTF-8 BOM, invalid UTF-8, invalid JSON, NaN
    empty = tmp_path / "empty.json"
    empty.write_bytes(b"")
    _assert_blocked_contract(
        verify_decisions(empty, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="empty_artifact",
    )

    ws = tmp_path / "ws.json"
    ws.write_text(" \n\t ", encoding="utf-8")
    _assert_blocked_contract(
        verify_decisions(ws, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="empty_artifact",
    )

    bad_utf8 = tmp_path / "bad_utf8.json"
    bad_utf8.write_bytes(b"\xff\xfe{}")
    _assert_blocked_contract(
        verify_decisions(bad_utf8, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="invalid_utf8",
    )

    bom = tmp_path / "bom.json"
    bom.write_bytes(b"\xef\xbb\xbf{}")
    _assert_blocked_contract(
        verify_decisions(bom, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="malformed_json",
    )

    malformed = tmp_path / "malformed.json"
    malformed.write_text("{bad", encoding="utf-8")
    _assert_blocked_contract(
        verify_decisions(malformed, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="malformed_json",
    )

    nan_art = tmp_path / "nan.json"
    nan_art.write_text('{"x": NaN}', encoding="utf-8")
    _assert_blocked_contract(
        verify_decisions(nan_art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="malformed_json",
    )

    # Deep JSON nesting: parses on Python 3.15 iterative _json (fails schema) or hits RecursionError on older Pythons
    deep = "[" * 1500 + "1" + "]" * 1500
    deep_art = tmp_path / "deep.json"
    deep_art.write_text(deep, encoding="utf-8")
    _assert_blocked_contract(
        verify_decisions(deep_art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
    )

    orig_loads = json.loads

    def _boom_recursion(*args, **kwargs):
        raise RecursionError("max recursion depth exceeded")

    monkeypatch.setattr(json, "loads", _boom_recursion)
    _assert_blocked_contract(
        verify_decisions(malformed, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="json_nesting_too_deep",
    )
    monkeypatch.setattr(json, "loads", orig_loads)

    # Over-limit artifact
    monkeypatch.setattr(dec_mod, "MAX_ARTIFACT_BYTES", 64)
    big_art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha), "big.json")
    _assert_blocked_contract(
        verify_decisions(big_art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="artifact_too_large",
    )
    monkeypatch.undo()

    # Missing, blank, or NUL matrix/metadata paths after valid header & study
    valid_art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha), "valid.json")
    for bad_m in (None, "   ", "bad\x00m.tsv"):
        _assert_blocked_contract(
            verify_decisions(valid_art, matrix_path=bad_m, metadata_path=md_path, declared_study="GSE0001"),
            expected_reason="missing_input_path",
        )
    for bad_md in (None, "", "bad\x00md.tsv"):
        _assert_blocked_contract(
            verify_decisions(valid_art, matrix_path=m_path, metadata_path=bad_md, declared_study="GSE0001"),
            expected_reason="missing_input_path",
        )
    _assert_blocked_contract(
        verify_decisions(valid_art, matrix_path=tmp_path / "missing_m.tsv", metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="input_file_read_error",
    )
    _assert_blocked_contract(
        verify_decisions(valid_art, matrix_path=m_path, metadata_path=tmp_path / "missing_md.tsv", declared_study="GSE0001"),
        expected_reason="input_file_read_error",
    )

    # Multi-chunk valid read boundary (artifact > 64 KiB _CHUNK_SIZE, exact at MAX_ARTIFACT_BYTES)
    multi_chunk_payload = _valid_payload(
        m_sha,
        md_sha,
        orientation_override={
            "decision_id": "dec_study1.orient_1",
            "orientation": "as_is",
            "rationale": "x" * 70_000,
        },
    )
    multi_art = _write_artifact(tmp_path, multi_chunk_payload, "multi_chunk.json")
    multi_bytes = multi_art.read_bytes()
    assert len(multi_bytes) > 65_536
    ok_multi = verify_decisions(multi_art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    assert ok_multi.decisions is not None and ok_multi.records[0].outcome is Outcome.PASS

    monkeypatch.setattr(dec_mod, "MAX_ARTIFACT_BYTES", len(multi_bytes))
    assert (
        verify_decisions(multi_art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001").decisions
        is not None
    )
    monkeypatch.setattr(dec_mod, "MAX_ARTIFACT_BYTES", len(multi_bytes) - 1)
    _assert_blocked_contract(
        verify_decisions(multi_art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="artifact_too_large",
    )
    monkeypatch.undo()


def test_G04_N_permission_errors_on_inputs(tmp_path, monkeypatch):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    valid_art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha))

    orig_sha = dec_mod.sha256_file

    def _deny_metadata(p):
        if Path(p) == md_path:
            raise PermissionError("metadata denied")
        return orig_sha(p)

    monkeypatch.setattr(dec_mod, "sha256_file", _deny_metadata)
    rec = _assert_blocked_contract(
        verify_decisions(valid_art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="input_file_read_error",
    )
    assert rec.evidence["failed_input"] == "metadata"
    monkeypatch.undo()

    # OS read error opening artifact itself
    import builtins
    orig_open = builtins.open

    def _deny_art(file, mode="r", *args, **kwargs):
        if Path(file) == valid_art:
            raise PermissionError("artifact denied")
        return orig_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _deny_art)
    _assert_blocked_contract(
        verify_decisions(valid_art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"),
        expected_reason="artifact_read_error",
    )


def test_G04_E_programming_errors_not_swallowed(tmp_path, monkeypatch):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    valid_art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha))

    with pytest.raises(TypeError):
        verify_decisions(123, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        verify_decisions(True, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        verify_decisions(valid_art, matrix_path=123, metadata_path=md_path, declared_study="GSE0001")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        verify_decisions(valid_art, matrix_path=m_path, metadata_path=123, declared_study="GSE0001")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        verify_decisions(valid_art, matrix_path=m_path, metadata_path=md_path, declared_study=True)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        verify_decisions(valid_art, matrix_path=m_path, metadata_path=md_path, declared_study=123)  # type: ignore[arg-type]

    class _BytesPath:
        def __fspath__(self):
            return b"raw_bytes_path"

    with pytest.raises(TypeError):
        verify_decisions(_BytesPath(), matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")  # type: ignore[arg-type]

    monkeypatch.setattr(dec_mod, "sha256_file", lambda p: (_ for _ in ()).throw(RuntimeError("bug")))
    with pytest.raises(RuntimeError, match="bug"):
        verify_decisions(valid_art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")


def test_G04_E_rule_version_sourced_from_helper(tmp_path, monkeypatch):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha))
    monkeypatch.setattr(rule_versions, "rule_version", lambda rid: f"stub-{rid}")
    ok = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    assert ok.records[0].rule_version == "stub-G-04"
    bad = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="OTHER")
    assert bad.records[0].rule_version == "stub-G-04"


def test_G04_P_verified_not_applied_evidence_semantics(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    art = _write_artifact(tmp_path, _valid_payload(m_sha, md_sha))

    ok = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001")
    assert ok.decisions is not None
    assert len(ok.records) == 1
    assert ok.records[0].outcome is Outcome.PASS
    assert ok.records[0].check_id == DECISION_CHECK_ID
    assert ok.records[0].evidence["decisions_verified"] is True
    assert ok.records[0].evidence["decisions_applied"] is False

    bad = verify_decisions(art, matrix_path=m_path, metadata_path=md_path, declared_study="OTHER_STUDY")
    rec = _assert_blocked_contract(bad, expected_reason="declared_study_mismatch")
    assert rec.evidence["decisions_verified"] is False
    assert rec.evidence["decisions_applied"] is False


def test_G04_E_repeated_source_column_different_target_fields_allowed(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)
    payload = _valid_payload(
        m_sha,
        md_sha,
        metadata_projections=[
            {
                "decision_id": "dec_study1.proj_cond",
                "target_field": "condition",
                "source_column": "!Sample_source_name_ch1",
                "mode": "value_map",
                "value_map": {"lung tumor": "tumor", "lung normal": "normal"},
            },
            {
                "decision_id": "dec_study1.proj_tissue",
                "target_field": "tissue",
                "source_column": "!Sample_source_name_ch1",
                "mode": "value_map",
                "value_map": {"lung tumor": "lung", "lung normal": "lung"},
            },
        ],
    )
    res = verify_decisions(
        _write_artifact(tmp_path, payload, "shared_source_col.json"),
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE0001",
    )
    assert res.decisions is not None
    assert len(res.records) == 1
    assert res.records[0].outcome is Outcome.PASS
    assert res.records[0].evidence["decisions_verified"] is True
    assert res.records[0].evidence["decisions_applied"] is False
    assert len(res.decisions.metadata_projections) == 2
    cond_p, tissue_p = res.decisions.metadata_projections
    assert cond_p.target_field == "condition"
    assert tissue_p.target_field == "tissue"
    assert cond_p.source_column == tissue_p.source_column == "!Sample_source_name_ch1"


def test_G04_N_deep_json_nesting_real_parser(tmp_path):
    m_path, md_path, m_sha, md_sha = _write_inputs(tmp_path)

    # Bounded deep JSON artifacts (< 200 KiB, well under 10 MiB MAX_ARTIFACT_BYTES)
    # that genuinely hit CPython's json.loads RecursionError without monkeypatching.
    deep_obj = tmp_path / "deep_object_real.json"
    deep_obj.write_text('{"a":' * 30_000 + "1" + "}" * 30_000, encoding="utf-8")
    assert deep_obj.stat().st_size == 180_001 < dec_mod.MAX_ARTIFACT_BYTES
    res_obj = verify_decisions(
        deep_obj,
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE0001",
    )
    rec_obj = _assert_blocked_contract(
        res_obj,
        expected_reason="json_nesting_too_deep",
        expected_scope=str(deep_obj),
    )
    assert rec_obj.evidence["decisions_verified"] is False
    assert rec_obj.evidence["decisions_applied"] is False

    deep_arr = tmp_path / "deep_array_real.json"
    deep_arr.write_text("[" * 30_000 + "1" + "]" * 30_000, encoding="utf-8")
    assert deep_arr.stat().st_size == 60_001 < dec_mod.MAX_ARTIFACT_BYTES
    res_arr = verify_decisions(
        deep_arr,
        matrix_path=m_path,
        metadata_path=md_path,
        declared_study="GSE0001",
    )
    rec_arr = _assert_blocked_contract(
        res_arr,
        expected_reason="json_nesting_too_deep",
        expected_scope=str(deep_arr),
    )
    assert rec_arr.evidence["decisions_verified"] is False
    assert rec_arr.evidence["decisions_applied"] is False


def _mint_verified_override(
    tmp_path: Path,
    tag: str,
    *,
    orientation: str = "transpose",
    rationale: str = "approved",
) -> VerifiedOrientationOverride:
    sub = tmp_path / tag
    sub.mkdir()
    m_path, md_path, m_sha, md_sha = _write_inputs(sub)
    payload = {
        "schema_version": "1.0",
        "decision_id": f"dec_{tag}",
        "status": "approved",
        "approved_by": "owner",
        "approved_at": "2026-11-29T12:30:45Z",
        "study": "GSE0001",
        "inputs": {"matrix_sha256": m_sha, "metadata_sha256": md_sha},
        "orientation_override": {
            "decision_id": f"dec_{tag}.orient_1",
            "orientation": orientation,
            "rationale": rationale,
        },
    }
    art = _write_artifact(sub, payload, "decisions.json")
    res = verify_decisions(
        art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"
    )
    assert res.decisions is not None and res.decisions.orientation_override is not None
    return res.decisions.orientation_override


def test_G04_E_verified_orientation_override_registry_lifecycle_and_transforms(tmp_path):
    # Minted via verify_decisions() -> _validate_override()
    ov = _mint_verified_override(tmp_path, "reg", orientation="transpose", rationale="square panel")
    assert is_verified_orientation_override(ov) is True
    assert id(ov) in _VERIFIED_OVERRIDE_REFS

    # Public constructor, equality, hashing, and frozen immutability stay unchanged,
    # while manual construction is rejected by the provenance guard.
    forged = VerifiedOrientationOverride(ov.decision_id, ov.orientation, ov.rationale)
    assert forged == ov
    assert hash(forged) == hash(ov)
    with pytest.raises(FrozenInstanceError):
        forged.orientation = "as_is"  # type: ignore[misc]
    assert is_verified_orientation_override(forged) is False

    class _SubVerifiedOverride(VerifiedOrientationOverride):
        pass

    shallow = copy.copy(ov)
    deep = copy.deepcopy(ov)
    replaced = dataclasses.replace(ov, orientation=ov.orientation)
    unpickled = pickle.loads(pickle.dumps(ov))
    sub = _SubVerifiedOverride(ov.decision_id, ov.orientation, ov.rationale)

    for equal_clone in (shallow, deep, replaced, unpickled):
        assert equal_clone is not ov
        assert equal_clone == ov
    assert isinstance(sub, VerifiedOrientationOverride)
    for bad in (
        forged,
        shallow,
        deep,
        replaced,
        unpickled,
        sub,
        {"decision_id": ov.decision_id, "orientation": "transpose", "rationale": "x"},
        "transpose",
        None,
    ):
        assert is_verified_orientation_override(bad) is False

    # Identity-safe cleanup: stale ref callback or cleanup call must not remove a newer
    # entry occupying the same id() slot.
    ov_old = _mint_verified_override(tmp_path, "old", orientation="as_is")
    ov_new = _mint_verified_override(tmp_path, "new", orientation="transpose")
    oid_old = id(ov_old)
    old_ref = _VERIFIED_OVERRIDE_REFS[oid_old]
    new_ref = _VERIFIED_OVERRIDE_REFS[id(ov_new)]
    try:
        _VERIFIED_OVERRIDE_REFS[oid_old] = new_ref
        _cleanup_verified_override(old_ref, oid_old)
        assert _VERIFIED_OVERRIDE_REFS.get(oid_old) is new_ref
        del ov_old
        gc.collect()
        assert _VERIFIED_OVERRIDE_REFS.get(oid_old) is new_ref
        assert is_verified_orientation_override(ov_new) is True
    finally:
        if _VERIFIED_OVERRIDE_REFS.get(oid_old) is new_ref:
            _VERIFIED_OVERRIDE_REFS.pop(oid_old, None)

    # GC cleanup: dropping sole reference removes registry entry deterministically.
    ov_gc = _mint_verified_override(tmp_path, "gc", orientation="as_is")
    oid_gc = id(ov_gc)
    assert oid_gc in _VERIFIED_OVERRIDE_REFS
    del ov_gc
    gc.collect()
    assert oid_gc not in _VERIFIED_OVERRIDE_REFS


def _mint_verified_projections(
    tmp_path: Path,
    tag: str,
    projections_payload: list[dict] | None = None,
) -> tuple[VerifiedProjection, ...]:
    sub = tmp_path / f"proj_{tag}"
    sub.mkdir()
    m_path, md_path, m_sha, md_sha = _write_inputs(sub)
    if projections_payload is None:
        projections_payload = [
            {
                "decision_id": f"dec_{tag}.proj_cond",
                "target_field": "condition",
                "source_column": "raw_cond",
                "mode": "value_map",
                "value_map": {"control": "ctrl", "treated": "case"},
            }
        ]
    payload = {
        "schema_version": "1.0",
        "decision_id": f"dec_{tag}",
        "status": "approved",
        "approved_by": "owner",
        "approved_at": "2026-11-29T12:30:45Z",
        "study": "GSE0001",
        "inputs": {"matrix_sha256": m_sha, "metadata_sha256": md_sha},
        "metadata_projections": projections_payload,
    }
    art = _write_artifact(sub, payload, "decisions.json")
    res = verify_decisions(
        art, matrix_path=m_path, metadata_path=md_path, declared_study="GSE0001"
    )
    assert res.decisions is not None and res.decisions.metadata_projections
    return res.decisions.metadata_projections


def test_G04_E_verified_projection_registry_lifecycle_and_transforms(tmp_path):
    # Minted via verify_decisions() -> _validate_projections()
    projs = _mint_verified_projections(tmp_path, "reg")
    p = projs[0]
    assert is_verified_projection(p) is True
    assert id(p) in _VERIFIED_PROJECTION_REFS

    # Public constructor, equality, hashing, and frozen immutability stay unchanged,
    # while manual construction is rejected by the provenance guard.
    forged = VerifiedProjection(
        p.decision_id, p.target_field, p.source_column, p.mode, p.value_map
    )
    assert forged == p
    assert hash(forged) == hash(p)
    with pytest.raises(FrozenInstanceError):
        forged.target_field = "tissue"  # type: ignore[misc]
    assert is_verified_projection(forged) is False

    class _SubVerifiedProjection(VerifiedProjection):
        pass

    shallow = copy.copy(p)
    deep = copy.deepcopy(p)
    replaced = dataclasses.replace(p, target_field=p.target_field)
    unpickled = pickle.loads(pickle.dumps(p))
    sub = _SubVerifiedProjection(
        p.decision_id, p.target_field, p.source_column, p.mode, p.value_map
    )

    for equal_clone in (shallow, deep, replaced, unpickled):
        assert equal_clone is not p
        assert equal_clone == p
    assert isinstance(sub, VerifiedProjection)
    for bad in (
        forged,
        shallow,
        deep,
        replaced,
        unpickled,
        sub,
        {
            "decision_id": p.decision_id,
            "target_field": "condition",
            "source_column": "raw_cond",
            "mode": "whole_column",
        },
        "condition",
        None,
    ):
        assert is_verified_projection(bad) is False

    # Partial list failure must not leak a registered projection from entry 0.
    bad_dir = tmp_path / "partial_bad"
    bad_dir.mkdir()
    m_p, md_p, m_s, md_s = _write_inputs(bad_dir)
    before_keys = set(_VERIFIED_PROJECTION_REFS)
    bad_art = _write_artifact(
        bad_dir,
        {
            "schema_version": "1.0",
            "decision_id": "dec_partial",
            "status": "approved",
            "approved_by": "owner",
            "approved_at": "2026-11-29T12:30:45Z",
            "study": "GSE0001",
            "inputs": {"matrix_sha256": m_s, "metadata_sha256": md_s},
            "metadata_projections": [
                {
                    "decision_id": "dec_partial.ok",
                    "target_field": "condition",
                    "source_column": "c1",
                    "mode": "whole_column",
                },
                {
                    "decision_id": "dec_partial.bad",
                    "target_field": "condition",  # duplicate target_field fails validation
                    "source_column": "c2",
                    "mode": "whole_column",
                },
            ],
        },
        "bad_proj.json",
    )
    bad_res = verify_decisions(
        bad_art, matrix_path=m_p, metadata_path=md_p, declared_study="GSE0001"
    )
    assert bad_res.decisions is None and bad_res.records[0].outcome is Outcome.BLOCKED
    gc.collect()
    assert set(_VERIFIED_PROJECTION_REFS) == before_keys

    # Identity-safe cleanup: stale ref callback or cleanup call must not remove a newer
    # entry occupying the same id() slot.
    p_old = _mint_verified_projections(tmp_path, "old")[0]
    p_new = _mint_verified_projections(tmp_path, "new")[0]
    oid_old = id(p_old)
    old_ref = _VERIFIED_PROJECTION_REFS[oid_old]
    new_ref = _VERIFIED_PROJECTION_REFS[id(p_new)]
    try:
        _VERIFIED_PROJECTION_REFS[oid_old] = new_ref
        _cleanup_verified_projection(old_ref, oid_old)
        assert _VERIFIED_PROJECTION_REFS.get(oid_old) is new_ref
        del p_old
        gc.collect()
        assert _VERIFIED_PROJECTION_REFS.get(oid_old) is new_ref
        assert is_verified_projection(p_new) is True
    finally:
        if _VERIFIED_PROJECTION_REFS.get(oid_old) is new_ref:
            _VERIFIED_PROJECTION_REFS.pop(oid_old, None)

    # GC cleanup: dropping sole reference removes registry entry deterministically.
    p_gc = _mint_verified_projections(tmp_path, "gc")[0]
    oid_gc = id(p_gc)
    assert oid_gc in _VERIFIED_PROJECTION_REFS
    del p_gc
    gc.collect()
    assert oid_gc not in _VERIFIED_PROJECTION_REFS
