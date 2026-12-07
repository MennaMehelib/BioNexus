"""Persistent, study-scoped N-02 activation records.

Records are individual create-once JSON files. A separate create-once
revocation file disables a record. This file-based mechanism detects accidental
changes but cannot prevent deletion or deliberate rewriting by an actor able to
modify the directory; it is not a signed ledger.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import uuid
from typing import Any

from .decisions import VerifiedRuleActivation, is_verified_rule_activation, verify_decisions
from .provenance import sha256_file
from .records import Outcome

SCHEMA_VERSION = "1.0"
_SHA256 = re.compile(r"\A[0-9a-f]{64}\Z", re.ASCII)
_STUDIES = {"A3": "GSE54456", "A6": "GSE67785"}


def study_key_for_study(study: str) -> str:
    if study in _STUDIES:
        return study
    for key, accession in _STUDIES.items():
        if accession == study:
            return key
    raise StudyActivationError("study is not an approved A3/A6 N-02 binding")


def study_accession_for_key(study_key: str) -> str:
    try:
        return _STUDIES[study_key]
    except KeyError as exc:
        raise StudyActivationError("study_key must be A3 or A6") from exc


class StudyActivationError(ValueError):
    """A study activation is missing, stale, altered, revoked, or out of scope."""


def _canonical(value: dict[str, Any]) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _record_digest(body: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(body)).hexdigest()


def _write_once(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        # Do not unlink a partially created record: its presence must fail closed.
        raise


def _verified_n02(artifact_path: Path, matrix_path: Path, metadata_path: Path, study: str):
    result = verify_decisions(
        artifact_path, matrix_path=matrix_path, metadata_path=metadata_path,
        declared_study=study,
    )
    decisions = result.decisions
    if (decisions is None or decisions.study != study or not result.records
            or result.records[0].outcome is not Outcome.PASS
            or result.records[0].evidence.get("decisions_verified") is not True
            or result.records[0].evidence.get("decisions_applied") is not False):
        raise StudyActivationError("Decision Artifact failed study/input verification")
    entries = [entry for entry in decisions.rule_activations if entry.rule_id == "N-02"]
    if len(entries) != 1 or not is_verified_rule_activation(entries[0]):
        raise StudyActivationError("exactly one verified N-02 activation entry is required")
    return decisions, entries[0], result


def create_n02_activation_record(
    record_path: str | Path,
    *,
    decision_artifact_path: str | Path,
    matrix_path: str | Path,
    metadata_path: str | Path,
    annotation_path: str | Path,
    study_key: str,
    revocation_record_path: str | Path,
    owner_approval_reference: str,
) -> dict[str, Any]:
    """Create a persistent activation record after re-verifying all bindings.

    This records rule activation only; it never invokes gene mapping.
    """
    if study_key not in _STUDIES:
        raise StudyActivationError("study_key must be A3 or A6")
    artifact = Path(decision_artifact_path).resolve()
    matrix = Path(matrix_path).resolve()
    metadata = Path(metadata_path).resolve()
    annotation = Path(annotation_path).resolve()
    revocation = Path(revocation_record_path).resolve()
    if not isinstance(owner_approval_reference, str) or not owner_approval_reference.strip():
        raise StudyActivationError("Owner approval reference is required")
    decisions, activation, _ = _verified_n02(artifact, matrix, metadata, _STUDIES[study_key])
    if owner_approval_reference.strip() != decisions.decision_id:
        raise StudyActivationError("Owner approval reference must match the verified root decision ID")
    matrix_sha = sha256_file(matrix)
    metadata_sha = sha256_file(metadata)
    annotation_sha = sha256_file(annotation)
    if annotation_sha != activation.parameters.get("annotation_sha256"):
        raise StudyActivationError("annotation file does not match the verified N-02 annotation hash")
    if activation.parameters.get("namespace") != "symbol":
        raise StudyActivationError("N-02 activation must use the approved symbol namespace")
    matrix_evidence_key = f"{study_key}_matrix_sha256"
    if activation.evidence["source_data_evidence"].get(matrix_evidence_key) != matrix_sha:
        raise StudyActivationError("study matrix is not the exact study matrix in N-02 evidence")
    if study_key == "A6":
        a6_refs = [ref for ref in activation.evidence.get("evidence_files", [])
                   if ref.get("source_key") == "A6_matrix_sha256"]
        if (len(a6_refs) != 1 or "fpkm" not in Path(a6_refs[0]["path"]).name.casefold()
                or "fpkm" not in matrix.name.casefold()):
            raise StudyActivationError("A6 N-02 activation must bind its FPKM matrix only")
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    body = {
        "schema_version": SCHEMA_VERSION,
        "activation_id": str(uuid.uuid4()),
        "rule_id": "N-02",
        "rule_version": activation.rule_version,
        "study": decisions.study,
        "study_key": study_key,
        "decision_artifact_path": str(artifact),
        "decision_artifact_sha256": sha256_file(artifact),
        "decision_id": decisions.decision_id,
        "activation_decision_id": activation.decision_id,
        "matrix_path": str(matrix),
        "matrix_sha256": matrix_sha,
        "metadata_path": str(metadata),
        "metadata_sha256": metadata_sha,
        "annotation_identity": activation.parameters["annotation_release"],
        "annotation_path": str(annotation),
        "annotation_sha256": annotation_sha,
        "revocation_record_path": str(revocation),
        "test_report_path": activation.test_report_path,
        "test_report_sha256": activation.test_report_sha256,
        "source_data_evidence": activation.evidence["source_data_evidence"],
        "owner_approval_reference": owner_approval_reference.strip(),
        "created_at": now,
    }
    payload = {**body, "record_sha256": _record_digest(body)}
    _write_once(Path(record_path), payload)
    return payload


def _load_hashed_record(path: Path, hash_key: str) -> dict[str, Any]:
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise StudyActivationError(f"duplicate key in activation/revocation record: {key}")
            result[key] = value
        return result

    try:
        payload = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise StudyActivationError(f"activation/revocation record unavailable or malformed: {path}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get(hash_key), str):
        raise StudyActivationError("activation/revocation record lacks its integrity digest")
    body = {key: value for key, value in payload.items() if key != hash_key}
    if _record_digest(body) != payload[hash_key]:
        raise StudyActivationError("activation/revocation record integrity digest mismatch")
    return payload


def revoke_n02_activation(
    activation_record_path: str | Path,
    revocation_record_path: str | Path,
    *,
    reason: str,
) -> dict[str, Any]:
    """Append a separate revocation record without rewriting the activation."""
    activation_path = Path(activation_record_path)
    activation = verify_n02_activation_record(activation_path)
    if Path(revocation_record_path).resolve() != Path(activation["revocation_record_path"]).resolve():
        raise StudyActivationError("revocation path differs from the path pinned by activation record")
    if not isinstance(reason, str) or not reason.strip():
        raise StudyActivationError("revocation reason is required")
    body = {
        "schema_version": SCHEMA_VERSION,
        "activation_id": activation.get("activation_id"),
        "activation_record_sha256": activation.get("record_sha256"),
        "study": activation.get("study"),
        "study_key": activation.get("study_key"),
        "reason": reason.strip(),
        "revoked_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }
    payload = {**body, "revocation_sha256": _record_digest(body)}
    _write_once(Path(revocation_record_path), payload)
    return payload


def verify_n02_activation_record(
    record_path: str | Path,
    *,
    revocation_record_path: str | Path | None = None,
    expected_study: str | None = None,
    expected_study_key: str | None = None,
) -> dict[str, Any]:
    """Re-verify the persisted record, current inputs, Owner artifact and revocation state."""
    record = _load_hashed_record(Path(record_path), "record_sha256")
    required = {
        "schema_version", "activation_id", "rule_id", "rule_version", "study", "study_key",
        "decision_artifact_path", "decision_artifact_sha256", "decision_id", "activation_decision_id",
        "matrix_path", "matrix_sha256", "metadata_path", "metadata_sha256", "annotation_identity",
        "annotation_path", "annotation_sha256", "revocation_record_path",
        "test_report_path", "test_report_sha256",
        "source_data_evidence", "owner_approval_reference", "created_at", "record_sha256",
    }
    if set(record) != required or record["schema_version"] != SCHEMA_VERSION or record["rule_id"] != "N-02":
        raise StudyActivationError("activation record schema or rule is invalid")
    if record["study_key"] not in _STUDIES or _STUDIES[record["study_key"]] != record["study"]:
        raise StudyActivationError("activation record study and study_key do not agree")
    if (not isinstance(record["owner_approval_reference"], str)
            or not record["owner_approval_reference"].strip()
            or not isinstance(record["annotation_identity"], str)
            or not record["annotation_identity"].strip()
            or any(not isinstance(record[key], str) or not _SHA256.fullmatch(record[key])
                   for key in ("decision_artifact_sha256", "matrix_sha256", "metadata_sha256",
                               "annotation_sha256", "test_report_sha256"))):
        raise StudyActivationError("activation record has invalid approval reference or hash fields")
    if expected_study is not None and expected_study != record["study"]:
        raise StudyActivationError("activation record belongs to a different study")
    if expected_study_key is not None and expected_study_key != record["study_key"]:
        raise StudyActivationError("activation record belongs to a different study key")
    if (not isinstance(record["revocation_record_path"], str)
            or not record["revocation_record_path"]):
        raise StudyActivationError("activation record lacks its pinned revocation path")
    expected_revocation = Path(record["revocation_record_path"]).resolve()
    if revocation_record_path is not None and Path(revocation_record_path).resolve() != expected_revocation:
        raise StudyActivationError("revocation path differs from the path pinned by activation record")
    revocation_record_path = expected_revocation
    if os.path.lexists(revocation_record_path):
        revocation = _load_hashed_record(Path(revocation_record_path), "revocation_sha256")
        if (revocation.get("activation_id") != record["activation_id"]
                or revocation.get("activation_record_sha256") != record["record_sha256"]
                or revocation.get("study") != record["study"]
                or revocation.get("study_key") != record["study_key"]):
            raise StudyActivationError("revocation record does not match activation record")
        raise StudyActivationError("N-02 activation has been revoked")
    artifact = Path(record["decision_artifact_path"])
    matrix = Path(record["matrix_path"])
    metadata = Path(record["metadata_path"])
    annotation = Path(record["annotation_path"])
    if sha256_file(artifact) != record["decision_artifact_sha256"]:
        raise StudyActivationError("Decision Artifact changed after activation")
    if sha256_file(matrix) != record["matrix_sha256"]:
        raise StudyActivationError("source matrix changed after activation")
    if sha256_file(metadata) != record["metadata_sha256"]:
        raise StudyActivationError("metadata changed after activation")
    if sha256_file(annotation) != record["annotation_sha256"]:
        raise StudyActivationError("annotation changed after activation")
    decisions, activation, _ = _verified_n02(artifact, matrix, metadata, record["study"])
    if (decisions.decision_id != record["decision_id"]
            or record["owner_approval_reference"] != decisions.decision_id
            or decisions.matrix_sha256 != record["matrix_sha256"]
            or decisions.metadata_sha256 != record["metadata_sha256"]
            or activation.decision_id != record["activation_decision_id"]
            or activation.rule_version != record["rule_version"]
            or activation.parameters.get("annotation_release") != record["annotation_identity"]
            or activation.parameters.get("annotation_sha256") != record["annotation_sha256"]
            or activation.evidence.get("source_data_evidence") != record["source_data_evidence"]
            or record["source_data_evidence"].get(f"{record['study_key']}_matrix_sha256")
               != record["matrix_sha256"]
            or activation.test_report_sha256 != record["test_report_sha256"]
            or activation.test_report_path != record["test_report_path"]):
        raise StudyActivationError("activation record no longer matches its verified artifact")
    if (record["study_key"] == "A6"
            and "fpkm" not in Path(record["matrix_path"]).name.casefold()):
        raise StudyActivationError("A6 activation record is not bound to an FPKM matrix path")
    return record
