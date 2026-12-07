"""Numerical transformations for the approved, gated T-02 and T-03 rules.

These functions accept one genes-by-samples DataFrame and return a new frame.
They never mutate the input. Test-only calculations remain inactive; a
production output requires a validated ActivationRecord.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from pathlib import Path
from typing import Mapping
import weakref

import numpy as np
import pandas as pd

from . import rule_versions
from .decisions import VerifiedRuleActivation, is_verified_rule_activation
from .provenance import sha256_file
from .records import AssessmentRecord, Outcome


@dataclass(frozen=True)
class ActivationRecord:
    rule_id: str
    rule_version: str
    authorization: str
    parameters: dict
    evidence: dict
    limitations: tuple[str, ...] = ()
    active: bool = False
    verified_decision: VerifiedRuleActivation | None = None
    owner_decision_id: str | None = None
    linked_t02_activation: "ActivationRecord | None" = None

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "rule_version": self.rule_version,
            "authorization": self.authorization,
            "parameters": dict(self.parameters),
            "evidence": dict(self.evidence),
            "limitations": list(self.limitations),
            "active": self.active,
            "verified_decision": self.verified_decision.to_dict() if self.verified_decision else None,
            "owner_decision_id": self.owner_decision_id,
            "linked_t02_activation": (self.linked_t02_activation.to_dict()
                                      if self.linked_t02_activation else None),
        }


_ACTIVE_RECORDS: dict[int, tuple[weakref.ref, str]] = {}


def _activation_record_fingerprint(record: ActivationRecord) -> str:
    payload = json.dumps(record.to_dict(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _register_active_record(record: ActivationRecord) -> ActivationRecord:
    oid = id(record)
    ref = weakref.ref(record, lambda r, key=oid: _ACTIVE_RECORDS.pop(key, None))
    _ACTIVE_RECORDS[oid] = (ref, _activation_record_fingerprint(record))
    return record


def _unregister_active_record(record: ActivationRecord) -> None:
    """Remove a just-created internal registration when its final check fails."""
    entry = _ACTIVE_RECORDS.get(id(record))
    if entry is not None and entry[0]() is record:
        _ACTIVE_RECORDS.pop(id(record), None)


def is_verified_activation(record: object, rule_id: str | None = None) -> bool:
    """Verify the Owner-authorized rule binding, independently of output provenance.

    Use :func:`is_verified_t03_output` for the post-run T-03 chain check.
    """
    if not isinstance(record, ActivationRecord) or not record.active:
        return False
    registration = _ACTIVE_RECORDS.get(id(record))
    if not (registration and registration[0]() is record
            and registration[1] == _activation_record_fingerprint(record)):
        return False
    decision = record.verified_decision
    return bool(
        decision is not None and is_verified_rule_activation(decision)
        and decision.rule_id == record.rule_id
        and decision.rule_version == record.rule_version
        and record.authorization == _OWNER_AUTHORIZATION
        and all(record.parameters.get(key) == value
                for key, value in decision.parameters.items())
        and decision.owner_decision_id == record.owner_decision_id
        and (rule_id is None or decision.rule_id == rule_id)
    )


def is_verified_t03_output(record: object) -> bool:
    """Verify post-run T-03 linkage to its T-02 output and source matrix."""
    if not isinstance(record, ActivationRecord) or not is_verified_activation(record, "T-03"):
        return False
    linked = record.linked_t02_activation
    if (not is_verified_t02_output(linked)
            or record.evidence.get("t02_activation_record") != linked.to_dict()):
        return False
    evidence = record.evidence
    source_path = evidence.get("source_matrix_path")
    source_sha = evidence.get("source_matrix_sha256")
    study = evidence.get("source_study")
    if (not isinstance(source_path, str) or not isinstance(source_sha, str)
            or not re.fullmatch(r"[0-9a-f]{64}", source_sha)
            or study not in {"A3", "A6"}):
        return False
    try:
        if sha256_file(source_path) != source_sha:
            return False
    except OSError:
        return False
    expected_scope = {
        "A3": ("A3", "GSE54456"),
        "A6": ("A6_FPKM", "GSE67785"),
    }.get(study)
    if (expected_scope is None
            or evidence.get("source_study_key") != expected_scope[0]
            or evidence.get("source_study_accession") != expected_scope[1]
            or linked.evidence.get("study_key") != expected_scope[0]
            or linked.evidence.get("study_accession") != expected_scope[1]
            or linked.evidence.get("source_tpm_sha256") != source_sha):
        return False
    offset_evidence = record.verified_decision.evidence.get("e_offset_disposition", {})
    report = offset_evidence.get("offset_sensitivity", {})
    study_report = report.get(study, {}) if isinstance(report, Mapping) else {}
    return bool(
        study_report.get("matrix_sha256") == source_sha
        and study_report.get("sensitivity") == evidence.get("input_offset_sensitivity")
        and record.parameters.get("base") == 2
        and record.parameters.get("offset") == 1.0
    )


def _t02_binding_matches_t03_source(
    t02_activation: ActivationRecord | None, study: str | None,
    source_matrix_path: str | None,
) -> bool:
    expected = {
        "A3": ("A3", "GSE54456"),
        "A6": ("A6_FPKM", "GSE67785"),
    }.get(study)
    if expected is None or not isinstance(source_matrix_path, str) or not source_matrix_path:
        return False
    if not is_verified_t02_output(t02_activation):
        return False
    try:
        source_sha = sha256_file(source_matrix_path)
    except OSError:
        return False
    return bool(
        t02_activation.evidence.get("study_key") == expected[0]
        and t02_activation.evidence.get("study_accession") == expected[1]
        and t02_activation.evidence.get("source_tpm_sha256") == source_sha
    )


def is_verified_t02_output(record: object) -> bool:
    """Require a verifier-bound T-02 record carrying executed route parameters."""
    if not isinstance(record, ActivationRecord) or not is_verified_activation(record, "T-02"):
        return False
    if not (
        record.parameters.get("representation") in {"RPKM", "FPKM"}
        and isinstance(record.parameters.get("quantifier_family"), str)
        and bool(record.parameters["quantifier_family"].strip())
        and record.parameters.get("universe_status") in {"complete", "incomplete", "unknown"}
        and record.parameters.get("universe_basis") == "uploaded study-specific feature universe"
    ):
        return False
    # Restored records carry a complete, re-hashable receipt. Live records
    # created by the current T-02 process retain their existing validation path.
    if "restored_run_binding" in record.evidence:
        binding = record.evidence.get("restored_run_binding")
        if not isinstance(binding, Mapping) or set(binding) != {"manifest_path", "manifest_sha256", "files"}:
            return False
        manifest_path = binding.get("manifest_path")
        manifest_sha = binding.get("manifest_sha256")
        files = binding.get("files")
        if (not isinstance(manifest_path, str) or not isinstance(manifest_sha, str)
                or not re.fullmatch(r"[0-9a-f]{64}", manifest_sha)
                or not isinstance(files, Mapping) or not files
                or files.get(manifest_path) != manifest_sha):
            return False
        for raw_path, expected_sha in files.items():
            if (not isinstance(raw_path, str) or not isinstance(expected_sha, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", expected_sha)):
                return False
            path = Path(raw_path)
            try:
                if (path.is_symlink() or str(path.resolve(strict=True)) != raw_path
                        or not path.is_file() or sha256_file(path) != expected_sha):
                    return False
            except (OSError, RuntimeError):
                return False
        expected_studies = {
            "A3": ("GSE54456", "RPKM"),
            "A6_FPKM": ("GSE67785", "FPKM"),
        }
        study_binding = expected_studies.get(record.evidence.get("study_key"))
        if (study_binding is None
                or record.evidence.get("study_accession") != study_binding[0]
                or not isinstance(record.evidence.get("source_tpm_sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", record.evidence["source_tpm_sha256"])):
            return False
        try:
            run_manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
            tpm_ref = run_manifest["outputs"]["tpm_matrix"]
            source_ref = run_manifest["inputs"]["matrix"]
            metadata_ref = run_manifest["inputs"]["metadata"]
            if (run_manifest.get("status") != "COMPLETE"
                    or run_manifest.get("study_key") != record.evidence["study_key"]
                    or run_manifest.get("study_accession") != study_binding[0]
                    or run_manifest.get("representation") != study_binding[1]
                    or run_manifest.get("rule_id") != "T-02"
                    or source_ref.get("sha256") != record.evidence.get("source_matrix_sha256")
                    or metadata_ref.get("sha256") != record.evidence.get("metadata_sha256")
                    or tpm_ref.get("sha256") != record.evidence["source_tpm_sha256"]
                    or files.get(tpm_ref.get("path")) != record.evidence["source_tpm_sha256"]):
                return False
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
            return False
    return True


@dataclass(frozen=True)
class TransformationResult:
    matrix: pd.DataFrame
    activation: ActivationRecord | None
    limitations: tuple[str, ...] = ()
    records: tuple[AssessmentRecord, ...] = ()


_OWNER_AUTHORIZATION = "Owner-approved execution directive dated 2026-12-03"


def _numeric_matrix(matrix: pd.DataFrame, *, rule_id: str) -> np.ndarray:
    if not isinstance(matrix, pd.DataFrame):
        raise TypeError("matrix must be a pandas DataFrame")
    if matrix.empty or matrix.shape[0] == 0 or matrix.shape[1] == 0:
        raise ValueError(f"{rule_id} requires a non-empty genes-by-samples matrix")
    if matrix.index.has_duplicates:
        raise ValueError(f"{rule_id} refuses duplicate feature identifiers")
    if matrix.columns.has_duplicates:
        raise ValueError(f"{rule_id} refuses duplicate sample identifiers")
    try:
        values = matrix.to_numpy(dtype=np.float64, copy=True)
    except (TypeError, ValueError):
        raise ValueError(f"{rule_id} requires finite numeric values") from None
    if not np.isfinite(values).all():
        raise ValueError(f"{rule_id} refuses missing or non-finite values")
    if (values < 0).any():
        raise ValueError(f"{rule_id} refuses negative values")
    return values


def assess_t07_input(
    *, declared_representation: str | None,
    requested_representation: str,
    intake_evidence: Mapping[str, object],
    representation_citation: str | None,
    scope: str,
) -> AssessmentRecord:
    """Refuse unsupported RPKM/FPKM routes before T-02 using Intake evidence."""
    outcome = Outcome.PASS
    basis = "declared representation, Intake evidence and source citation agree"
    r1_candidate = intake_evidence.get("r1_candidate")
    if requested_representation not in {"RPKM", "FPKM"}:
        outcome, basis = Outcome.BLOCKED, "T-07 permits T-02 only for declared RPKM or FPKM"
    elif declared_representation != requested_representation:
        outcome, basis = Outcome.BLOCKED, "T-07 declaration does not match requested T-02 representation"
    elif intake_evidence.get("declared") != requested_representation:
        outcome, basis = Outcome.BLOCKED, "T-07 Intake representation differs from the requested T-02 input"
    elif type(r1_candidate) is not bool:
        outcome, basis = Outcome.NEED_FACT, "T-07 requires boolean R-01 candidate evidence from Intake"
    elif r1_candidate:
        outcome, basis = Outcome.BLOCKED, "T-07 refuses an R-01 integer-count candidate mislabeled as RPKM/FPKM"
    elif not isinstance(representation_citation, str) or not representation_citation.strip():
        outcome, basis = Outcome.NEED_FACT, "T-07 requires a source citation documenting the RPKM/FPKM representation"
    return AssessmentRecord(
        check_id="T-07.rpkm_fpkm_input",
        rule_id="T-07",
        rule_version=rule_versions.rule_version("T-07"),
        scope=scope,
        outcome=outcome,
        evidence={"declared_representation": declared_representation,
                  "requested_representation": requested_representation,
                  "intake_declared_representation": intake_evidence.get("declared"),
                  "r1_candidate": r1_candidate,
                  "r1_candidate_valid": type(r1_candidate) is bool,
                  "all_integer_valued": intake_evidence.get("all_integer_valued"),
                  "representation_citation": representation_citation},
        confidence=None,
        limitations=(),
        decision_basis=basis,
    )


def rpkm_fpkm_to_tpm(
    matrix: pd.DataFrame,
    *,
    representation: str,
    quantifier_family: str,
    universe_status: str,
    universe_evidence: Mapping[str, object] | None = None,
    source_matrix_sha256: str | None = None,
    evidence: Mapping[str, object] | None = None,
    activation: ActivationRecord | None = None,
) -> TransformationResult:
    """Apply T-02 independently within each sample's uploaded feature universe.

    ``universe_status`` is ``complete``, ``incomplete`` or ``unknown``.
    Per Owner direction, incomplete/unknown universes may proceed only with an
    explicit Q limitation in the result and activation record.
    """
    if representation not in {"RPKM", "FPKM"}:
        raise ValueError("T-02 accepts only declared RPKM or FPKM input")
    if not isinstance(quantifier_family, str) or not quantifier_family.strip():
        raise ValueError("T-02 requires evidence identifying one quantifier family")
    if activation is not None and (
        not is_verified_activation(activation, "T-02")
        or activation.rule_id != "T-02"
        or activation.rule_version != rule_versions.rule_version("T-02")
        or activation.authorization != _OWNER_AUTHORIZATION
        or not activation.evidence.get("synthetic_test_results")
        or not activation.evidence.get("set_b_exception")
    ):
        raise ValueError("T-02 requires an active T-02 Activation Record")
    if universe_status not in {"complete", "incomplete", "unknown"}:
        raise ValueError("T-02 universe_status must be complete, incomplete, or unknown")
    if universe_status == "complete" and (
        not isinstance(universe_evidence, Mapping)
        or not all(isinstance(universe_evidence.get(k), str)
                   and str(universe_evidence[k]).strip()
                   for k in ("source", "citation", "basis", "matrix_sha256"))
        or re.fullmatch(r"[0-9a-f]{64}", str(universe_evidence.get("matrix_sha256", ""))) is None
        or not isinstance(source_matrix_sha256, str)
        or universe_evidence.get("matrix_sha256") != source_matrix_sha256
    ):
        raise ValueError("T-02 complete universe requires source, citation, basis, and matrix SHA-256 evidence")
    values = _numeric_matrix(matrix, rule_id="T-02")
    totals = values.sum(axis=0)
    if not np.isfinite(totals).all() or (totals <= 0).any():
        raise ValueError("T-02 refuses a sample with zero or non-finite total")

    limitations: tuple[str, ...] = ()
    if universe_status != "complete":
        limitations = (
            f"Q limitation: quantification feature universe is {universe_status}; "
            "TPM denominator uses the uploaded study-specific feature universe.",
        )
    universe_record = AssessmentRecord(
        check_id="R-05.universe",
        rule_id="R-05",
        rule_version=rule_versions.rule_version("R-05"),
        scope="transformation",
        outcome=Outcome.LIMITATION if limitations else Outcome.PASS,
        evidence={"universe_status": universe_status,
                  "denominator": "uploaded study-specific feature universe",
                  "universe_evidence": dict(universe_evidence or {}),
                  "source_matrix_sha256": source_matrix_sha256},
        confidence=None,
        limitations=limitations,
        decision_basis=(limitations[0] if limitations else
                        "quantification feature universe documented complete"),
    )

    result = pd.DataFrame(
        values / totals[np.newaxis, :] * 1_000_000.0,
        index=matrix.index.copy(),
        columns=matrix.columns.copy(),
    )
    activation_record = activation
    if activation_record is not None:
        activation_record = ActivationRecord(
            rule_id="T-02", rule_version=activation.rule_version,
            authorization=activation.authorization,
            parameters={**activation.parameters,
                        "representation": representation,
                        "quantifier_family": quantifier_family.strip(),
                        "universe_status": universe_status,
                        "universe_basis": "uploaded study-specific feature universe"},
            evidence={**activation.evidence, **dict(evidence or {}),
                      "source_matrix_sha256": source_matrix_sha256},
            limitations=limitations,
            active=True,
            verified_decision=activation.verified_decision,
            owner_decision_id=activation.owner_decision_id,
        )
        activation_record = _register_active_record(activation_record)
    return TransformationResult(result, activation_record, limitations, (universe_record,))


def log2_with_offset(
    matrix: pd.DataFrame,
    *,
    offset: float = 1.0,
    offset_source: str = "Owner-approved convention",
    sensitivity: Mapping[str, object] | None = None,
    evidence: Mapping[str, object] | None = None,
    activation: ActivationRecord | None = None,
    linked_t02_activation: ActivationRecord | None = None,
    source_matrix_path: str | None = None,
    study: str | None = None,
) -> TransformationResult:
    """Apply T-03 log2(x+c) and record offset sensitivity evidence."""
    if isinstance(offset, bool) or not isinstance(offset, (int, float)):
        raise ValueError("T-03 offset must be a positive finite number")
    if not np.isfinite(offset) or offset <= 0:
        raise ValueError("T-03 offset must be a positive finite number")
    if not isinstance(offset_source, str) or not offset_source.strip():
        raise ValueError("T-03 requires a documented offset source")
    if not isinstance(sensitivity, Mapping) or not sensitivity:
        raise ValueError("T-03 requires a non-empty offset sensitivity report")
    if activation is not None and (
        not is_verified_activation(activation, "T-03")
        or activation.rule_id != "T-03"
        or activation.rule_version != rule_versions.rule_version("T-03")
        or activation.authorization != _OWNER_AUTHORIZATION
        or activation.parameters.get("base") != 2
        or activation.parameters.get("offset") != float(offset)
        or not activation.evidence.get("synthetic_test_results")
        or not activation.evidence.get("offset_sensitivity")
    ):
        raise ValueError("T-03 requires an active T-03 Activation Record matching the requested offset")
    if activation is not None and (
        not _t02_binding_matches_t03_source(
            linked_t02_activation, study, source_matrix_path,
        )
    ):
        raise ValueError("T-03 requires a verified linked T-02 Activation Record")
    if activation is not None and (not source_matrix_path or study not in {"A3", "A6"}):
        raise ValueError("T-03 requires a hash-linked A3/A6 T-02 matrix path")
    values = _numeric_matrix(matrix, rule_id="T-03")
    calculated_sensitivity = offset_sensitivity(matrix)
    if dict(sensitivity) != calculated_sensitivity:
        raise ValueError("T-03 sensitivity report does not describe this matrix")
    result = pd.DataFrame(
        np.log2(values + float(offset)),
        index=matrix.index.copy(),
        columns=matrix.columns.copy(),
    )
    activation_record = activation
    if activation_record is not None:
        activation_record = ActivationRecord(
            rule_id="T-03", rule_version=activation.rule_version,
            authorization=activation.authorization,
            parameters={**activation.parameters, "base": 2,
                        "offset": float(offset), "offset_source": offset_source},
            evidence={**activation.evidence, **dict(evidence or {}),
                      "source_matrix_path": str(source_matrix_path),
                      "source_matrix_sha256": sha256_file(source_matrix_path),
                      "source_study": study,
                      "source_study_key": {"A3": "A3", "A6": "A6_FPKM"}[study],
                      "source_study_accession": {
                          "A3": "GSE54456", "A6": "GSE67785",
                      }[study],
                      "t02_activation_record": (
                          linked_t02_activation.to_dict()
                          if linked_t02_activation is not None else None
                      ),
                      "activation_offset_sensitivity": activation.evidence.get("offset_sensitivity"),
                      "input_offset_sensitivity": dict(sensitivity)},
            active=True,
            verified_decision=activation.verified_decision,
            owner_decision_id=activation.owner_decision_id,
            linked_t02_activation=linked_t02_activation,
        )
        activation_record = _register_active_record(activation_record)
    return TransformationResult(result, activation_record)


def activate_t02(*, test_evidence: Mapping[str, object], set_b_exception: str) -> ActivationRecord:
    """Create an inactive T-02 proposal; verification must authorize activation."""
    _validate_test_evidence(test_evidence, "T-02")
    if not isinstance(set_b_exception, str) or not set_b_exception.strip():
        raise ValueError("T-02 activation requires the documented Set B exception")
    return ActivationRecord(
        rule_id="T-02", rule_version=rule_versions.rule_version("T-02"),
        authorization=_OWNER_AUTHORIZATION,
        parameters={"output_representation": "TPM",
                    "universe_policy": "uploaded_study_feature_universe"},
        evidence={"synthetic_test_results": dict(test_evidence),
                  "set_b_exception": set_b_exception.strip()},
        active=False,
    )


def activate_t03(
    *,
    test_evidence: Mapping[str, object],
    sensitivity_report: Mapping[str, object],
    t02_activation: ActivationRecord,
) -> ActivationRecord:
    """Create an inactive T-03 proposal; verified Set B/E-OFFSET is still required."""
    _validate_test_evidence(test_evidence, "T-03")
    if (not isinstance(t02_activation, ActivationRecord)
            or t02_activation.rule_id != "T-02" or t02_activation.active):
        raise ValueError("T-03 proposal requires a T-02 route proposal")
    if not isinstance(sensitivity_report, Mapping):
        raise ValueError("T-03 activation requires documented offset sensitivity")
    synthetic = sensitivity_report.get("synthetic")
    if (not isinstance(synthetic, Mapping)
            or not isinstance(synthetic.get("offsets"), Mapping)
            or len(synthetic["offsets"]) < 2 or "1.0" not in synthetic["offsets"]):
        raise ValueError("T-03 activation requires synthetic offset sensitivity")
    for study in ("A3", "A6"):
        study_evidence = sensitivity_report.get(study)
        if (not isinstance(study_evidence, Mapping)
                or not isinstance(study_evidence.get("matrix_sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", study_evidence["matrix_sha256"])
                or not isinstance(study_evidence.get("sensitivity"), Mapping)
                or not isinstance(study_evidence["sensitivity"].get("offsets"), Mapping)):
            raise ValueError(f"T-03 activation requires hash-linked {study} offset sensitivity")
    return ActivationRecord(
        rule_id="T-03", rule_version=rule_versions.rule_version("T-03"),
        authorization=_OWNER_AUTHORIZATION,
        parameters={"base": 2, "offset": 1.0,
                    "offset_source": "Owner-approved c=1 convention"},
        evidence={"synthetic_test_results": dict(test_evidence),
                  "offset_sensitivity": dict(sensitivity_report),
                  "t02_activation_record": t02_activation.to_dict()},
        active=False,
    )


def bind_verified_activation(
    proposal: ActivationRecord,
    decision: VerifiedRuleActivation,
) -> ActivationRecord:
    """Bind an inactive proposal to a rule activation verified from an Owner artifact."""
    if proposal.active:
        raise ValueError("activation proposal must be inactive")
    if not is_verified_rule_activation(decision):
        raise ValueError("rule activation Decision Artifact was not verified")
    if decision.rule_id != proposal.rule_id or decision.rule_version != proposal.rule_version:
        raise ValueError("verified activation rule/version does not match proposal")
    if decision.parameters != proposal.parameters:
        raise ValueError("verified activation parameters do not match proposal")
    if decision.rule_id == "T-03":
        verified_offsets = decision.evidence.get("e_offset_disposition", {}).get("offset_sensitivity")
        proposed_offsets = proposal.evidence.get("offset_sensitivity")
        if not isinstance(verified_offsets, Mapping) or proposed_offsets != verified_offsets:
            raise ValueError("verified E-OFFSET evidence does not match the T-03 proposal")
    return _register_active_record(ActivationRecord(
        rule_id=proposal.rule_id,
        rule_version=proposal.rule_version,
        authorization=proposal.authorization,
        parameters=dict(proposal.parameters),
        evidence={**proposal.evidence,
                  "synthetic_test_results": dict(decision.test_report_summary),
                  "test_report_path": decision.test_report_path,
                  "test_report_sha256": decision.test_report_sha256,
                  "activation_evidence": dict(decision.evidence)},
        limitations=proposal.limitations,
        active=True,
        verified_decision=decision,
        owner_decision_id=decision.owner_decision_id,
    ))


def _validate_test_evidence(test_evidence: Mapping[str, object], rule_id: str) -> None:
    if not isinstance(test_evidence, Mapping):
        raise ValueError(f"{rule_id} activation requires test evidence")
    required = {"command", "passed", "failed", "skipped"}
    if not required <= set(test_evidence):
        raise ValueError(f"{rule_id} test evidence must include {sorted(required)}")
    if (isinstance(test_evidence["passed"], bool)
            or not isinstance(test_evidence["passed"], int) or test_evidence["passed"] < 1
            or isinstance(test_evidence["failed"], bool) or test_evidence["failed"] != 0
            or isinstance(test_evidence["skipped"], bool) or test_evidence["skipped"] != 0):
        raise ValueError(f"{rule_id} activation requires passed tests and zero failures/skips")


def offset_sensitivity(matrix: pd.DataFrame, offsets=(0.1, 1.0, 10.0)) -> dict:
    """Compare candidate log2 offsets against c=1 without selecting a threshold.

    The set 0.1, 1, 10 is a proposed descriptive geometric spread, not a
    rule-approved set or a criterion for automatic activation.
    """
    values = _numeric_matrix(matrix, rule_id="T-03")
    if len(offsets) < 2:
        raise ValueError("sensitivity analysis requires at least two offsets")
    candidate_values = {}
    for candidate in offsets:
        if isinstance(candidate, bool) or not isinstance(candidate, (int, float)):
            raise ValueError("sensitivity offsets must be positive finite numbers")
        if not np.isfinite(candidate) or candidate <= 0:
            raise ValueError("sensitivity offsets must be positive finite numbers")
        candidate_values[float(candidate)] = np.log2(values + float(candidate))
    if 1.0 not in candidate_values:
        raise ValueError("descriptive offset set must include c=1 reference")
    reference = candidate_values[1.0]
    reports = {}
    for candidate, logged in candidate_values.items():
        delta = np.abs(logged - reference)
        reports[str(candidate)] = {
            "minimum_log2": float(logged.min()),
            "maximum_log2": float(logged.max()),
            "mean_log2": float(logged.mean()),
            "mean_absolute_delta_from_c1": float(delta.mean()),
            "maximum_absolute_delta_from_c1": float(delta.max()),
        }
    return {
        "offsets": reports,
        "proposed_descriptive_offsets": [float(x) for x in candidate_values],
        "reference_offset": 1.0,
        "method": "cellwise absolute log2 difference from c=1, summarized by mean and maximum",
        "interpretation": "descriptive only; no threshold, approval, or automatic selection",
    }
