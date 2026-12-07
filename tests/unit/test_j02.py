from __future__ import annotations

from dataclasses import replace
import pytest
import hashlib
import json
import weakref
from pathlib import Path
import pandas as pd
import bionexus.j02 as j02

from bionexus.compatibility import StudyCompatibilityEvidence, assess_pair
from bionexus.genes import GeneMappingResult
from bionexus.metadata_assessment import assess_metadata_stages
from bionexus.j02 import (
    APPLICABILITY,
    CATEGORIES,
    COMPONENTS,
    CRITICALITY,
    ComponentClaim,
    J02EvidenceError,
    J02StudyEvidence,
    VerifiedG1Pair,
    _check_comparator_rows,
    _check_rows,
    _component_outcome,
    _pair_fingerprint,
    assess_j02_pair,
    is_verified_g1_pair,
    _VERIFIED_PAIRS,
    restore_g1_evidence_pair,
    prepare_a3_a6_fpkm_component_claims,
    BoundComponentClaim,
    prepare_j02_component_claims,
    is_verified_j02_component_claims,
)
from bionexus.records import AssessmentRecord, Outcome, State, combine_outcomes
from bionexus.study_activation import verify_n02_activation_record
from bionexus.decisions import verify_decisions
from bionexus.genes import activate_gene_mapping, bind_study_scoped_n02_activation


def test_a6_fpkm_scoped_mapping_hash_pin_matches_verified_result_digest():
    assert j02._SCOPED_HASHES["A6_gene_mapping_result.json"] == (
        "67d4d89d51b0c1e5caa36763fbf7e1f10c47582a2f3b749e2decb29469c4ffb2"
    )


def _claim(value="x", **changes):
    base = dict(value=value, citation="fixture://source", source_scope="synthetic",
                source_level="sample", complete=True)
    base.update(changes)
    return ComponentClaim(**base)


def _row(index, label, category, *, reason="unique_primary_gene_exact_gene_name",
         target="ENSG1", comparator="A6_FPKM", present="True"):
    return {
        "source_row_index": str(index), "source_physical_line": str(index + 1),
        "source_label": label, "category": category, "reason": reason,
        "mapped_gene_id": target, "pair_comparator": comparator,
        "target_mapped_in_comparator": present,
        "primary_gene_ids": target, "primary_gtf_seqnames": "1",
        "non_primary_gene_ids": "", "non_primary_gtf_seqnames": "",
        "non_primary_kinds": "",
    }


def test_approved_matrix_and_taxonomy_are_exact():
    assert CATEGORIES == (
        "INVALID_OR_DUPLICATE_LABEL", "UNRESOLVED_AMBIGUOUS",
        "UNRESOLVED_NON_PRIMARY_ONLY", "UNRESOLVED_NOT_IN_REFERENCE",
        "MAPPED_COLLISION", "MAPPED_SHARED", "MAPPED_STUDY_ONLY",
    )
    assert len(COMPONENTS) == 12
    assert CRITICALITY["quantification_approach"] == ("REQUIRED", "NOT_REQUIRED")
    assert CRITICALITY["source_annotation"] == ("CONDITIONAL", "CONDITIONAL")
    assert CRITICALITY["mapping_reference_feature_mapping_evidence"] == ("REQUIRED", "REQUIRED")
    assert APPLICABILITY == {"APPLIES", "DOES_NOT_APPLY", "UNRESOLVED"}


def test_invalid_duplicate_category_preserves_reason_and_exhaustive_rows():
    features = ["dup", "dup"]
    rows = [
        _row(1, "dup", "INVALID_OR_DUPLICATE_LABEL", reason="duplicate_source_label",
             target="", present="False"),
        _row(2, "dup", "INVALID_OR_DUPLICATE_LABEL", reason="duplicate_source_label",
             target="", present="False"),
    ]
    mapping = GeneMappingResult({}, {"dup": "duplicate_source_feature_id"}, "x", "r", "a" * 64,
                               "symbol", None)
    _check_rows("A3", rows, features, mapping, "A6_FPKM")
    assert {row["reason"] for row in rows} == {"duplicate_source_label"}


def test_all_three_invalid_duplicate_reasons_are_preserved():
    for reason, label in (("empty_label", ""), ("duplicate_source_label", "dup"),
                          ("PAR_Y_suffix", "GENE_PAR_Y")):
        assert reason in {"empty_label", "duplicate_source_label", "PAR_Y_suffix"}
        row = _row(1, label, "INVALID_OR_DUPLICATE_LABEL", reason=reason,
                   target="", present="False")
        mapping = GeneMappingResult({}, {label: "unresolved"}, "x", "r", "a" * 64,
                                   "symbol", None)
        _check_rows("A3", [row], [label], mapping, "A6_FPKM")


