"""Replayable Decision Artifact schema validation and hash pinning (G-04)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import weakref
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from . import rule_versions
from .provenance import sha256_file
from .records import AssessmentRecord, Outcome

RULE_ID = "G-04"
DECISION_CHECK_ID = "G-04.decision_artifact"
SCHEMA_VERSION = "1.0"
MAX_ARTIFACT_BYTES = 10 * 1024 * 1024  # 10 MiB bounded read ceiling
_CHUNK_SIZE = 65_536

ALLOWED_TARGET_FIELDS = frozenset({"condition", "tissue", "organism"})
ALLOWED_PROJECTION_MODES = frozenset({"whole_column", "value_map"})
ALLOWED_ORIENTATIONS = frozenset({"as_is", "transpose"})

_REQUIRED_TOP_KEYS = frozenset(
    {
        "schema_version",
        "decision_id",
        "status",
        "approved_by",
        "approved_at",
        "study",
        "inputs",
    }
)
_OPTIONAL_TOP_KEYS = frozenset(
    {
        "sample_id_mapping",
        "metadata_projections",
        "orientation_override",
        "rule_activations",
    }
)
_ALL_TOP_KEYS = _REQUIRED_TOP_KEYS | _OPTIONAL_TOP_KEYS
_INPUTS_KEYS = frozenset({"matrix_sha256", "metadata_sha256"})
_MAPPING_KEYS = frozenset({"decision_id", "pairs"})
_PAIR_KEYS = frozenset({"matrix_id", "metadata_id"})
_PROJECTION_WHOLE_KEYS = frozenset({"decision_id", "target_field", "source_column", "mode"})
_PROJECTION_MAP_KEYS = _PROJECTION_WHOLE_KEYS | {"value_map"}
_OVERRIDE_KEYS = frozenset({"decision_id", "orientation", "rationale"})

_ID_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z", re.ASCII)
_HEX64_RE = re.compile(r"\A[0-9a-f]{64}\Z", re.ASCII)
_TIMESTAMP_RE = re.compile(
    r"\A(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z\Z",
    re.ASCII,
)


@dataclass(frozen=True)
class VerifiedMapping:
    decision_id: str
    pairs: tuple[tuple[str, str], ...]

    def as_dict(self) -> dict[str, str]:
        return dict(self.pairs)


@dataclass(frozen=True)
class VerifiedProjection:
    decision_id: str
    target_field: str
    source_column: str
    mode: str
    value_map: tuple[tuple[str, str], ...] = ()

    def value_map_dict(self) -> dict[str, str]:
        return dict(self.value_map)


@dataclass(frozen=True)
class VerifiedOrientationOverride:
    decision_id: str
    orientation: str
    rationale: str


@dataclass(frozen=True)
class VerifiedDecisions:
    schema_version: str
    decision_id: str
    status: str
    approved_by: str
    approved_at: str
    study: str
    matrix_sha256: str
    metadata_sha256: str
    sample_id_mapping: VerifiedMapping | None = None
    metadata_projections: tuple[VerifiedProjection, ...] = ()
    orientation_override: VerifiedOrientationOverride | None = None
    rule_activations: tuple["VerifiedRuleActivation", ...] = ()


@dataclass(frozen=True)
class VerifiedRuleActivation:
    owner_decision_id: str
    decision_artifact_path: str
    decision_artifact_sha256: str
    decision_id: str
    rule_id: str
    rule_version: str
    parameters: dict
    test_report_path: str
    test_report_sha256: str
    test_report_summary: dict
    evidence: dict

    def to_dict(self) -> dict:
        return {
            "owner_decision_id": self.owner_decision_id,
            "decision_artifact_path": self.decision_artifact_path,
            "decision_artifact_sha256": self.decision_artifact_sha256,
            "decision_id": self.decision_id,
            "rule_id": self.rule_id,
            "rule_version": self.rule_version,
            "parameters": dict(self.parameters),
            "test_report_path": self.test_report_path,
            "test_report_sha256": self.test_report_sha256,
            "test_report_summary": dict(self.test_report_summary),
            "evidence": dict(self.evidence),
        }


_VERIFIED_ACTIVATION_REFS: dict[int, tuple[weakref.ref, str]] = {}


def _activation_fingerprint(value: VerifiedRuleActivation) -> str:
    payload = json.dumps(value.to_dict(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _register_activation(value: VerifiedRuleActivation) -> VerifiedRuleActivation:
    oid = id(value)
    ref = weakref.ref(value, lambda r, key=oid: _VERIFIED_ACTIVATION_REFS.pop(key, None))
    _VERIFIED_ACTIVATION_REFS[oid] = (ref, _activation_fingerprint(value))
    return value


def is_verified_rule_activation(value: object) -> bool:
    if not isinstance(value, VerifiedRuleActivation):
        return False
    entry = _VERIFIED_ACTIVATION_REFS.get(id(value))
    if not (entry and entry[0]() is value and entry[1] == _activation_fingerprint(value)):
        return False
    try:
        if sha256_file(value.decision_artifact_path) != value.decision_artifact_sha256:
            return False
        if sha256_file(value.test_report_path) != value.test_report_sha256:
            return False
        for key in ("set_b_disposition", "e_offset_disposition"):
            disposition = value.evidence.get(key)
            if isinstance(disposition, dict):
                if sha256_file(disposition["path"]) != disposition["sha256"]:
                    return False
        for ref in value.evidence.get("evidence_files", ()):
            if sha256_file(ref["path"]) != ref["sha256"]:
                return False
    except (OSError, KeyError, TypeError):
        return False
    return True


@dataclass(frozen=True)
class DecisionResult:
    decisions: VerifiedDecisions | None
    records: tuple[AssessmentRecord, ...]


_VERIFIED_MAPPING_REFS: dict[int, weakref.ref[VerifiedMapping]] = {}


def _cleanup_verified_mapping(ref: weakref.ref[VerifiedMapping], oid: int) -> None:
    if _VERIFIED_MAPPING_REFS.get(oid) is ref:
        _VERIFIED_MAPPING_REFS.pop(oid, None)


def _register_verified_mapping(mapping: VerifiedMapping) -> VerifiedMapping:
    obj_id = id(mapping)
    _VERIFIED_MAPPING_REFS[obj_id] = weakref.ref(
        mapping,
        lambda r, oid=obj_id: _cleanup_verified_mapping(r, oid),
    )
    return mapping


def is_verified_mapping(value: object) -> bool:
    """Return True iff ``value`` is a live ``VerifiedMapping`` registered by ``_validate_mapping()``.

    Instances are registered internally during ``_validate_mapping()`` when
    ``verify_decisions()`` builds a ``VerifiedMapping``. This is an in-process
    construction/provenance guard, not a security boundary.
    """
    if not isinstance(value, VerifiedMapping):
        return False
    ref = _VERIFIED_MAPPING_REFS.get(id(value))
    return ref is not None and ref() is value


_VERIFIED_OVERRIDE_REFS: dict[int, weakref.ref[VerifiedOrientationOverride]] = {}


def _cleanup_verified_override(
    ref: weakref.ref[VerifiedOrientationOverride], oid: int
) -> None:
    if _VERIFIED_OVERRIDE_REFS.get(oid) is ref:
        _VERIFIED_OVERRIDE_REFS.pop(oid, None)


def _register_verified_override(
    override: VerifiedOrientationOverride,
) -> VerifiedOrientationOverride:
    obj_id = id(override)
    _VERIFIED_OVERRIDE_REFS[obj_id] = weakref.ref(
        override,
        lambda r, oid=obj_id: _cleanup_verified_override(r, oid),
    )
    return override


def is_verified_orientation_override(value: object) -> bool:
    """Return True iff ``value`` is a live ``VerifiedOrientationOverride`` registered by ``_validate_override()``.

    Instances are registered internally during ``_validate_override()`` when
    ``verify_decisions()`` builds a ``VerifiedOrientationOverride``. This is an
    in-process construction/provenance guard, not a security boundary.
    """
    if not isinstance(value, VerifiedOrientationOverride):
        return False
    ref = _VERIFIED_OVERRIDE_REFS.get(id(value))
    return ref is not None and ref() is value


_VERIFIED_PROJECTION_REFS: dict[int, weakref.ref[VerifiedProjection]] = {}


def _cleanup_verified_projection(
    ref: weakref.ref[VerifiedProjection], oid: int
) -> None:
    if _VERIFIED_PROJECTION_REFS.get(oid) is ref:
        _VERIFIED_PROJECTION_REFS.pop(oid, None)


def _register_verified_projection(
    projection: VerifiedProjection,
) -> VerifiedProjection:
    obj_id = id(projection)
    _VERIFIED_PROJECTION_REFS[obj_id] = weakref.ref(
        projection,
        lambda r, oid=obj_id: _cleanup_verified_projection(r, oid),
    )
    return projection


def is_verified_projection(value: object) -> bool:
    """Return True iff ``value`` is a live ``VerifiedProjection`` registered by ``_validate_projections()``.

    Instances are registered internally during ``_validate_projections()`` when
    ``verify_decisions()`` builds ``VerifiedProjection`` instances. This is an
    in-process construction/provenance guard, not a security boundary.
    """
    if not isinstance(value, VerifiedProjection):
        return False
    ref = _VERIFIED_PROJECTION_REFS.get(id(value))
    return ref is not None and ref() is value


class _DuplicateKeyError(Exception):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


class _InvalidConstantError(Exception):
    def __init__(self, token: str) -> None:
        super().__init__(token)
        self.token = token


def _strict_object_pairs_hook(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj: dict[str, object] = {}
    for key, value in pairs:
        if key in obj:
            raise _DuplicateKeyError(key)
        obj[key] = value
    return obj


def _reject_json_constant(token: str) -> object:
    raise _InvalidConstantError(token)


def _make_record(
    scope: str,
    outcome: Outcome,
    evidence: dict,
    basis: str,
) -> AssessmentRecord:
    return AssessmentRecord(
        check_id=DECISION_CHECK_ID,
        rule_id="G-04",
        rule_version=rule_versions.rule_version("G-04"),
        scope=scope,
        outcome=outcome,
        evidence=evidence,
        confidence=None,
        limitations=(),
        decision_basis=basis,
    )


def _blocked(
    scope: str,
    reason: str,
    basis: str,
    **extra_evidence: object,
) -> DecisionResult:
    evidence: dict[str, object] = {
        "decisions_applied": False,
        "decisions_verified": False,
        "scientific_processing": "not_performed",
        "reason": reason,
    }
    evidence.update(extra_evidence)
    return DecisionResult(
        decisions=None,
        records=(_make_record(scope, Outcome.BLOCKED, evidence, basis),),
    )


def _validate_path_arg(value: object, name: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, (str, os.PathLike)):
        raw = os.fspath(value)
        if not isinstance(raw, str):
            raise TypeError(f"{name} must decode to str")
        return raw
    raise TypeError(f"{name} must be a path-like object or None, got {type(value).__name__}")


def _is_nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\x00" not in value


def _validate_timestamp(value: object) -> bool:
    if not isinstance(value, str):
        return False
    m = _TIMESTAMP_RE.fullmatch(value)
    if m is None:
        return False
    year, month, day, hour, minute, second = (int(part) for part in m.groups())
    try:
        datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    except ValueError:
        return False
    return True


def _validate_root_id(value: object) -> bool:
    return isinstance(value, str) and _ID_RE.fullmatch(value) is not None


def _validate_nested_id(
    value: object,
    root_id: str,
    seen_ids: set[str],
    location: str,
) -> str | None:
    if not isinstance(value, str) or _ID_RE.fullmatch(value) is None:
        return f"invalid_nested_id:{location}"
    prefix = f"{root_id}."
    if not value.startswith(prefix):
        return f"foreign_namespace:{location}"
    local = value[len(prefix):]
    if _ID_RE.fullmatch(local) is None:
        return f"invalid_nested_local_id:{location}"
    if value in seen_ids:
        return f"duplicate_id:{location}"
    seen_ids.add(value)
    return None


def _extract_known_ids(data: dict[str, object]) -> dict[str, object]:
    info: dict[str, object] = {}
    root_id = data.get("decision_id")
    if isinstance(root_id, str):
        info["decision_id"] = root_id
    nested: list[str] = []
    mapping = data.get("sample_id_mapping")
    if isinstance(mapping, dict) and isinstance(mapping.get("decision_id"), str):
        nested.append(mapping["decision_id"])
    projections = data.get("metadata_projections")
    if isinstance(projections, list):
        for item in projections:
            if isinstance(item, dict) and isinstance(item.get("decision_id"), str):
                nested.append(item["decision_id"])
    override = data.get("orientation_override")
    if isinstance(override, dict) and isinstance(override.get("decision_id"), str):
        nested.append(override["decision_id"])
    if nested:
        info["nested_decision_ids"] = nested
    return info


def _read_bounded_bytes(path_str: str) -> tuple[bytes | None, str | None, str | None]:
    if not path_str.strip():
        return None, "missing_artifact_path", "decision artifact path is empty"
    if "\x00" in path_str:
        return None, "invalid_artifact_path", "decision artifact path contains NUL byte"
    total = 0
    chunks: list[bytes] = []
    try:
        with open(path_str, "rb") as f:
            while True:
                chunk = f.read(_CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ARTIFACT_BYTES:
                    return (
                        None,
                        "artifact_too_large",
                        f"decision artifact exceeds {MAX_ARTIFACT_BYTES} byte limit",
                    )
                chunks.append(chunk)
    except OSError as exc:
        return None, "artifact_read_error", f"decision artifact unreadable ({type(exc).__name__})"
    raw = b"".join(chunks)
    if not raw:
        return None, "empty_artifact", "decision artifact is empty"
    return raw, None, None


def _validate_mapping(
    raw_mapping: object,
    root_id: str,
    seen_ids: set[str],
) -> tuple[VerifiedMapping | None, tuple[str, str] | None]:
    if not isinstance(raw_mapping, dict):
        return None, ("invalid_sample_id_mapping", "sample_id_mapping must be an object")
    if set(raw_mapping) != _MAPPING_KEYS:
        return None, (
            "invalid_sample_id_mapping",
            "sample_id_mapping must contain exact keys decision_id and pairs",
        )
    id_err = _validate_nested_id(
        raw_mapping["decision_id"], root_id, seen_ids, "sample_id_mapping"
    )
    if id_err is not None:
        reason = "duplicate_decision_id" if id_err.startswith("duplicate_id:") else "invalid_nested_decision_id"
        return None, (reason, f"invalid sample_id_mapping decision_id ({id_err})")
    pairs_raw = raw_mapping["pairs"]
    if not isinstance(pairs_raw, list) or not pairs_raw:
        return None, ("invalid_sample_id_mapping", "sample_id_mapping pairs must be a non-empty list")

    matrix_seen: set[str] = set()
    meta_seen: set[str] = set()
    parsed_pairs: list[tuple[str, str]] = []
    for idx, entry in enumerate(pairs_raw):
        if not isinstance(entry, dict) or set(entry) != _PAIR_KEYS:
            return None, (
                "invalid_sample_id_mapping",
                f"sample_id_mapping pairs[{idx}] must contain exact keys matrix_id and metadata_id",
            )
        matrix_id = entry["matrix_id"]
        metadata_id = entry["metadata_id"]
        if not _is_nonempty_str(matrix_id) or not _is_nonempty_str(metadata_id):
            return None, (
                "invalid_sample_id_mapping",
                f"sample_id_mapping pairs[{idx}] IDs must be non-empty strings",
            )
        if matrix_id in matrix_seen:
            return None, (
                "invalid_sample_id_mapping",
                f"duplicate matrix_id {matrix_id!r} in sample_id_mapping",
            )
        if metadata_id in meta_seen:
            return None, (
                "invalid_sample_id_mapping",
                f"duplicate metadata_id {metadata_id!r} in sample_id_mapping",
            )
        matrix_seen.add(matrix_id)
        meta_seen.add(metadata_id)
        parsed_pairs.append((matrix_id, metadata_id))

    parsed_pairs.sort()
    return _register_verified_mapping(
        VerifiedMapping(
            decision_id=raw_mapping["decision_id"],  # type: ignore[arg-type]
            pairs=tuple(parsed_pairs),
        )
    ), None


def _validate_projections(
    raw_projections: object,
    root_id: str,
    seen_ids: set[str],
) -> tuple[tuple[VerifiedProjection, ...] | None, tuple[str, str] | None]:
    if not isinstance(raw_projections, list) or not raw_projections:
        return None, (
            "invalid_metadata_projection",
            "metadata_projections must be a non-empty list",
        )

    seen_targets: set[str] = set()
    parsed: list[VerifiedProjection] = []
    for idx, entry in enumerate(raw_projections):
        if not isinstance(entry, dict):
            return None, (
                "invalid_metadata_projection",
                f"metadata_projections[{idx}] must be an object",
            )
        if not _PROJECTION_WHOLE_KEYS <= set(entry):
            return None, (
                "invalid_metadata_projection",
                f"metadata_projections[{idx}] missing required keys",
            )
        id_err = _validate_nested_id(
            entry["decision_id"], root_id, seen_ids, f"metadata_projections[{idx}]"
        )
        if id_err is not None:
            reason = "duplicate_decision_id" if id_err.startswith("duplicate_id:") else "invalid_nested_decision_id"
            return None, (
                reason,
                f"invalid metadata_projections[{idx}] decision_id ({id_err})",
            )
        target = entry["target_field"]
        if not isinstance(target, str) or target not in ALLOWED_TARGET_FIELDS:
            return None, (
                "invalid_metadata_projection",
                f"metadata_projections[{idx}] unsupported target_field {target!r}",
            )
        if target in seen_targets:
            return None, (
                "conflicting_metadata_projections",
                f"duplicate projection target_field {target!r}",
            )
        seen_targets.add(target)

        source_col = entry["source_column"]
        if not _is_nonempty_str(source_col):
            return None, (
                "invalid_metadata_projection",
                f"metadata_projections[{idx}] source_column must be a non-empty string",
            )

        mode = entry["mode"]
        if not isinstance(mode, str) or mode not in ALLOWED_PROJECTION_MODES:
            return None, (
                "invalid_metadata_projection",
                f"metadata_projections[{idx}] unsupported mode {mode!r}",
            )

        if mode == "whole_column":
            if set(entry) != _PROJECTION_WHOLE_KEYS:
                return None, (
                    "invalid_metadata_projection",
                    f"metadata_projections[{idx}] whole_column mode forbids extra keys including value_map",
                )
            vmap_tuple: tuple[tuple[str, str], ...] = ()
        else:
            if set(entry) != _PROJECTION_MAP_KEYS:
                return None, (
                    "invalid_metadata_projection",
                    f"metadata_projections[{idx}] value_map mode requires exact keys including value_map",
                )
            raw_vmap = entry["value_map"]
            if not isinstance(raw_vmap, dict) or not raw_vmap:
                return None, (
                    "invalid_metadata_projection",
                    f"metadata_projections[{idx}] value_map must be a non-empty object",
                )
            items: list[tuple[str, str]] = []
            for raw_key, canon_val in raw_vmap.items():
                if not _is_nonempty_str(raw_key) or not _is_nonempty_str(canon_val):
                    return None, (
                        "invalid_metadata_projection",
                        f"metadata_projections[{idx}] value_map entries must be non-empty strings",
                    )
                items.append((raw_key, canon_val))
            items.sort(key=lambda pair: pair[0])
            vmap_tuple = tuple(items)

        parsed.append(
            VerifiedProjection(
                decision_id=entry["decision_id"],  # type: ignore[arg-type]
                target_field=target,
                source_column=source_col,  # type: ignore[arg-type]
                mode=mode,
                value_map=vmap_tuple,
            )
        )

    parsed.sort(key=lambda item: item.target_field)
    return tuple(_register_verified_projection(item) for item in parsed), None


def _validate_override(
    raw_override: object,
    root_id: str,
    seen_ids: set[str],
) -> tuple[VerifiedOrientationOverride | None, tuple[str, str] | None]:
    if not isinstance(raw_override, dict):
        return None, ("invalid_orientation_override", "orientation_override must be an object")
    if set(raw_override) != _OVERRIDE_KEYS:
        return None, (
            "invalid_orientation_override",
            "orientation_override must contain exact keys decision_id, orientation, and rationale",
        )
    id_err = _validate_nested_id(
        raw_override["decision_id"], root_id, seen_ids, "orientation_override"
    )
    if id_err is not None:
        reason = "duplicate_decision_id" if id_err.startswith("duplicate_id:") else "invalid_nested_decision_id"
        return None, (reason, f"invalid orientation_override decision_id ({id_err})")
    orientation = raw_override["orientation"]
    if not isinstance(orientation, str) or orientation not in ALLOWED_ORIENTATIONS:
        return None, (
            "invalid_orientation_override",
            f"unsupported orientation value {orientation!r}",
        )
    rationale = raw_override["rationale"]
    if not _is_nonempty_str(rationale):
        return None, (
            "invalid_orientation_override",
            "orientation_override rationale must be a non-empty string",
        )
    return _register_verified_override(
        VerifiedOrientationOverride(
            decision_id=raw_override["decision_id"],  # type: ignore[arg-type]
            orientation=orientation,
            rationale=rationale,  # type: ignore[arg-type]
        )
    ), None


def _validate_rule_activations(
    raw_values: object,
    *,
    owner_decision_id: str,
    artifact_path: str,
    artifact_sha256: str,
    seen_ids: set[str],
) -> tuple[tuple[VerifiedRuleActivation, ...] | None, tuple[str, str] | None]:
    """Verify rule authorization, parameters, test report and required dispositions."""
    if not isinstance(raw_values, list):
        return None, ("invalid_rule_activations", "rule_activations must be an array")
    verified: list[VerifiedRuleActivation] = []
    seen_rules: set[str] = set()
    artifact_dir = Path(artifact_path).resolve().parent
    for index, item in enumerate(raw_values):
        if not isinstance(item, dict) or set(item) != {
            "decision_id", "rule_id", "rule_version", "parameters",
            "test_report", "evidence",
        }:
            return None, ("invalid_rule_activation", f"rule_activations[{index}] has an invalid key set")
        decision_id = item["decision_id"]
        if not _validate_root_id(decision_id) or decision_id in seen_ids:
            return None, ("invalid_rule_activation_id", f"rule_activations[{index}] has an invalid or duplicate decision_id")
        seen_ids.add(decision_id)
        rule_id = item["rule_id"]
        version = item["rule_version"]
        if (rule_id not in {"T-02", "T-03", "N-01", "N-02"}
                or not isinstance(version, str)
                or version != rule_versions.rule_version(rule_id)):
            return None, ("invalid_rule_activation_rule", f"rule_activations[{index}] has unsupported rule/version")
        if rule_id in seen_rules:
            return None, ("duplicate_rule_activation", f"rule_activations contains duplicate {rule_id} entries")
        seen_rules.add(rule_id)
        params = item["parameters"]
        evidence = item["evidence"]
        verified_evidence = dict(evidence) if isinstance(evidence, dict) else {}
        report = item["test_report"]
        if not isinstance(params, dict) or not isinstance(evidence, dict) or not evidence:
            return None, ("invalid_rule_activation_evidence", f"rule_activations[{index}] requires parameters and evidence objects")
        if not isinstance(report, dict) or set(report) != {"path", "sha256"}:
            return None, ("invalid_test_report_reference", f"rule_activations[{index}] test_report must contain path and sha256")
        report_path_value, expected_sha = report["path"], report["sha256"]
        if (not isinstance(report_path_value, str) or not report_path_value.strip()
                or not isinstance(expected_sha, str) or _HEX64_RE.fullmatch(expected_sha) is None):
            return None, ("invalid_test_report_reference", f"rule_activations[{index}] test report reference is malformed")
        report_path = Path(report_path_value)
        if not report_path.is_absolute():
            report_path = artifact_dir / report_path
        try:
            if report_path.stat().st_size > MAX_ARTIFACT_BYTES:
                return None, ("test_report_too_large", f"rule_activations[{index}] test report exceeds the bounded read limit")
            actual_sha = sha256_file(report_path)
            report_bytes = report_path.read_bytes()
        except OSError:
            return None, ("test_report_unavailable", f"rule_activations[{index}] test report cannot be read")
        if actual_sha != expected_sha:
            return None, ("test_report_hash_mismatch", f"rule_activations[{index}] test report SHA-256 does not match")
        try:
            report_payload = json.loads(report_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, ("invalid_test_report", f"rule_activations[{index}] test report must be UTF-8 JSON")
        if (not isinstance(report_payload, dict)
                or not isinstance(report_payload.get("command"), str)
                or not isinstance(report_payload.get("passed"), int)
                or isinstance(report_payload.get("passed"), bool)
                or report_payload.get("passed", 0) < 1
                or report_payload.get("failed") != 0
                or report_payload.get("skipped") != 0):
            return None, ("test_report_not_passing", f"rule_activations[{index}] test report must document passed tests and zero failures/skips")

        if rule_id == "T-02":
            if (set(params) != {"output_representation", "universe_policy"}
                    or params.get("output_representation") != "TPM"
                    or params.get("universe_policy") != "uploaded_study_feature_universe"
                    or set(evidence) != {"set_b_disposition"}
                    or evidence["set_b_disposition"] != "owner_approved_exception_documented"):
                return None, ("t02_activation_prerequisite_missing", "T-02 requires its exact parameters and documented Owner-approved Set B exception")
        elif rule_id == "T-03":
            if (set(params) != {"base", "offset", "offset_source"}
                    or params.get("base") != 2 or params.get("offset") != 1.0
                    or params.get("offset_source") != "Owner-approved c=1 convention"
                    or set(evidence) != {"set_b_disposition", "e_offset_disposition"}):
                return None, ("t03_activation_prerequisite_missing", "T-03 requires exact c=1 parameters and explicit Set B and E-OFFSET dispositions")
            for key in ("set_b_disposition", "e_offset_disposition"):
                disposition = evidence[key]
                if (not isinstance(disposition, dict)
                        or set(disposition) != {"status", "path", "sha256"}
                        or disposition.get("status") != "verified"
                        or not isinstance(disposition.get("path"), str)
                        or not isinstance(disposition.get("sha256"), str)
                        or _HEX64_RE.fullmatch(disposition["sha256"]) is None):
                    return None, ("t03_activation_evidence_missing", f"T-03 {key} must cite a verified evidence file and SHA-256")
                evidence_path = Path(disposition["path"])
                if not evidence_path.is_absolute():
                    evidence_path = artifact_dir / evidence_path
                try:
                    if sha256_file(evidence_path) != disposition["sha256"]:
                        return None, ("t03_activation_evidence_hash_mismatch", f"T-03 {key} evidence SHA-256 does not match")
                except OSError:
                    return None, ("t03_activation_evidence_unavailable", f"T-03 {key} evidence file cannot be read")
                normalized_disposition = {**disposition, "path": str(evidence_path.resolve())}
                if key == "e_offset_disposition":
                    try:
                        payload = json.loads(evidence_path.read_text(encoding="utf-8"))
                    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                        return None, ("t03_offset_evidence_invalid", "T-03 E-OFFSET evidence must be readable UTF-8 JSON")
                    sensitivity = payload.get("offset_sensitivity") if isinstance(payload, dict) else None
                    if (not isinstance(sensitivity, dict)
                            or not isinstance(sensitivity.get("synthetic"), dict)
                            or not isinstance(sensitivity.get("A3"), dict)
                            or not isinstance(sensitivity.get("A6"), dict)
                            or "1.0" not in sensitivity["synthetic"].get("offsets", {})):
                        return None, ("t03_offset_evidence_invalid", "T-03 E-OFFSET evidence must include synthetic, A3 and A6 sensitivity evidence")
                    normalized_disposition["offset_sensitivity"] = sensitivity
                verified_evidence[key] = normalized_disposition
        elif rule_id in {"N-01", "N-02"}:
            expected_namespace = "ensembl_gene" if rule_id == "N-01" else "symbol"
            if (set(params) != {"annotation_release", "annotation_sha256", "namespace"}
                    or not isinstance(params.get("annotation_release"), str)
                    or not params["annotation_release"].strip()
                    or not isinstance(params.get("annotation_sha256"), str)
                    or _HEX64_RE.fullmatch(params["annotation_sha256"]) is None
                    or params.get("namespace") != expected_namespace
                    or set(evidence) != {"source_data_evidence", "evidence_files"}
                    or not isinstance(evidence.get("source_data_evidence"), dict)
                    or set(evidence["source_data_evidence"]) != {
                        "A3_matrix_sha256", "A6_matrix_sha256",
                        "A3_mapping_report_sha256", "A6_mapping_report_sha256",
                    }
                    or any(not isinstance(v, str) or _HEX64_RE.fullmatch(v) is None
                           for v in evidence["source_data_evidence"].values())):
                return None, ("gene_mapping_activation_prerequisite_missing", f"{rule_id} requires the pinned namespace and A3/A6 evidence hashes")
            refs = evidence["evidence_files"]
            source_hashes = evidence["source_data_evidence"]
            if not isinstance(refs, list) or len(refs) != 4:
                return None, ("gene_mapping_evidence_missing", f"{rule_id} requires four hash-verified A3/A6 evidence files")
            verified_evidence["evidence_files"] = []
            referenced_source_keys: set[str] = set()
            for ref in refs:
                if (not isinstance(ref, dict) or set(ref) != {"source_key", "path", "sha256"}
                        or not isinstance(ref.get("source_key"), str)
                        or ref.get("source_key") not in source_hashes
                        or ref.get("source_key") in referenced_source_keys
                        or not isinstance(ref.get("path"), str)
                        or not isinstance(ref.get("sha256"), str)
                        or _HEX64_RE.fullmatch(ref["sha256"]) is None):
                    return None, ("gene_mapping_evidence_missing", f"{rule_id} evidence file reference is malformed")
                source_key = ref["source_key"]
                referenced_source_keys.add(source_key)
                if ref["sha256"] != source_hashes[source_key]:
                    return None, ("gene_mapping_evidence_hash_mismatch", f"{rule_id} {source_key} hash differs from its source-data evidence declaration")
                evidence_path = Path(ref["path"])
                if not evidence_path.is_absolute():
                    evidence_path = artifact_dir / evidence_path
                try:
                    if sha256_file(evidence_path) != ref["sha256"]:
                        return None, ("gene_mapping_evidence_hash_mismatch", f"{rule_id} evidence file SHA-256 does not match")
                except OSError:
                    return None, ("gene_mapping_evidence_unavailable", f"{rule_id} evidence file cannot be read")
                verified_evidence.setdefault("evidence_files", []).append(
                    {**ref, "path": str(evidence_path.resolve())}
                )
            if referenced_source_keys != set(source_hashes):
                return None, ("gene_mapping_evidence_missing", f"{rule_id} evidence files do not cover every declared source-data hash")

        verified.append(_register_activation(VerifiedRuleActivation(
            owner_decision_id=owner_decision_id,
            decision_artifact_path=str(Path(artifact_path).resolve()),
            decision_artifact_sha256=artifact_sha256,
            decision_id=decision_id,
            rule_id=rule_id,
            rule_version=version,
            parameters=dict(params),
            test_report_path=str(report_path.resolve()),
            test_report_sha256=actual_sha,
            test_report_summary=dict(report_payload),
            evidence=verified_evidence,
        )))
    return tuple(verified), None


def verify_decisions(
    path: str | os.PathLike[str] | None,
    *,
    matrix_path: str | os.PathLike[str] | None,
    metadata_path: str | os.PathLike[str] | None,
    declared_study: str | None,
) -> DecisionResult:
    """Validate and pin a Decision Artifact against declared study and raw input hashes."""
    artifact_str = _validate_path_arg(path, "path")
    matrix_str = _validate_path_arg(matrix_path, "matrix_path")
    metadata_str = _validate_path_arg(metadata_path, "metadata_path")
    if declared_study is not None and not isinstance(declared_study, str):
        raise TypeError(
            f"declared_study must be str or None, got {type(declared_study).__name__}"
        )

    if artifact_str is None:
        return _blocked(
            "<missing_decision_artifact>",
            "missing_artifact_path",
            "decision artifact path is missing",
        )

    scope = artifact_str if artifact_str.strip() else "<missing_decision_artifact>"
    raw_bytes, read_reason, read_basis = _read_bounded_bytes(artifact_str)
    if raw_bytes is None:
        assert read_reason is not None and read_basis is not None
        return _blocked(scope, read_reason, read_basis)

    artifact_sha256 = hashlib.sha256(raw_bytes).hexdigest()

    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return _blocked(
            scope,
            "invalid_utf8",
            f"decision artifact is not valid UTF-8 ({exc})",
            artifact_sha256=artifact_sha256,
        )

    if not text.strip():
        return _blocked(
            scope,
            "empty_artifact",
            "decision artifact contains only whitespace",
            artifact_sha256=artifact_sha256,
        )

    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_strict_object_pairs_hook,
            parse_constant=_reject_json_constant,
        )
    except _DuplicateKeyError as exc:
        return _blocked(
            scope,
            "duplicate_json_key",
            f"decision artifact contains duplicate JSON key {exc.key!r}",
            artifact_sha256=artifact_sha256,
            duplicate_key=exc.key,
        )
    except _InvalidConstantError as exc:
        return _blocked(
            scope,
            "malformed_json",
            f"decision artifact contains invalid JSON constant {exc.token!r}",
            artifact_sha256=artifact_sha256,
        )
    except json.JSONDecodeError as exc:
        return _blocked(
            scope,
            "malformed_json",
            f"decision artifact is not valid JSON ({exc.msg})",
            artifact_sha256=artifact_sha256,
        )
    except RecursionError:
        return _blocked(
            scope,
            "json_nesting_too_deep",
            "decision artifact JSON nesting exceeds recursion limit",
            artifact_sha256=artifact_sha256,
        )

    if not isinstance(parsed, dict):
        return _blocked(
            scope,
            "root_not_object",
            "decision artifact root must be a JSON object",
            artifact_sha256=artifact_sha256,
        )

    id_info = _extract_known_ids(parsed)
    keys = set(parsed)
    missing_keys = sorted(_REQUIRED_TOP_KEYS - keys)
    if missing_keys:
        return _blocked(
            scope,
            "missing_required_fields",
            f"decision artifact missing required field(s): {missing_keys}",
            artifact_sha256=artifact_sha256,
            missing_fields=missing_keys,
            **id_info,
        )
    unknown_keys = sorted(keys - _ALL_TOP_KEYS)
    if unknown_keys:
        return _blocked(
            scope,
            "unknown_top_level_fields",
            f"decision artifact contains unsupported field(s): {unknown_keys}",
            artifact_sha256=artifact_sha256,
            unknown_fields=unknown_keys,
            **id_info,
        )

    schema_version = parsed["schema_version"]
    if not isinstance(schema_version, str) or schema_version != SCHEMA_VERSION:
        return _blocked(
            scope,
            "invalid_schema_version",
            f"unsupported decision artifact schema_version {schema_version!r}; expected {SCHEMA_VERSION!r}",
            artifact_sha256=artifact_sha256,
            **id_info,
        )

    root_id = parsed["decision_id"]
    if not _validate_root_id(root_id):
        return _blocked(
            scope,
            "invalid_decision_id",
            f"invalid root decision_id {root_id!r}",
            artifact_sha256=artifact_sha256,
            **id_info,
        )

    status = parsed["status"]
    if not isinstance(status, str) or status != "approved":
        return _blocked(
            scope,
            "unapproved_status",
            f"decision artifact status must be 'approved', got {status!r}",
            artifact_sha256=artifact_sha256,
            **id_info,
        )

    approved_by = parsed["approved_by"]
    if not _is_nonempty_str(approved_by):
        return _blocked(
            scope,
            "invalid_approved_by",
            "decision artifact approved_by must be a non-empty string",
            artifact_sha256=artifact_sha256,
            **id_info,
        )

    approved_at = parsed["approved_at"]
    if not _validate_timestamp(approved_at):
        return _blocked(
            scope,
            "invalid_timestamp",
            f"decision artifact approved_at must be RFC3339 UTC YYYY-MM-DDTHH:MM:SSZ, got {approved_at!r}",
            artifact_sha256=artifact_sha256,
            **id_info,
        )

    artifact_study = parsed["study"]
    if not _is_nonempty_str(artifact_study):
        return _blocked(
            scope,
            "invalid_study",
            "decision artifact study must be a non-empty string",
            artifact_sha256=artifact_sha256,
            **id_info,
        )

    if declared_study is None or not declared_study.strip():
        return _blocked(
            scope,
            "blank_declared_study",
            "declared study is missing or blank; cannot bind decision artifact",
            artifact_sha256=artifact_sha256,
            artifact_study=artifact_study,
            **id_info,
        )

    if artifact_study != declared_study:
        return _blocked(
            scope,
            "declared_study_mismatch",
            f"decision artifact study {artifact_study!r} does not match declared study {declared_study!r}",
            artifact_sha256=artifact_sha256,
            artifact_study=artifact_study,
            declared_study=declared_study,
            **id_info,
        )

    raw_inputs = parsed["inputs"]
    if not isinstance(raw_inputs, dict) or set(raw_inputs) != _INPUTS_KEYS:
        return _blocked(
            scope,
            "invalid_inputs_section",
            "decision artifact inputs must contain exact keys matrix_sha256 and metadata_sha256",
            artifact_sha256=artifact_sha256,
            **id_info,
        )
    expected_matrix_sha = raw_inputs["matrix_sha256"]
    expected_meta_sha = raw_inputs["metadata_sha256"]
    if (
        not isinstance(expected_matrix_sha, str)
        or _HEX64_RE.fullmatch(expected_matrix_sha) is None
        or not isinstance(expected_meta_sha, str)
        or _HEX64_RE.fullmatch(expected_meta_sha) is None
    ):
        return _blocked(
            scope,
            "invalid_input_hash_format",
            "inputs hashes must be 64-character lowercase hexadecimal SHA-256 strings",
            artifact_sha256=artifact_sha256,
            **id_info,
        )

    if (
        matrix_str is None
        or not matrix_str.strip()
        or "\x00" in matrix_str
        or metadata_str is None
        or not metadata_str.strip()
        or "\x00" in metadata_str
    ):
        return _blocked(
            scope,
            "missing_input_path",
            "matrix_path and metadata_path must be valid file paths for hash verification",
            artifact_sha256=artifact_sha256,
            **id_info,
        )

    try:
        actual_matrix_sha = sha256_file(matrix_str)
    except OSError as exc:
        return _blocked(
            scope,
            "input_file_read_error",
            f"unable to hash matrix input ({type(exc).__name__})",
            artifact_sha256=artifact_sha256,
            failed_input="matrix",
            **id_info,
        )

    try:
        actual_meta_sha = sha256_file(metadata_str)
    except OSError as exc:
        return _blocked(
            scope,
            "input_file_read_error",
            f"unable to hash metadata input ({type(exc).__name__})",
            artifact_sha256=artifact_sha256,
            failed_input="metadata",
            **id_info,
        )

    mismatched: list[str] = []
    if actual_matrix_sha != expected_matrix_sha:
        mismatched.append("matrix")
    if actual_meta_sha != expected_meta_sha:
        mismatched.append("metadata")
    if mismatched:
        swapped = (
            actual_matrix_sha == expected_meta_sha
            and actual_meta_sha == expected_matrix_sha
        )
        return _blocked(
            scope,
            "input_hash_mismatch",
            f"input SHA-256 mismatch for {', '.join(mismatched)}",
            artifact_sha256=artifact_sha256,
            mismatched_inputs=mismatched,
            swapped_inputs=swapped,
            expected_matrix_sha256=expected_matrix_sha,
            actual_matrix_sha256=actual_matrix_sha,
            expected_metadata_sha256=expected_meta_sha,
            actual_metadata_sha256=actual_meta_sha,
            **id_info,
        )

    seen_ids: set[str] = {root_id}

    verified_mapping: VerifiedMapping | None = None
    if "sample_id_mapping" in parsed:
        verified_mapping, err = _validate_mapping(
            parsed["sample_id_mapping"], root_id, seen_ids
        )
        if err is not None:
            return _blocked(
                scope,
                err[0],
                err[1],
                artifact_sha256=artifact_sha256,
                **id_info,
            )

    verified_projections: tuple[VerifiedProjection, ...] = ()
    if "metadata_projections" in parsed:
        proj_res, err = _validate_projections(
            parsed["metadata_projections"], root_id, seen_ids
        )
        if err is not None:
            return _blocked(
                scope,
                err[0],
                err[1],
                artifact_sha256=artifact_sha256,
                **id_info,
            )
        assert proj_res is not None
        verified_projections = proj_res

    verified_override: VerifiedOrientationOverride | None = None
    if "orientation_override" in parsed:
        verified_override, err = _validate_override(
            parsed["orientation_override"], root_id, seen_ids
        )
        if err is not None:
            return _blocked(
                scope,
                err[0],
                err[1],
                artifact_sha256=artifact_sha256,
                **id_info,
            )

    verified_activations: tuple[VerifiedRuleActivation, ...] = ()
    if "rule_activations" in parsed:
        activation_result, err = _validate_rule_activations(
            parsed["rule_activations"],
            owner_decision_id=root_id,
            artifact_path=artifact_str,
            artifact_sha256=artifact_sha256,
            seen_ids=seen_ids,
        )
        if err is not None:
            return _blocked(scope, err[0], err[1], artifact_sha256=artifact_sha256,
                            **id_info)
        assert activation_result is not None
        verified_activations = activation_result

    verified = VerifiedDecisions(
        schema_version=schema_version,
        decision_id=root_id,
        status=status,
        approved_by=approved_by,
        approved_at=approved_at,
        study=artifact_study,
        matrix_sha256=expected_matrix_sha,
        metadata_sha256=expected_meta_sha,
        sample_id_mapping=verified_mapping,
        metadata_projections=verified_projections,
        orientation_override=verified_override,
        rule_activations=verified_activations,
    )

    nested_ids = sorted(seen_ids - {root_id})
    pass_record = _make_record(
        scope,
        Outcome.PASS,
        {
            "decisions_applied": False,
            "decisions_verified": True,
            "schema_version": SCHEMA_VERSION,
            "decision_id": root_id,
            "nested_decision_ids": nested_ids,
            "approved_by": approved_by,
            "approved_at": approved_at,
            "study": artifact_study,
            "artifact_sha256": artifact_sha256,
            "matrix_sha256": actual_matrix_sha,
            "metadata_sha256": actual_meta_sha,
            "has_sample_id_mapping": verified_mapping is not None,
            "n_mapping_pairs": len(verified_mapping.pairs) if verified_mapping else 0,
            "projection_targets": [p.target_field for p in verified_projections],
            "has_orientation_override": verified_override is not None,
            "orientation_override": verified_override.orientation if verified_override else None,
            "activated_rules": [item.rule_id for item in verified_activations],
        },
        f"decision artifact {root_id} verified against declared study and raw input hashes",
    )
    return DecisionResult(decisions=verified, records=(pass_record,))


S3_REVIEW_SCHEMA = "bionexus.s3_evidence_review.v1"


def verify_s3_review(path: Path, sha256: str, binding: dict,
                     trusted_reviews: Mapping[str, str]) -> dict:
    """Verify an exact S3 review receipt against authority supplied outside the project.

    Trust is explicit per receipt digest and reviewer, not conferred by an
    identity string in the receipt. Non-approval decisions never promote.
    """
    raw, reason, _ = _read_bounded_bytes(str(path))
    if raw is None or hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError(f"S3 review bytes unavailable or hash mismatch: {reason or path}")
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_strict_object_pairs_hook,
                         parse_constant=_reject_json_constant)
    except (ValueError, RecursionError, _DuplicateKeyError, _InvalidConstantError) as exc:
        raise ValueError("invalid S3 review JSON") from exc
    if (not isinstance(doc, dict)
            or set(doc) != {"schema", "status", "reviewer", "reviewed_at", "binding"}
            or doc["schema"] != S3_REVIEW_SCHEMA
            or doc["status"] not in ("approved", "rejected", "unresolved")
            or not _is_nonempty_str(doc["reviewer"])
            or not _validate_timestamp(doc["reviewed_at"])):
        raise ValueError("invalid S3 review receipt")
    if doc["binding"] != binding:
        raise ValueError("S3 review does not bind the exact proposal and scope")
    if doc["status"] == "approved" and trusted_reviews.get(sha256) != doc["reviewer"]:
        raise ValueError("S3 review is not authorized by the caller")
    return doc
