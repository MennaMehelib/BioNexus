"""Synthetic verification for persistent, study-scoped N-02 activation."""

import hashlib
import json

import pandas as pd
import pytest

from bionexus.genes import (
    activate_gene_mapping,
    bind_study_scoped_n02_activation,
    bind_verified_gene_mapping_activation,
    is_verified_gene_mapping_activation,
    is_verified_gene_mapping_result,
    GeneMappingResult,
    map_feature_ids,
)
from bionexus.integration import n02_mapping_scope_matches_source
from bionexus.compatibility import StudyCompatibilityEvidence, assess_pair
from bionexus.metadata import match_samples
from bionexus.metadata_assessment import assess_metadata_stages
from bionexus.records import Outcome
from bionexus.genes import intersect_without_zero_fill
from bionexus.rules import RuleRegistry, RuleStatus
from bionexus.study_activation import (
    StudyActivationError,
    create_n02_activation_record,
    revoke_n02_activation,
    verify_n02_activation_record,
)


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _artifact_fixture(tmp_path, study_key, *, matrix_name=None):
    study = {"A3": "GSE54456", "A6": "GSE67785"}[study_key]
    study_dir = tmp_path / study_key
    study_dir.mkdir()
    matrix = study_dir / (matrix_name or ("A6_FPKM_matrix.tsv" if study_key == "A6"
                                           else "A3_RPKM_matrix.tsv"))
    metadata = study_dir / "metadata.tsv"
    annotation = study_dir / "primary_reference_table.tsv"
    test_report = study_dir / "tests.json"
    matrix.write_text("gene\tsample\nGENE1\t1\n", encoding="utf-8")
    metadata.write_text("sample_id\nsample\n", encoding="utf-8")
    annotation.write_text("gene_id\tgene_name\nENSG000001\tGENE1\n", encoding="utf-8")
    test_report.write_text(
        json.dumps({"command": "synthetic N-02 tests", "passed": 2, "failed": 0, "skipped": 0}),
        encoding="utf-8",
    )
    a3_matrix = matrix if study_key == "A3" else study_dir / "A3_matrix.tsv"
    a6_matrix = matrix if study_key == "A6" else study_dir / "A6_FPKM.tsv"
    for path, label in ((a3_matrix, "A3"), (a6_matrix, "A6")):
        if path != matrix:
            path.write_text(f"{label} synthetic expression input\n", encoding="utf-8")
    a3_report = study_dir / "A3_mapping_report.json"
    a6_report = study_dir / "A6_mapping_report.json"
    a3_report.write_text("synthetic A3 mapping evidence\n", encoding="utf-8")
    a6_report.write_text("synthetic A6 FPKM mapping evidence\n", encoding="utf-8")
    source_files = {
        "A3_matrix_sha256": a3_matrix,
        "A6_matrix_sha256": a6_matrix,
        "A3_mapping_report_sha256": a3_report,
        "A6_mapping_report_sha256": a6_report,
    }
    source_evidence = {key: _sha(path) for key, path in source_files.items()}
    activation_evidence = {
        "source_data_evidence": source_evidence,
        "evidence_files": [
            {"source_key": key, "path": str(path), "sha256": source_evidence[key]}
            for key, path in source_files.items()
        ],
    }
    artifact = study_dir / "decisions.json"
    artifact.write_text(json.dumps({
        "schema_version": "1.0",
        "decision_id": f"OWNER-{study_key}-N02-TEST",
        "status": "approved",
        "approved_by": "synthetic test owner",
        "approved_at": "2026-12-05T00:00:00Z",
        "study": study,
        "inputs": {"matrix_sha256": _sha(matrix), "metadata_sha256": _sha(metadata)},
        "rule_activations": [{
            "decision_id": f"OWNER-{study_key}-N02-TEST.activation-v1",
            "rule_id": "N-02",
            "rule_version": "0.1",
            "parameters": {
                "annotation_release": "synthetic-pinned-release",
                "annotation_sha256": _sha(annotation),
                "namespace": "symbol",
            },
            "test_report": {"path": str(test_report), "sha256": _sha(test_report)},
            "evidence": activation_evidence,
        }],
    }, sort_keys=True), encoding="utf-8")
    return {
        "study_key": study_key, "study": study, "matrix": matrix, "metadata": metadata,
        "annotation": annotation, "test_report": test_report, "artifact": artifact,
        "source_evidence": source_evidence, "evidence": a3_report,
    }