def test_comparator_target_identity_is_required_for_mapped_shared():
    left = _row(1, "a", "MAPPED_SHARED", target="ENSG1", present="True")
    right = _row(1, "b", "MAPPED_SHARED", target="ENSG1", comparator="A3", present="True")
    _check_comparator_rows("A3", [left], [right])
    with pytest.raises(J02EvidenceError, match="row-level target evidence"):
        _check_comparator_rows("A3", [left], [dict(right, mapped_gene_id="ENSG2")])


def test_study_only_target_must_be_absent_from_comparator_rows():
    row = _row(1, "only", "MAPPED_STUDY_ONLY", target="ENSG1", present="False")
    other = _row(1, "other", "MAPPED_STUDY_ONLY", target="ENSG2", comparator="A3", present="False")
    _check_comparator_rows("A3", [row], [other])
    with pytest.raises(J02EvidenceError, match="row-level target evidence"):
        _check_comparator_rows("A3", [row], [dict(other, mapped_gene_id="ENSG1")])


def test_required_missing_fact_is_need_fact_even_if_claim_container_exists():
    result = _component_outcome("quantification_approach", "J02-P1", None, _claim())
    assert result[0] is Outcome.NEED_FACT
    assert result[2]["missing_fact_keys"]


def test_conditional_unresolved_applicability_routes_without_inference():
    unresolved = _claim(applicability="UNRESOLVED", missing_route=Outcome.NEED_FACT.value,
                       missing_fact_key="layout-scope", temporarily_inaccessible=("SRA export",))
    outcome, _, evidence, _ = _component_outcome("library_layout", "J02-P1", unresolved, _claim(
        applicability="APPLIES", applicability_evidence=("fixture://trigger",)))
    assert outcome is Outcome.NEED_FACT
    assert evidence["applicability"]["left"] == "UNRESOLVED"
    assert evidence["temporarily_inaccessible"]["left"] == ["SRA export"]


def test_conditional_does_not_apply_requires_positive_evidence_but_not_a_value():
    claim = _claim(None, applicability="DOES_NOT_APPLY", applicability_basis="scope excludes mechanism",
                   applicability_evidence=("fixture://scope",))
    outcome, _, evidence, _ = _component_outcome("read_length", "J02-P1", claim, claim)
    assert outcome is Outcome.PASS
    assert evidence["applicability"] == {"left": "DOES_NOT_APPLY", "right": "DOES_NOT_APPLY"}


def test_conditional_missing_trigger_evidence_is_not_pass():
    claim = _claim(applicability="DOES_NOT_APPLY", applicability_basis="assertion without evidence",
                   applicability_evidence=(), missing_route=Outcome.NEED_FACT.value,
                   missing_fact_key="trigger-evidence")
    assert _component_outcome("library_preparation", "J02-P1", claim, claim)[0] is Outcome.NEED_FACT


def test_unresolved_trigger_without_acquisition_route_is_not_assessable():
    claim = _claim(applicability="UNRESOLVED", missing_fact_key="unknown-trigger")
    assert _component_outcome("library_layout", "J02-P1", claim, claim)[0] is Outcome.NOT_ASSESSABLE


def test_applies_is_recorded_separately_from_complete_and_impact():
    claim = _claim(applicability="APPLIES", applicability_basis="scope evidence shows relevance",
                   applicability_evidence=("fixture://trigger",))
    outcome, _, evidence, _ = _component_outcome("strandedness", "J02-P1", claim, claim)
    assert outcome is Outcome.PASS
    assert evidence["applicability"]["left"] == "APPLIES"
    assert evidence["claims"]["left"]["complete"] is True
    assert evidence["impact"] == "UNRESOLVED"
    assert evidence["difference_observed"] is False


def test_difference_without_impact_adjudication_is_not_limitation():
    left, right = _claim("RPKM"), _claim("FPKM")
    outcome, _, evidence, limitations = _component_outcome(
        "quantification_approach", "J02-P1", left, right
    )
    assert outcome is Outcome.NOT_ASSESSABLE
    assert evidence["difference_observed"] is True
    assert limitations == ()


