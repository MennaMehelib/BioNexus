"""Owner-decision verification gates for transformation activation."""

import hashlib
import json

import pandas as pd
import pytest

from bionexus.decisions import verify_decisions
from bionexus.transforms import (
    ActivationRecord, activate_t02, bind_verified_activation,
    rpkm_fpkm_to_tpm,
)
from bionexus.workflow import write_transformation_outputs
from bionexus.provenance import ProvenanceLog


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _artifact(tmp_path, rule, *, evidence=None, parameters=None, report_hash=None):
    matrix = tmp_path / "matrix.tsv"
    metadata = tmp_path / "metadata.tsv"
    report = tmp_path / "test-report.json"
    matrix.write_text("gene_id\ts1\ng1\t1\n", encoding="utf-8")
    metadata.write_text("sample_id\ns1\n", encoding="utf-8")
    report.write_text('{"command":"synthetic fixture", "passed": 1, "failed": 0, "skipped": 0}\n', encoding="utf-8")
    rule_version = "0.1"
    if rule == "T-02":
        parameters = parameters or {"output_representation": "TPM",
                                    "universe_policy": "uploaded_study_feature_universe"}
        evidence = evidence or {"set_b_disposition": "owner_approved_exception_documented"}
    item = {
        "decision_id": f"{rule}-activation",
        "rule_id": rule,
        "rule_version": rule_version,
        "parameters": parameters or {"base": 2, "offset": 1.0,
                                     "offset_source": "Owner-approved c=1 convention"},
        "test_report": {"path": str(report), "sha256": report_hash or _sha(report)},
        "evidence": evidence or {},
    }
    artifact_path = tmp_path / "decisions.json"
    artifact_path.write_text(json.dumps({
        "schema_version": "1.0", "decision_id": "OWNER-DEC-1",
        "status": "approved", "approved_by": "fixture owner",
        "approved_at": "2026-12-04T00:00:00Z", "study": "FIXTURE",
        "inputs": {"matrix_sha256": _sha(matrix), "metadata_sha256": _sha(metadata)},
        "rule_activations": [item],
    }), encoding="utf-8")
    result = verify_decisions(artifact_path, matrix_path=matrix,
                              metadata_path=metadata, declared_study="FIXTURE")
    return matrix, result


def test_direct_active_record_cannot_bypass_verified_decision(tmp_path):
    raw = pd.DataFrame([[1.0]], index=["g1"], columns=["s1"])
    forged = ActivationRecord("T-02", "0.1", "owner", {
        "output_representation": "TPM",
        "universe_policy": "uploaded_study_feature_universe",
    }, {"synthetic_test_results": {"passed": 1},
        "set_b_exception": "claimed"}, active=True)
    with pytest.raises(ValueError, match="active T-02 Activation Record"):
        rpkm_fpkm_to_tpm(raw, representation="RPKM", quantifier_family="fixture",
                         universe_status="unknown", activation=forged)


def test_factory_proposal_is_inactive_and_verified_artifact_is_required(tmp_path):
    proposal = activate_t02(
        test_evidence={"command": "fixture", "passed": 1, "failed": 0, "skipped": 0},
        set_b_exception="Owner-approved exception recorded",
    )
    assert proposal.active is False
    matrix, decision_result = _artifact(tmp_path, "T-02")
    assert decision_result.decisions is not None
    verified = bind_verified_activation(
        proposal, decision_result.decisions.rule_activations[0]
    )
    raw = pd.DataFrame([[1.0]], index=["g1"], columns=["s1"])
    result = rpkm_fpkm_to_tpm(
        raw, representation="RPKM", quantifier_family="fixture",
        universe_status="unknown", activation=verified,
    )
    prov = ProvenanceLog()
    out_matrix, out_record = write_transformation_outputs(
        result, matrix_path=tmp_path / "out.tsv", activation_path=tmp_path / "activation.json",
        input_paths=[matrix], provenance=prov,
    )
    assert out_matrix.is_file() and out_record.is_file()


def test_verified_test_report_must_remain_unchanged_at_consumption(tmp_path):
    proposal = activate_t02(
        test_evidence={"command": "fixture", "passed": 1, "failed": 0, "skipped": 0},
        set_b_exception="Owner-approved exception recorded",
    )
    matrix, result = _artifact(tmp_path, "T-02")
    activation = bind_verified_activation(proposal, result.decisions.rule_activations[0])
    report = tmp_path / "test-report.json"
    report.write_text('{"command":"tampered","passed":1,"failed":0,"skipped":0}', encoding="utf-8")
    with pytest.raises(ValueError, match="active T-02 Activation Record"):
        rpkm_fpkm_to_tpm(
            pd.DataFrame([[1.0]], index=["g1"], columns=["s1"]),
            representation="RPKM", quantifier_family="fixture",
            universe_status="unknown", activation=activation,
        )


def test_activation_artifact_rejects_mismatched_test_report_hash(tmp_path):
    result = _artifact(tmp_path, "T-02", report_hash="0" * 64)
    assert result[1].decisions is None
    assert result[1].records[0].evidence["reason"] == "test_report_hash_mismatch"


def test_t03_artifact_requires_verified_set_b_and_e_offset_dispositions(tmp_path):
    missing = _artifact(tmp_path, "T-03", evidence={})
    assert missing[1].decisions is None
    assert any(r.evidence.get("reason") == "invalid_rule_activation_evidence"
               for r in missing[1].records)
    set_b = tmp_path / "set-b-disposition.txt"
    set_b.write_text("Explicit Set B disposition reviewed.", encoding="utf-8")
    offset_report = tmp_path / "offset-sensitivity.json"
    sensitivity = {
        "synthetic": {"offsets": {"1.0": {}, "10.0": {}}},
        "A3": {"matrix_sha256": "a" * 64, "sensitivity": {"offsets": {"1.0": {}}}},
        "A6": {"matrix_sha256": "b" * 64, "sensitivity": {"offsets": {"1.0": {}}}},
    }
    offset_report.write_text(json.dumps({"offset_sensitivity": sensitivity}), encoding="utf-8")
    valid_root = tmp_path / "valid"
    valid_root.mkdir()
    valid = _artifact(valid_root, "T-03", evidence={
        "set_b_disposition": {"status": "verified", "path": str(set_b),
                              "sha256": _sha(set_b)},
        "e_offset_disposition": {"status": "verified", "path": str(offset_report),
                                 "sha256": _sha(offset_report)},
    })
    assert valid[1].decisions is not None
    assert valid[1].decisions.rule_activations[0].rule_id == "T-03"