def _create(tmp_path, study_key="A3", *, matrix_name=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    bundle = _artifact_fixture(tmp_path, study_key, matrix_name=matrix_name)
    record_path = tmp_path / f"{study_key}.activation.json"
    revocation_path = tmp_path / f"{study_key}.revocation.json"
    record = create_n02_activation_record(
        record_path,
        decision_artifact_path=bundle["artifact"],
        matrix_path=bundle["matrix"],
        metadata_path=bundle["metadata"],
        annotation_path=bundle["annotation"],
        study_key=study_key,
        revocation_record_path=revocation_path,
        owner_approval_reference=f"OWNER-{study_key}-N02-TEST",
    )
    bundle.update(record_path=record_path, revocation_path=revocation_path, record=record)
    return bundle


def test_n02_default_registry_remains_gated():
    registry = RuleRegistry()
    assert registry.status("N-02") is RuleStatus.ACCEPT_GATED
    assert not registry.is_enabled("N-02")
    assert registry.status("N-01") is RuleStatus.ACCEPT_GATED
    assert registry.status("N-03") is RuleStatus.ACCEPT_GATED


@pytest.mark.parametrize("study_key", ["A3", "A6"])
def test_n02_activation_record_binds_and_reverifies_one_study(tmp_path, study_key):
    bundle = _create(tmp_path, study_key)
    verified = verify_n02_activation_record(
        bundle["record_path"], revocation_record_path=bundle["revocation_path"],
        expected_study=bundle["study"], expected_study_key=study_key,
    )
    assert verified["study"] == bundle["study"]
    assert verified["study_key"] == study_key
    assert verified["matrix_sha256"] == _sha(bundle["matrix"])
    assert verified["metadata_sha256"] == _sha(bundle["metadata"])
    assert verified["annotation_sha256"] == _sha(bundle["annotation"])


def test_n02_a3_and_a6_records_cannot_be_substituted(tmp_path):
    a3 = _create(tmp_path, "A3")
    a6 = _create(tmp_path, "A6")
    with pytest.raises(StudyActivationError, match="different study"):
        verify_n02_activation_record(a3["record_path"], expected_study="GSE67785")
    with pytest.raises(StudyActivationError, match="different study key"):
        verify_n02_activation_record(a6["record_path"], expected_study_key="A3")
    proposal = activate_gene_mapping(
        annotation_release=a3["record"]["annotation_identity"],
        annotation_sha256=a3["record"]["annotation_sha256"],
        test_evidence={"command": "synthetic", "passed": 1, "failed": 0, "skipped": 0},
        source_data_evidence=a3["source_evidence"],
    )
    from bionexus.decisions import verify_decisions
    decision = verify_decisions(
        a3["artifact"], matrix_path=a3["matrix"], metadata_path=a3["metadata"],
        declared_study="GSE54456",
    ).decisions.rule_activations[0]
    bound = bind_study_scoped_n02_activation(
        proposal, decision, activation_record_path=a3["record_path"],
        revocation_record_path=a3["revocation_path"], study="GSE54456", study_key="A3",
    )
    assert is_verified_gene_mapping_activation(
        bound, study="GSE54456", source_matrix_sha256=_sha(a3["matrix"])
    )
    assert not is_verified_gene_mapping_activation(
        bound, study="GSE67785", source_matrix_sha256=_sha(a3["matrix"])
    )
    with pytest.raises(ValueError, match="study key does not match"):
        bind_study_scoped_n02_activation(
            proposal, decision, activation_record_path=a3["record_path"],
            revocation_record_path=a3["revocation_path"],
            study="GSE54456", study_key="A6",
        )


@pytest.mark.parametrize("study_key", ["A3", "A6"])
def test_scoped_n02_mapping_result_round_trip_and_invalidation(tmp_path, study_key):
    bundle = _create(tmp_path, study_key)
    from bionexus.decisions import verify_decisions
    decision = verify_decisions(
        bundle["artifact"], matrix_path=bundle["matrix"], metadata_path=bundle["metadata"],
        declared_study=bundle["study"],
    ).decisions.rule_activations[0]
    proposal = activate_gene_mapping(
        annotation_release=bundle["record"]["annotation_identity"],
        annotation_sha256=_sha(bundle["annotation"]),
        test_evidence={"command": "synthetic", "passed": 1, "failed": 0, "skipped": 0},
        source_data_evidence=bundle["source_evidence"],
    )
    scoped = bind_study_scoped_n02_activation(
        proposal, decision, activation_record_path=bundle["record_path"],
        revocation_record_path=bundle["revocation_path"], study=study_key, study_key=study_key,
    )
    matrix_hash = _sha(bundle["matrix"])
    mapping = map_feature_ids(
        ["GENE1"], bundle["annotation"],
        annotation_release="synthetic-pinned-release",
        expected_sha256=_sha(bundle["annotation"]), namespace="symbol",
        activation=scoped, study=study_key, source_matrix_sha256=matrix_hash,
    )
    assert mapping.mapping == {"GENE1": "ENSG000001"}
    assert is_verified_gene_mapping_result(
        mapping, study=study_key, source_matrix_sha256=matrix_hash,
    )
    mapping.mapping["GENE1"] = "ENSG000009"
    assert not is_verified_gene_mapping_result(
        mapping, study=study_key, source_matrix_sha256=matrix_hash,
    )
    mapping.mapping["GENE1"] = "ENSG000001"
    assert is_verified_gene_mapping_result(
        mapping, study=study_key, source_matrix_sha256=matrix_hash,
    )
    revoke_n02_activation(
        bundle["record_path"], bundle["revocation_path"], reason="synthetic result invalidation",
    )
    assert not is_verified_gene_mapping_result(
        mapping, study=study_key, source_matrix_sha256=matrix_hash,
    )


def test_integration_scope_helper_accepts_a3_a6_and_rejects_substitution(tmp_path):
    for study_key in ("A3", "A6"):
        bundle = _create(tmp_path / study_key, study_key)
        from bionexus.decisions import verify_decisions
        decision = verify_decisions(
            bundle["artifact"], matrix_path=bundle["matrix"], metadata_path=bundle["metadata"],
            declared_study=bundle["study"],
        ).decisions.rule_activations[0]
        proposal = activate_gene_mapping(
            annotation_release=bundle["record"]["annotation_identity"],
            annotation_sha256=_sha(bundle["annotation"]),
            test_evidence={"command": "synthetic", "passed": 1, "failed": 0, "skipped": 0},
            source_data_evidence=bundle["source_evidence"],
        )
        scoped = bind_study_scoped_n02_activation(
            proposal, decision, activation_record_path=bundle["record_path"],
            revocation_record_path=bundle["revocation_path"], study=study_key, study_key=study_key,
        )
        matrix_hash = _sha(bundle["matrix"])
        mapping = map_feature_ids(
            ["GENE1"], bundle["annotation"],
            annotation_release="synthetic-pinned-release",
            expected_sha256=_sha(bundle["annotation"]), namespace="symbol",
            activation=scoped, study=study_key, source_matrix_sha256=matrix_hash,
        )
        assert n02_mapping_scope_matches_source(
            mapping, study=study_key, source_matrix_sha256=matrix_hash,
        )
        other_key = "A6" if study_key == "A3" else "A3"
        assert not n02_mapping_scope_matches_source(
            mapping, study=other_key, source_matrix_sha256=matrix_hash,
        )
        assert not n02_mapping_scope_matches_source(
            mapping, study=study_key, source_matrix_sha256="0" * 64,
        )


def test_n02_wrong_artifact_study_binding_is_rejected(tmp_path):
    a3 = _artifact_fixture(tmp_path, "A3")
    with pytest.raises(StudyActivationError, match="Decision Artifact failed"):
        create_n02_activation_record(
            tmp_path / "bad.json", decision_artifact_path=a3["artifact"],
            matrix_path=a3["matrix"], metadata_path=a3["metadata"],
            annotation_path=a3["annotation"], study_key="A6",
            revocation_record_path=tmp_path / "bad.revocation.json",
            owner_approval_reference="OWNER-A3-N02-TEST",
        )


@pytest.mark.parametrize("changed", ["matrix", "metadata", "annotation", "evidence"])
def test_n02_changed_bound_inputs_fail_closed(tmp_path, changed):
    bundle = _create(tmp_path)
    path = {
        "matrix": bundle["matrix"], "metadata": bundle["metadata"],
        "annotation": bundle["annotation"],
        "evidence": bundle["evidence"],
    }[changed]
    path.write_text(path.read_text(encoding="utf-8") + "changed\n", encoding="utf-8")
    with pytest.raises(StudyActivationError):
        verify_n02_activation_record(bundle["record_path"])


def test_n02_decision_artifact_changed_after_record_creation_fails_closed(tmp_path):
    bundle = _create(tmp_path)
    bundle["artifact"].write_text(
        bundle["artifact"].read_text(encoding="utf-8") + "\n",
        encoding="utf-8",
    )

    with pytest.raises(StudyActivationError, match="Decision Artifact changed after activation"):
        verify_n02_activation_record(
            bundle["record_path"],
            revocation_record_path=bundle["revocation_path"],
            expected_study=bundle["study"],
            expected_study_key=bundle["study_key"],
        )


def test_n02_test_report_changed_after_record_creation_fails_closed(tmp_path):
    bundle = _create(tmp_path)
    bundle["test_report"].write_text(
        bundle["test_report"].read_text(encoding="utf-8") + "\n",
        encoding="utf-8",
    )

    with pytest.raises(StudyActivationError, match="Decision Artifact failed study/input verification"):
        verify_n02_activation_record(
            bundle["record_path"],
            revocation_record_path=bundle["revocation_path"],
            expected_study=bundle["study"],
            expected_study_key=bundle["study_key"],
        )


def test_n02_missing_or_tampered_activation_record_fails_closed(tmp_path):
    with pytest.raises(StudyActivationError, match="unavailable or malformed"):
        verify_n02_activation_record(tmp_path / "missing.json")
    bundle = _create(tmp_path)
    payload = json.loads(bundle["record_path"].read_text(encoding="utf-8"))
    payload["study"] = "GSE67785"
    bundle["record_path"].write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(StudyActivationError, match="integrity digest"):
        verify_n02_activation_record(bundle["record_path"])


def test_n02_activation_record_is_create_once(tmp_path):
    bundle = _create(tmp_path)
    with pytest.raises(FileExistsError):
        create_n02_activation_record(
            bundle["record_path"], decision_artifact_path=bundle["artifact"],
            matrix_path=bundle["matrix"], metadata_path=bundle["metadata"],
            annotation_path=bundle["annotation"], study_key="A3",
            revocation_record_path=bundle["revocation_path"],
            owner_approval_reference="OWNER-A3-N02-TEST",
        )


def test_n02_a6_count_named_matrix_is_rejected(tmp_path):
    bundle = _artifact_fixture(tmp_path, "A6", matrix_name="A6_Count_matrix.tsv")
    with pytest.raises(StudyActivationError, match="FPKM matrix only"):
        create_n02_activation_record(
            tmp_path / "A6.activation.json",
            decision_artifact_path=bundle["artifact"], matrix_path=bundle["matrix"],
            metadata_path=bundle["metadata"], annotation_path=bundle["annotation"],
            study_key="A6", revocation_record_path=tmp_path / "A6.revocation.json",
            owner_approval_reference="OWNER-A6-N02-TEST",
        )


def test_n02_revocation_location_is_pinned_and_cannot_be_bypassed(tmp_path):
    bundle = _create(tmp_path)
    with pytest.raises(StudyActivationError, match="revocation path differs"):
        verify_n02_activation_record(
            bundle["record_path"], revocation_record_path=tmp_path / "alternate.revocation.json"
        )


def test_n02_revocation_is_append_only_and_tampered_revocation_fails_closed(tmp_path):
    bundle = _create(tmp_path)
    before = bundle["record_path"].read_bytes()
    revoke_n02_activation(
        bundle["record_path"], bundle["revocation_path"], reason="synthetic revocation",
    )
    assert bundle["record_path"].read_bytes() == before
    with pytest.raises(StudyActivationError, match="revoked"):
        verify_n02_activation_record(
            bundle["record_path"], revocation_record_path=bundle["revocation_path"]
        )
    with pytest.raises(StudyActivationError, match="revoked"):
        revoke_n02_activation(
            bundle["record_path"], bundle["revocation_path"], reason="double revoke",
        )
    revocation = json.loads(bundle["revocation_path"].read_text(encoding="utf-8"))
    revocation["reason"] = "tampered"
    bundle["revocation_path"].write_text(json.dumps(revocation), encoding="utf-8")
    with pytest.raises(StudyActivationError, match="integrity digest"):
        verify_n02_activation_record(
            bundle["record_path"], revocation_record_path=bundle["revocation_path"]
        )


def test_n02_dangling_revocation_symlink_fails_closed(tmp_path):
    bundle = _create(tmp_path)
    try:
        bundle["revocation_path"].symlink_to(tmp_path / "missing-revocation-target.json")
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation unavailable: {exc}")
    with pytest.raises(StudyActivationError, match="unavailable or malformed"):
        verify_n02_activation_record(bundle["record_path"])


def test_ungated_mapping_results_do_not_pass_compatibility_or_intersection(tmp_path):
    ungated = GeneMappingResult(
        mapping={"GENE1": "ENSG000001"}, unresolved={},
        annotation_path="synthetic.tsv", annotation_release="synthetic",
        annotation_sha256="a" * 64, namespace="symbol",
    )
    metadata = pd.DataFrame({"sample_id": ["s1"], "condition": ["NN"],
                             "tissue": ["skin"], "organism": ["human"]})

    def study(study_id):
        return StudyCompatibilityEvidence(
            study=study_id, organism="human", technology="rna-seq", level="gene",
            metadata_assessment=assess_metadata_stages(metadata),
            sample_match=match_samples(["s1"], ["s1"], study=study_id),
            gene_mapping=ungated, feature_ids=("GENE1",), t02_activation=None,
            t03_activation=None, quantifier_family="synthetic",
            source_matrix_sha256="b" * 64,
        )

    assessed = assess_pair(study("GSE54456"), study("GSE67785"))
    record = next(item for item in assessed.records if item.check_id == "J-01.gene_mapping")
    assert record.outcome is Outcome.NOT_ASSESSABLE
    frame = pd.DataFrame([[1]], index=["GENE1"], columns=["s1"])
    with pytest.raises(ValueError, match="verified N-01/N-02 activation"):
        intersect_without_zero_fill(
            {"GSE54456": frame, "GSE67785": frame},
            {"GSE54456": ungated, "GSE67785": ungated},
        )


def test_n02_unscoped_binder_handle_cannot_be_used_or_substituted(tmp_path):
    bundle = _artifact_fixture(tmp_path, "A3")
    from bionexus.decisions import verify_decisions
    decision = verify_decisions(
        bundle["artifact"], matrix_path=bundle["matrix"], metadata_path=bundle["metadata"],
        declared_study="GSE54456",
    ).decisions.rule_activations[0]
    proposal = activate_gene_mapping(
        annotation_release="synthetic-pinned-release",
        annotation_sha256=_sha(bundle["annotation"]),
        test_evidence={"command": "synthetic", "passed": 1, "failed": 0, "skipped": 0},
        source_data_evidence=bundle["source_evidence"],
    )
    unscoped = bind_verified_gene_mapping_activation(proposal, decision)
    assert not is_verified_gene_mapping_activation(
        unscoped, study="GSE54456", source_matrix_sha256=_sha(bundle["matrix"])
    )
    with pytest.raises(ValueError, match="activation does not match"):
        map_feature_ids(
            ["GENE1"], bundle["annotation"], annotation_release="synthetic-pinned-release",
            expected_sha256=_sha(bundle["annotation"]), namespace="symbol",
            activation=unscoped, study="GSE54456",
            source_matrix_sha256=_sha(bundle["matrix"]),
        )
    scoped_record = _create(tmp_path / "scoped")
    scoped_decision = verify_decisions(
        scoped_record["artifact"], matrix_path=scoped_record["matrix"],
        metadata_path=scoped_record["metadata"], declared_study="GSE54456",
    ).decisions.rule_activations[0]
    scoped_proposal = activate_gene_mapping(
        annotation_release="synthetic-pinned-release",
        annotation_sha256=_sha(scoped_record["annotation"]),
        test_evidence={"command": "synthetic", "passed": 1, "failed": 0, "skipped": 0},
        source_data_evidence=scoped_record["source_evidence"],
    )
    scoped = bind_study_scoped_n02_activation(
        scoped_proposal, scoped_decision,
        activation_record_path=scoped_record["record_path"],
        revocation_record_path=scoped_record["revocation_path"],
        study="GSE54456", study_key="A3",
    )
    with pytest.raises(ValueError, match="activation does not match"):
        map_feature_ids(
            ["GENE1"], scoped_record["annotation"],
            annotation_release="synthetic-pinned-release",
            expected_sha256=_sha(scoped_record["annotation"]), namespace="symbol",
            activation=scoped, study="GSE67785",
            source_matrix_sha256=_sha(scoped_record["matrix"]),
        )
    substituted_result = GeneMappingResult(
        mapping={"GENE1": "ENSG000001"}, unresolved={},
        annotation_path=str(scoped_record["annotation"]),
        annotation_release="synthetic-pinned-release",
        annotation_sha256=_sha(scoped_record["annotation"]), namespace="symbol",
        activation=scoped, source_study="GSE67785",
        source_matrix_sha256=_sha(scoped_record["matrix"]),
    )
    assert not is_verified_gene_mapping_result(
        substituted_result, study="GSE67785",
        source_matrix_sha256=_sha(scoped_record["matrix"]),
    )