def test_no_demonstrated_impact_passes_only_with_evidence_and_records_difference():
    left = _claim("single", impact="NO_DEMONSTRATED_IMPACT", impact_basis="bounded scope",
                  impact_evidence=("fixture://analysis",), applicability="APPLIES",
                  applicability_basis="fixture trigger applies",
                  applicability_evidence=("fixture://trigger",))
    right = _claim("paired", impact="NO_DEMONSTRATED_IMPACT", applicability="APPLIES",
                   applicability_basis="fixture trigger applies",
                   applicability_evidence=("fixture://trigger",))
    outcome, _, evidence, _ = _component_outcome("library_layout", "J02-P1", left, right)
    assert outcome is Outcome.PASS
    assert evidence["difference_observed"] is True
    assert evidence["impact"] == "NO_DEMONSTRATED_IMPACT"


def test_bounded_impact_needs_purpose_specific_adjudication_and_evidence():
    left = _claim("a", impact="BOUNDED", purpose_adjudication_basis="limits P1",
                  bounded_limits_purpose=True, purpose_adjudication_evidence=("fixture://bound",),
                  applicability="APPLIES", applicability_basis="fixture trigger applies",
                  applicability_evidence=("fixture://trigger",))
    right = _claim("b", impact="BOUNDED", purpose_adjudication_basis="limits P1",
                   bounded_limits_purpose=True, purpose_adjudication_evidence=("fixture://bound",),
                   applicability="APPLIES", applicability_basis="fixture trigger applies",
                   applicability_evidence=("fixture://trigger",))
    assert _component_outcome("read_length", "J02-P1", left, right)[0] is Outcome.LIMITATION
    no_adjudication = _claim("b", impact="BOUNDED", applicability="APPLIES",
                             applicability_basis="fixture trigger applies",
                             applicability_evidence=("fixture://trigger",))
    assert _component_outcome("read_length", "J02-P1", left, no_adjudication)[0] is Outcome.NEED_DECISION


def test_material_impact_needs_decision_unless_scoped_impossibility_is_evidenced():
    undecided = _claim("a", impact="MATERIAL", impact_basis="material", impact_evidence=("fixture://impact",))
    undecided_r = _claim("b", impact="MATERIAL", impact_basis="material", impact_evidence=("fixture://impact",))
    assert _component_outcome("quantification_approach", "J02-P1", undecided,
                              undecided_r)[0] is Outcome.NEED_DECISION
    impossible = _claim("a", impact="MATERIAL", impact_basis="cannot meet P1",
                        impact_evidence=("fixture://proof",), purpose_achievable=False)
    impossible_r = _claim("b", impact="MATERIAL", impact_basis="cannot meet P1",
                           impact_evidence=("fixture://proof",), purpose_achievable=False)
    assert _component_outcome("quantification_approach", "J02-P1", impossible,
                              impossible_r)[0] is Outcome.BLOCKED


@pytest.mark.parametrize("route,expected", [
    (Outcome.NEED_FACT.value, Outcome.NEED_FACT),
    (Outcome.NEED_DECISION.value, Outcome.NEED_DECISION),
    (Outcome.NOT_ASSESSABLE.value, Outcome.NOT_ASSESSABLE),
])
def test_unresolved_impact_uses_existing_acquisition_or_decision_route(route, expected):
    left = _claim("a", impact="UNRESOLVED", missing_route=route)
    right = _claim("b", impact="UNRESOLVED", missing_route=route)
    assert _component_outcome("quantification_approach", "J02-P1", left, right)[0] is expected


def test_p2_measurement_components_do_not_create_evidence_demands():
    outcome, _, _, _ = _component_outcome("read_length", "J02-P2", None, None)
    assert outcome is Outcome.PASS


def test_j04_outcome_precedence_and_vocabulary_are_unchanged():
    def record(outcome):
        return AssessmentRecord("x", "J-04", "0.1", "pair", outcome, {}, None, (), "fixture")
    assert combine_outcomes([record(Outcome.LIMITATION)]) is State.COMPATIBLE_WITH_WARNINGS
    assert combine_outcomes([record(Outcome.NEED_DECISION), record(Outcome.LIMITATION)]) is State.REQUIRES_MANUAL_REVIEW
    assert combine_outcomes([record(Outcome.BLOCKED), record(Outcome.NEED_FACT)]) is State.INCOMPATIBLE


