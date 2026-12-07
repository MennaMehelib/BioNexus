"""T-02/T-03-backed real matrix integration with strict no-zero-fill handling."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Mapping
import weakref

import numpy as np
import pandas as pd

from .compatibility import CompatibilityResult
from .genes import (GeneMappingResult, IntersectionResult, intersect_without_zero_fill,
                    is_verified_gene_mapping_result)
from .study_activation import study_accession_for_key, study_key_for_study
from .metadata_assessment import MetadataAssessment
from .records import Outcome, State
from .transforms import TransformationResult
from .transforms import is_verified_t03_output
from .transforms import ActivationRecord
from .study_activation import study_accession_for_key, study_key_for_study


def n02_mapping_scope_matches_source(
    mapping: GeneMappingResult, *, study: str, source_matrix_sha256: str,
) -> bool:
    """Check that an N-02 mapping result is registered for this study and raw source."""
    if (mapping.activation is None or mapping.activation.verified_decision is None
            or mapping.activation.verified_decision.rule_id != "N-02"):
        return False
    try:
        study_key = study_key_for_study(study)
        accession = study_accession_for_key(study_key)
    except ValueError:
        return False
    scope = mapping.activation.study_scope
    return bool(
        isinstance(scope, dict)
        and scope.get("study_key") == study_key
        and scope.get("study") == study_key
        and scope.get("study_accession") == accession
        and scope.get("matrix_sha256") == source_matrix_sha256
        and is_verified_gene_mapping_result(
            mapping, study=study, source_matrix_sha256=source_matrix_sha256
        )
    )


@dataclass(frozen=True)
class IntegratedOutput:
    matrix: pd.DataFrame
    presence: pd.DataFrame
    sample_metadata: pd.DataFrame
    compatibility_state: State
    shared_gene_ids: tuple[str, ...]
    compatibility_records: tuple[dict, ...] = ()
    limitations: tuple[str, ...] = ()
    _verified_t03_records: tuple[tuple[str, ActivationRecord], ...] = ()


_VERIFIED_INTEGRATED_OUTPUTS: dict[int, tuple[weakref.ref, str]] = {}


def _integrated_output_fingerprint(output: IntegratedOutput) -> str:
    def frame_digest(frame: pd.DataFrame) -> str:
        digest = hashlib.sha256()
        digest.update(json.dumps({
            "index": [str(x) for x in frame.index],
            "columns": [str(x) for x in frame.columns],
            "dtypes": [str(x) for x in frame.dtypes],
        }, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        try:
            digest.update(pd.util.hash_pandas_object(frame, index=True).values.tobytes())
        except TypeError:
            # Metadata may contain list/dict-valued source fields; retain stable
            # tamper detection for those cells without requiring hashability.
            digest.update(json.dumps(frame.to_dict(orient="split"), sort_keys=True,
                                     separators=(",", ":"), default=str).encode("utf-8"))
        return digest.hexdigest()

    payload = {
        "matrix": frame_digest(output.matrix),
        "presence": frame_digest(output.presence),
        "sample_metadata": frame_digest(output.sample_metadata),
        "compatibility_state": output.compatibility_state.value,
        "shared_gene_ids": list(output.shared_gene_ids),
        "compatibility_records": output.compatibility_records,
        "limitations": list(output.limitations),
        "t03_records": [(study, record.to_dict())
                         for study, record in output._verified_t03_records],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                     default=str).encode("utf-8")).hexdigest()


def _register_integrated_output(output: IntegratedOutput) -> IntegratedOutput:
    oid = id(output)
    _VERIFIED_INTEGRATED_OUTPUTS[oid] = (
        weakref.ref(output, lambda _ref, key=oid: _VERIFIED_INTEGRATED_OUTPUTS.pop(key, None)),
        _integrated_output_fingerprint(output),
    )
    return output


def is_verified_integrated_output(value: object) -> bool:
    """Require the exact unaltered output made by integration with verified T-03 inputs."""
    if not isinstance(value, IntegratedOutput):
        return False
    registration = _VERIFIED_INTEGRATED_OUTPUTS.get(id(value))
    if not (registration and registration[0]() is value
            and registration[1] == _integrated_output_fingerprint(value)):
        return False
    records = value._verified_t03_records
    return bool(
        len(records) == 2
        and len({study for study, _ in records}) == 2
        and all(is_verified_t03_output(record) for _, record in records)
    )


def integrate_tpm_pair(
    matrices: Mapping[str, pd.DataFrame],
    mappings: Mapping[str, GeneMappingResult],
    transformations: Mapping[str, TransformationResult],
    metadata: Mapping[str, pd.DataFrame],
    metadata_assessments: Mapping[str, MetadataAssessment],
    compatibility: CompatibilityResult,
    *,
    sample_id_column: str = "sample_id",
    tissue_column: str = "tissue",
) -> IntegratedOutput:
    """Integrate two log2TPM matrices only when identity and mapping gates pass.

    Missing condition remains visible in the compatibility records and does not
    block the independent matrix-building stage. Missing tissue does block it.
    Raw condition labels are carried through unchanged (for example NN and PN).
    """
    studies = tuple(matrices)
    if len(studies) != 2 or set(studies) != set(mappings) or set(studies) != set(transformations) or set(studies) != set(metadata) or set(studies) != set(metadata_assessments):
        raise ValueError("integration requires exactly two studies with matrices, mappings, transforms, and metadata")
    if set(compatibility.comparison) != set(studies):
        raise ValueError("compatibility assessment does not describe these two studies")
    if compatibility.state is State.INCOMPATIBLE:
        raise ValueError("incompatible studies cannot be integrated")
    disallowed = [
        r for r in compatibility.records
        if r.outcome in {Outcome.BLOCKED, Outcome.NOT_ASSESSABLE, Outcome.NEED_DECISION}
        or (r.outcome is Outcome.NEED_FACT and r.check_id != "M-03.condition")
    ]
    if disallowed:
        raise ValueError("compatibility evidence has an unresolved non-condition blocker")

    for study in studies:
        transformed = transformations[study]
        if not is_verified_t03_output(transformed.activation):
            raise ValueError(f"{study}: active T-03 Activation Record is required")
        if (transformed.activation.parameters.get("base") != 2
                or transformed.activation.parameters.get("offset") != 1.0):
            raise ValueError(f"{study}: approved MVP integration requires active T-03 c=1")
        t02_activation = transformed.activation.evidence.get("t02_activation_record")
        if (not isinstance(t02_activation, dict) or t02_activation.get("rule_id") != "T-02"
                or t02_activation.get("active") is not True
                or not isinstance(t02_activation.get("verified_decision"), dict)):
            raise ValueError(f"{study}: T-03 output lacks its linked active T-02 Activation Record")
        if not matrices[study].equals(transformed.matrix):
            raise ValueError(f"{study}: integration input differs from the activated T-03 result")
        t02_path = transformed.activation.evidence.get("source_matrix_path")
        try:
            t02_matrix = pd.read_csv(t02_path, sep="\t", index_col=0,
                                     float_precision="round_trip")
        except (OSError, TypeError, ValueError) as exc:
            raise ValueError(f"{study}: hash-linked T-02 matrix is unavailable for T-03 verification") from exc
        expected_logged = np.log2(t02_matrix.to_numpy(dtype=np.float64) + 1.0)
        if (t02_matrix.index.tolist() != transformed.matrix.index.tolist()
                or t02_matrix.columns.tolist() != transformed.matrix.columns.tolist()
                or not np.array_equal(expected_logged,
                                      transformed.matrix.to_numpy(dtype=np.float64))):
            raise ValueError(f"{study}: integrated values do not match linked T-02 → T-03 operations")
        if not metadata_assessments[study].stages["integration"].assessable:
            raise ValueError(f"{study}: missing Tissue prevents S8 integration")
        mapping = mappings[study]
        mapping_scope = getattr(mapping.activation, "study_scope", None)
        if mapping.activation is None or mapping.activation.verified_decision is None:
            raise ValueError(f"{study}: activated N-01/N-02 gene mapping evidence is required")
        if mapping.activation.verified_decision.rule_id == "N-02":
            linked_t02 = transformed.activation.linked_t02_activation
            source_sha = (linked_t02.evidence.get("source_matrix_sha256")
                          if linked_t02 is not None else None)
            if not isinstance(source_sha, str) or not n02_mapping_scope_matches_source(
                mapping, study=study, source_matrix_sha256=source_sha,
            ):
                raise ValueError(f"{study}: N-02 activation is not bound to this study's source matrix")
        elif not is_verified_gene_mapping_result(
            mapping, study=study,
            source_matrix_sha256=(mapping_scope.get("matrix_sha256")
                                  if isinstance(mapping_scope, dict) else ""),
        ):
            raise ValueError(f"{study}: activated N-01/N-02 gene mapping evidence is required")
        unresolved_disposition = set(mapping.mapping) | set(mapping.unresolved)
        if any(str(g) not in unresolved_disposition for g in matrices[study].index):
            raise ValueError(f"{study}: feature IDs lack an authoritative mapping disposition")
    first_mapping = mappings[studies[0]]
    if any(
        mappings[s].annotation_sha256 != first_mapping.annotation_sha256
        or mappings[s].annotation_release != first_mapping.annotation_release
        for s in studies[1:]
    ):
        raise ValueError("both studies must use the same pinned annotation resource and release")

    # Verify exact sample mapping without inference; study qualifies every ID.
    effective_meta: dict[str, pd.DataFrame] = {}
    effective_ids: dict[str, dict[str, str]] = {}
    tissue_sets = {}
    for study in studies:
        table = metadata[study]
        if sample_id_column not in table.columns or tissue_column not in table.columns:
            raise ValueError(f"{study}: sample ID and Tissue columns are required for integration")
        ids = table[sample_id_column].tolist()
        if any(pd.isna(v) or str(v) == "" for v in ids) or len({str(v) for v in ids}) != len(ids):
            raise ValueError(f"{study}: metadata sample IDs must be present and unique")
        match_result = compatibility.sample_matches.get(study)
        if match_result is None:
            raise ValueError(f"{study}: M-01 sample identity evidence is missing")
        supplied = {
            str(match["matrix_id"]): str(match["sample_id"])
            for match in match_result.matches
        }
        if len(supplied) != len(match_result.matches):
            raise ValueError(f"{study}: M-01 evidence contains duplicate matrix sample mappings")
        if len(set(supplied.values())) != len(supplied):
            raise ValueError(f"{study}: M-01 evidence is not one-to-one")
        matrix_ids = [str(v) for v in matrices[study].columns]
        if set(supplied) != set(matrix_ids):
            raise ValueError(f"{study}: matrix sample mapping must cover every matrix column exactly")
        targets = list(supplied.values())
        if len(set(targets)) != len(targets) or not set(targets) <= {str(v) for v in ids}:
            raise ValueError(f"{study}: matrix sample mapping is not a complete one-to-one metadata crosswalk")
        target_rows = {str(row[sample_id_column]): row for _, row in table.iterrows()}
        ordered = []
        for matrix_id in matrix_ids:
            md_id = supplied[matrix_id]
            row = target_rows[md_id]
            tissue = row[tissue_column]
            if pd.isna(tissue) or not str(tissue).strip():
                raise ValueError(f"{study}: missing Tissue prevents S8 integration")
            ordered.append(row.to_dict())
        tissue_sets[study] = {str(row[tissue_column]) for row in ordered}
        effective_meta[study] = pd.DataFrame(ordered).reset_index(drop=True)
        effective_ids[study] = supplied
    if tissue_sets[studies[0]] != tissue_sets[studies[1]]:
        raise ValueError("explicit Tissue values differ; approved rules do not permit this integration")

    intersection: IntersectionResult = intersect_without_zero_fill(matrices, mappings)
    metadata_blocks = []
    for study in studies:
        table = effective_meta[study].copy(deep=True)
        original_matrix_ids = [str(v) for v in matrices[study].columns]
        table.insert(0, "study", study)
        table.insert(1, "matrix_sample_id", original_matrix_ids)
        table.insert(2, "matched_metadata_id", [effective_ids[study][x] for x in original_matrix_ids])
        metadata_blocks.append(table)
    sample_metadata = pd.concat(metadata_blocks, ignore_index=True, sort=False)
    return _register_integrated_output(IntegratedOutput(
        matrix=intersection.matrix,
        presence=intersection.presence,
        sample_metadata=sample_metadata,
        compatibility_state=compatibility.state,
        shared_gene_ids=intersection.shared_gene_ids,
        compatibility_records=tuple(record.to_dict() for record in compatibility.records),
        limitations=tuple(
            limitation
            for record in compatibility.records
            for limitation in ((record.decision_basis,) if record.outcome.value in {
                "limitation", "need_fact", "need_decision", "not_assessable"
            } else ())
        ),
        _verified_t03_records=tuple((study, transformations[study].activation)
                                    for study in studies),
    ))