def test_p1_and_p2_records_are_independent_and_j01_pair_is_process_verified():
    a3_row = _row(1, "a", "MAPPED_SHARED", comparator="A6_FPKM", present="True")
    a6_row = _row(1, "b", "MAPPED_SHARED", comparator="A3", present="True")
    mapping_a3 = GeneMappingResult({"a": "ENSG1"}, {}, "ref", "r75", "a" * 64,
                                   "symbol", None, source_study="GSE54456", source_matrix_sha256="1" * 64)
    mapping_a6 = GeneMappingResult({"b": "ENSG1"}, {}, "ref", "r75", "a" * 64,
                                   "symbol", None, source_study="GSE67785", source_matrix_sha256="2" * 64)
    rows_a3, rows_a6 = (a3_row,), (a6_row,)
    left = _claim("RPKM", impact="MATERIAL", impact_basis="fixture impact",
                  impact_evidence=("fixture://impact",), purpose_achievable=True)
    right = _claim("FPKM", impact="MATERIAL", impact_basis="fixture impact",
                   impact_evidence=("fixture://impact",), purpose_achievable=True)
    a3 = J02StudyEvidence("GSE54456", "1" * 64, "9" * 64, ("a",),
                         {"quantification_approach": left}, mapping_a3, rows_a3,
                         hashlib.sha256(b"a3").hexdigest(), "3" * 64, "4" * 64, "5" * 64)
    a6 = J02StudyEvidence("GSE67785", "2" * 64, "a" * 64, ("b",),
                         {"quantification_approach": right}, mapping_a6, rows_a6,
                         hashlib.sha256(b"a6").hexdigest(), "6" * 64, "7" * 64, "8" * 64)
    pair = VerifiedG1Pair({"A3": a3, "A6": a6}, "a" * 64)
    key = id(pair)
    _VERIFIED_PAIRS[key] = (
        weakref.ref(pair, lambda _ref: _VERIFIED_PAIRS.pop(key, None)),
        _pair_fingerprint(pair),
    )
    records = assess_j02_pair(pair)
    by_id = {record.check_id: record for record in records}
    assert by_id["J-02.J02-P1.quantification_approach"].outcome is Outcome.NEED_DECISION
    assert by_id["J-02.J02-P2.quantification_approach"].outcome is Outcome.PASS
    mapping_record = by_id["J-02.J02-P1.mapping_reference_feature_mapping_evidence"]
    assert mapping_record.outcome is Outcome.PASS
    assert mapping_record.evidence["studies"]["A3"]["verified_shared_target_count"] == 1
    assert len(records) == 24
    assert is_verified_g1_pair(pair)
    reloaded_like = VerifiedG1Pair(dict(pair.studies), pair.reference_sha256)
    assert not is_verified_g1_pair(reloaded_like)


def _write_g1_restore_fixture(tmp_path, monkeypatch, *, mutation=None,
                              persisted_study_values=None,
                              omit_zero_category_counts=False):
    """Create a synthetic complete original/scoped G1 hash chain and N-02 records."""
    import importlib.util
    import bionexus.j02 as j02

    activation_test_path = Path(__file__).with_name("test_study_activation.py")
    spec = importlib.util.spec_from_file_location("_j02_activation_test_fixtures", activation_test_path)
    activation_module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(activation_module)
    create_n02_bundle = activation_module._create

    original = tmp_path / "original_g1"
    scoped = tmp_path / "scoped_g1"
    original.mkdir()
    scoped.mkdir()
    study_info = {}
    for key, accession, summary_key in (
        ("A3", "GSE54456", "A3"), ("A6", "GSE67785", "A6_FPKM"),
    ):
        n02 = create_n02_bundle(tmp_path / f"activation_{key}", key)
        decision = verify_decisions(
            n02["artifact"], matrix_path=n02["matrix"], metadata_path=n02["metadata"],
            declared_study=accession,
        ).decisions.rule_activations[0]
        proposal = activate_gene_mapping(
            annotation_release=n02["record"]["annotation_identity"],
            annotation_sha256=n02["record"]["annotation_sha256"],
            test_evidence={"command": "synthetic", "passed": 2, "failed": 0, "skipped": 0},
            source_data_evidence=n02["source_evidence"],
        )
        handle = bind_study_scoped_n02_activation(
            proposal, decision, activation_record_path=n02["record_path"],
            revocation_record_path=n02["revocation_path"], study=accession, study_key=key,
        )
        study_info[key] = {
            "accession": accession, "summary_key": summary_key, "n02": n02,
            "activation": handle, "feature_ids": ["GENE1"],
            "mapping": {"GENE1": "ENSG000001"}, "unresolved": {},
        }

    annotation = study_info["A3"]["n02"]["annotation"]
    annotation_sha = hashlib.sha256(annotation.read_bytes()).hexdigest()
    script = tmp_path / "pinned_g1_script.py"
    script.write_text("# synthetic hash-pinned classifier\n", encoding="utf-8")
    script_sha = hashlib.sha256(script.read_bytes()).hexdigest()
    categories = {name: 0 for name in CATEGORIES}
    categories["MAPPED_SHARED"] = 1
    original_tsvs = {}
    source_rows_by_study = {}
    for key in ("A3", "A6"):
        target = "ENSG000001"
        category = "MAPPED_SHARED"
        reason = "unique_primary_gene_exact_gene_name"
        if mutation == f"{key}_invalid_reason":
            category, reason = "INVALID_OR_DUPLICATE_LABEL", "not_a_classifier_reason"
            study_info[key]["mapping"] = {}
            study_info[key]["unresolved"] = {"GENE1": "invalid_source_label"}
        elif mutation == f"{key}_duplicate_row":
            study_info[key]["feature_ids"] = ["GENE1", "GENE1"]
            study_info[key]["mapping"] = {}
            study_info[key]["unresolved"] = {"GENE1": "duplicate_source_feature_id"}
            category, reason, target = (
                "INVALID_OR_DUPLICATE_LABEL", "duplicate_source_label", "",
            )
        elif mutation == f"{key}_category_inconsistent":
            category = "MAPPED_STUDY_ONLY"
        row = {
            "source_row_index": "1", "source_physical_line": "2", "source_label": "GENE1",
            "category": category, "reason": reason, "mapped_gene_id": target,
            "pair_comparator": "A6_FPKM" if key == "A3" else "A3",
            "target_mapped_in_comparator": "True", "primary_gene_ids": target,
            "primary_gtf_seqnames": "1", "non_primary_gene_ids": "",
            "non_primary_gtf_seqnames": "", "non_primary_kinds": "",
        }
        filename = "A3_RPKM_mapping_evidence.tsv" if key == "A3" else "A6_FPKM_mapping_evidence.tsv"
        source_rows = [row]
        if mutation == f"{key}_duplicate_row":
            duplicate = dict(row)
            duplicate["source_row_index"] = "1"
            source_rows.append(duplicate)
        path = original / filename
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = __import__("csv").DictWriter(stream, fieldnames=list(row), delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows(source_rows)
        original_tsvs[key] = path
        source_rows_by_study[key] = source_rows

    def sha(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    matrix_hashes = {key: sha(info["n02"]["matrix"]) for key, info in study_info.items()}
    metadata_hashes = {key: sha(info["n02"]["metadata"]) for key, info in study_info.items()}
    original_hashes = {key: sha(path) for key, path in original_tsvs.items()}
    summary_counts = {}
    for key, summary_key in (("A3", "A3"), ("A6", "A6_FPKM")):
        counts = {name: 0 for name in CATEGORIES}
        for source_row in source_rows_by_study[key]:
            counts[source_row["category"]] += 1
        summary_counts[summary_key] = counts
    manifest = {
        "g1_script": {"path": str(script), "sha256": script_sha},
        "inputs": {
            "A3_RPKM_matrix": {"sha256": matrix_hashes["A3"]},
            "A3_metadata": {"sha256": metadata_hashes["A3"]},
            "A6_FPKM_matrix": {"sha256": matrix_hashes["A6"]},
            "A6_metadata": {"sha256": metadata_hashes["A6"]},
        },
        "outputs": {
            "A3_RPKM_mapping_evidence.tsv": original_hashes["A3"],
            "A6_FPKM_mapping_evidence.tsv": original_hashes["A6"],
            "primary_reference_table.tsv": annotation_sha,
        },
    }
    manifest_path = original / "sha256_manifest.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    manifest_sha = sha(manifest_path)
    summary = {"partition_closure": {
        key: {"closed": True,
              "source_rows": len(source_rows_by_study["A3" if key == "A3" else "A6"]),
              "evidence_rows": len(source_rows_by_study["A3" if key == "A3" else "A6"]),
              "category_count_sum": len(source_rows_by_study["A3" if key == "A3" else "A6"]),
              "category_counts": summary_counts[key]}
        for key in ("A3", "A6_FPKM")}}
    summary_path = original / "mapping_summary.json"
    summary_path.write_text(json.dumps(summary, sort_keys=True), encoding="utf-8")
    execution = {"sha256_manifest_sha256": manifest_sha,
                 "repository_head": "23f3ef8d8f335a3eb0053d3a2ea8cc5637ad7eaa",
                 "script_sha256": script_sha}
    execution_path = original / "execution_summary.json"
    execution_path.write_text(json.dumps(execution, sort_keys=True), encoding="utf-8")

    scoped_hashes = {}
    for key, info in study_info.items():
        accession = info["accession"]
        n02 = info["n02"]
        matrix_sha, metadata_sha = matrix_hashes[key], metadata_hashes[key]
        result = {
            "study": (persisted_study_values or {}).get(key, key),
            "source_study": accession, "source_matrix_sha256": matrix_sha,
            "annotation_sha256": annotation_sha, "annotation_path": str(annotation),
            "annotation_release": "synthetic-pinned-release", "namespace": "symbol",
            "mapping": info["mapping"], "unresolved": info["unresolved"],
        }
        result_path = scoped / f"{key}_gene_mapping_result.json"
        result_path.write_text(json.dumps(result, sort_keys=True), encoding="utf-8")
        dispositions = [{"source_label": row["source_label"],
                         "category": row["category"]}
                        for row in source_rows_by_study[key]]
        category_counts = {name: 0 for name in CATEGORIES}
        for row in source_rows_by_study[key]:
            category_counts[row["category"]] += 1
        category_payload = {
            "row_dispositions": dispositions,
            "source_feature_row_count": len(source_rows_by_study[key]),
            "category_counts": ({name: count for name, count in category_counts.items() if count}
                                if omit_zero_category_counts else category_counts),
            "all_rows_exactly_one_canonical_category": True,
            "source_label_order_matches_matrix": True,
        }
        category_path = scoped / f"{key}_G1_category_preservation.json"
        category_path.write_text(json.dumps(category_payload, sort_keys=True), encoding="utf-8")
        category_sha = sha(category_path)
        tsv = original_tsvs[key]
        provenance = {
            "inputs": [
                {"path": str(tsv), "sha256": original_hashes[key]},
                {"path": str(summary_path), "sha256": sha(summary_path)},
                {"path": str(category_path), "sha256": category_sha},
                {"path": str(n02["matrix"]), "sha256": matrix_sha},
                {"path": str(n02["metadata"]), "sha256": metadata_sha},
                {"path": str(annotation), "sha256": annotation_sha},
            ],
            "steps": [{"outputs": [{"path": str(result_path), "sha256": sha(result_path)}]}],
        }
        provenance_path = scoped / f"{key}_gene_mapping_provenance.json"
        provenance_path.write_text(json.dumps(provenance, sort_keys=True), encoding="utf-8")
        scoped_hashes[result_path.name] = sha(result_path)
        scoped_hashes[category_path.name] = category_sha
        scoped_hashes[provenance_path.name] = sha(provenance_path)
        scoped_manifest = {
            "mapping_result_sha256": sha(result_path),
            "category_preservation_sha256": category_sha,
            "provenance_sha256": sha(provenance_path),
            "study_accession": accession, "study_key": key, "status": "COMPLETE",
            "matrix_sha256": matrix_sha, "metadata_sha256": metadata_sha,
            "annotation_sha256": annotation_sha,
            "source_feature_rows": len(source_rows_by_study[key]),
        }
        scoped_manifest_path = scoped / f"{key}_execution_manifest.json"
        scoped_manifest_path.write_text(json.dumps(scoped_manifest, sort_keys=True), encoding="utf-8")
        scoped_hashes[scoped_manifest_path.name] = sha(scoped_manifest_path)

    monkeypatch.setattr(j02, "_G1_SCRIPT_SHA256", script_sha)
    monkeypatch.setattr(j02, "_G1_MANIFEST_SHA256", sha(manifest_path))
    monkeypatch.setattr(j02, "_G1_SUMMARY_SHA256", sha(summary_path))
    monkeypatch.setattr(j02, "_G1_EXECUTION_SHA256", sha(execution_path))
    monkeypatch.setattr(j02, "_ORIGINAL_EVIDENCE", {
        "A3": ("A3_RPKM_mapping_evidence.tsv", original_hashes["A3"], "A3"),
        "A6": ("A6_FPKM_mapping_evidence.tsv", original_hashes["A6"], "A6_FPKM"),
    })
    monkeypatch.setattr(j02, "_G1_INPUT_HASHES", {
        key: {"matrix": matrix_hashes[key], "metadata": metadata_hashes[key]}
        for key in ("A3", "A6")})
    monkeypatch.setattr(j02, "_SCOPED_HASHES", scoped_hashes)
    prepared_claims = prepare_a3_a6_fpkm_component_claims()
    inputs = {
        key: (info["accession"], info["feature_ids"], info["activation"],
              prepared_claims[key], metadata_hashes[key])
        for key, info in study_info.items()
    }
    return original, scoped, inputs, study_info


def test_persisted_g1_restoration_reconstructs_verified_results_without_mapping(tmp_path, monkeypatch):
    import bionexus.genes as genes

    original, scoped, inputs, info = _write_g1_restore_fixture(tmp_path, monkeypatch)
    pair = restore_g1_evidence_pair(
        original_g1_dir=original, scoped_g1_dir=scoped, studies=inputs,
    )
    assert is_verified_g1_pair(pair)
    for key in ("A3", "A6"):
        result = pair.studies[key].gene_mapping
        assert result.mapping == {"GENE1": "ENSG000001"}
        assert genes.is_verified_gene_mapping_result(
            result, study=info[key]["accession"],
            source_matrix_sha256=hashlib.sha256(info[key]["n02"]["matrix"].read_bytes()).hexdigest(),
        )


@pytest.mark.parametrize("changed_field", [
    None, "source_matrix_sha256", "source_metadata_sha256", "feature_ids", "gene_mapping",
])
def test_pair_assessment_binds_restored_g1_to_exact_study_inputs(
    tmp_path, monkeypatch, changed_field,
):
    original, scoped, inputs, _ = _write_g1_restore_fixture(tmp_path, monkeypatch)
    pair = restore_g1_evidence_pair(
        original_g1_dir=original, scoped_g1_dir=scoped, studies=inputs,
    )
    metadata = assess_metadata_stages(pd.DataFrame({"condition": ["NN"], "tissue": ["skin"]}))
    studies = {
        key: StudyCompatibilityEvidence(
            study=key, organism="Homo sapiens", technology="RNA-Seq", level="gene",
            metadata_assessment=metadata, sample_match=None, gene_mapping=g1.gene_mapping,
            feature_ids=g1.feature_ids, t02_activation=None, t03_activation=None,
            quantifier_family=None, source_matrix_sha256=g1.source_matrix_sha256,
            source_metadata_sha256=g1.source_metadata_sha256,
        )
        for key, g1 in pair.studies.items()
    }
    left, right = studies["A3"], studies["A6"]
    if changed_field is None:
        result = assess_pair(left, right, j02_g1_pair=pair)
        mapping_records = [
            record for record in result.records
            if record.check_id.endswith(".mapping_reference_feature_mapping_evidence")
        ]
        assert len(mapping_records) == 2
        assert all(record.outcome is Outcome.PASS for record in mapping_records)
    else:
        changes = {
            "source_matrix_sha256": "0" * 64,
            "source_metadata_sha256": None,
            "feature_ids": (*right.feature_ids, "OTHER"),
            "gene_mapping": left.gene_mapping,
        }
        with pytest.raises(ValueError, match="A6: assessed study inputs do not match"):
            assess_pair(left, replace(right, **{changed_field: changes[changed_field]}),
                        j02_g1_pair=pair)


def test_persisted_g1_restoration_accepts_only_approved_key_accession_aliases(
    tmp_path, monkeypatch,
):
    original, scoped, inputs, _info = _write_g1_restore_fixture(
        tmp_path, monkeypatch,
        persisted_study_values={"A3": "GSE54456", "A6": "GSE67785"},
        omit_zero_category_counts=True,
    )
    pair = restore_g1_evidence_pair(
        original_g1_dir=original, scoped_g1_dir=scoped, studies=inputs,
    )
    assert is_verified_g1_pair(pair)
    assert pair.studies["A3"].study == "GSE54456"
    assert pair.studies["A6"].study == "GSE67785"


def test_persisted_g1_restoration_rejects_cross_study_accession_alias(tmp_path, monkeypatch):
    original, scoped, inputs, _info = _write_g1_restore_fixture(
        tmp_path, monkeypatch, persisted_study_values={"A3": "GSE67785"},
    )
    with pytest.raises(J02EvidenceError, match="persisted mapping does not match"):
        restore_g1_evidence_pair(
            original_g1_dir=original, scoped_g1_dir=scoped, studies=inputs,
        )


@pytest.mark.parametrize("mutation", [
    "tampered_result", "wrong_study", "stale_hash", "missing_row",
    "duplicate_feature", "invalid_reason", "duplicate_row", "category_inconsistent",
    "changed_matrix", "wrong_metadata_binding",
])
def test_persisted_g1_restoration_fails_closed_on_corrupt_or_mismatched_evidence(
    tmp_path, monkeypatch, mutation,
):
    original, scoped, inputs, fixture_info = _write_g1_restore_fixture(
        tmp_path, monkeypatch,
        mutation=("A3_invalid_reason" if mutation == "invalid_reason" else
                  "A3_duplicate_row" if mutation == "duplicate_row" else
                  "A3_category_inconsistent" if mutation == "category_inconsistent" else None),
    )
    if mutation == "tampered_result":
        path = scoped / "A3_gene_mapping_result.json"
        path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    elif mutation == "stale_hash":
        path = original / "sha256_manifest.json"
        path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    elif mutation == "wrong_study":
        accession, features, activation, claims, metadata_sha = inputs["A3"]
        inputs["A3"] = ("GSE000000", features, activation, claims, metadata_sha)
    elif mutation == "missing_row":
        accession, features, activation, claims, metadata_sha = inputs["A3"]
        inputs["A3"] = (accession, (*features, "MISSING"), activation, claims, metadata_sha)
    elif mutation == "duplicate_feature":
        accession, features, activation, claims, metadata_sha = inputs["A3"]
        inputs["A3"] = (accession, (*features, "GENE1"), activation, claims, metadata_sha)
    elif mutation == "changed_matrix":
        # Mutate only the synthetic source matrix after its N-02 binding.
        matrix_path = fixture_info["A3"]["n02"]["matrix"]
        matrix_path.write_bytes(matrix_path.read_bytes() + b"\n")
    elif mutation == "wrong_metadata_binding":
        accession, features, activation, claims, _metadata_sha = inputs["A3"]
        inputs["A3"] = (accession, features, activation, claims, "f" * 64)
    with pytest.raises(J02EvidenceError):
        restore_g1_evidence_pair(original_g1_dir=original, scoped_g1_dir=scoped, studies=inputs)


def test_failed_second_mapping_registration_rolls_back_first_registration(tmp_path, monkeypatch):
    import bionexus.genes as genes
    import bionexus.j02 as j02

    original, scoped, inputs, _info = _write_g1_restore_fixture(tmp_path, monkeypatch)
    before = set(genes._VERIFIED_N02_MAPPING_RESULTS)
    register = genes._register_persisted_g1_mapping_result
    calls = 0

    def fail_on_second(value, *, verified_g1_pair):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ValueError("synthetic second-registration failure")
        return register(value, verified_g1_pair=verified_g1_pair)

    monkeypatch.setattr(j02, "_register_persisted_g1_mapping_result", fail_on_second)
    with pytest.raises(J02EvidenceError, match="persisted mapping failed verified G1 registration"):
        restore_g1_evidence_pair(original_g1_dir=original, scoped_g1_dir=scoped, studies=inputs)
    assert set(genes._VERIFIED_N02_MAPPING_RESULTS) == before


def test_persisted_mapping_cannot_be_registered_without_verified_pair(tmp_path):
    import bionexus.genes as genes
    result = GeneMappingResult({"GENE1": "ENSG000001"}, {}, "fixture", "r", "a" * 64,
                               "symbol", None, source_study="GSE54456",
                               source_matrix_sha256="1" * 64)
    pair = VerifiedG1Pair({}, "a" * 64)
    with pytest.raises(ValueError, match="live verified G1 pair"):
        genes._register_persisted_g1_mapping_result(result, verified_g1_pair=pair)


def test_component_claim_preparation_preserves_binding_uncertainty_and_source_quality():
    bundles = prepare_a3_a6_fpkm_component_claims()
    assert set(bundles) == {"A3", "A6"}
    for study, bundle in bundles.items():
        assert is_verified_j02_component_claims(bundle)
        assert len({(item.purpose, item.component) for item in bundle.claims}) == len(bundle.claims)
        for item in bundle.claims:
            if item.claim.applicability is not None:
                assert item.claim.applicability == "UNRESOLVED"
    a6_layout = next(item.claim for item in bundles["A6"].claims
                     if item.component == "library_layout")
    assert a6_layout.value == "SINGLE for 28 Owner-provided rows"
    assert a6_layout.complete is False
    assert a6_layout.evidence_quality == "owner_provided_source_provenance_unavailable"
    assert a6_layout.missing_route == Outcome.NEED_FACT.value
    assert any("strandedness" in str(item.claim.known_uncertainty).lower()
               for item in bundles["A3"].claims)


def test_component_claim_preparation_rejects_missing_citation_or_evidence_link():
    bundle = prepare_a3_a6_fpkm_component_claims()["A3"]
    altered = list(bundle.claims)
    index = next(i for i, item in enumerate(altered)
                 if item.purpose == "J02-P1" and item.component == "read_length")
    item = altered[index]
    altered[index] = BoundComponentClaim(
        item.study_key, item.study_accession, item.source_matrix_sha256,
        item.source_metadata_sha256, item.purpose, item.component,
        ComponentClaim(**{**item.claim.__dict__, "citation": " "}),
    )
    with pytest.raises(ValueError, match="source scope, level, citation"):
        prepare_j02_component_claims(
            study_key=bundle.study_key, study_accession=bundle.study_accession,
            source_matrix_sha256=bundle.source_matrix_sha256,
            source_metadata_sha256=bundle.source_metadata_sha256, claims=altered,
        )
