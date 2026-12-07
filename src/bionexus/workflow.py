"""Small orchestration helpers for auditable derived transformation outputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from . import rule_versions
from .genes import GeneMappingResult
from .provenance import ProvenanceLog, sha256_file
from .transforms import (
    TransformationResult, is_verified_t02_output, is_verified_t03_output,
)


def write_transformation_outputs(
    result: TransformationResult,
    *,
    matrix_path: str | Path,
    activation_path: str | Path,
    input_paths: Iterable[str | Path],
    provenance: ProvenanceLog,
    additional_limitations: Iterable[str] = (),
) -> tuple[Path, Path]:
    """Write matrix + activation record separately and link both in provenance."""
    activation = result.activation
    verified = (
        is_verified_t02_output(activation) if activation is not None and activation.rule_id == "T-02"
        else is_verified_t03_output(activation) if activation is not None and activation.rule_id == "T-03"
        else False
    )
    if not verified:
        raise ValueError("a validated active Transformation Activation Record is required")
    extra_limitations = tuple(dict.fromkeys(
        value for value in additional_limitations
        if isinstance(value, str) and value.strip()
    ))
    activation_payload = activation.to_dict()
    activation_payload["limitations"] = list(dict.fromkeys([
        *activation_payload.get("limitations", []), *extra_limitations,
    ]))
    step_limitations = list(dict.fromkeys([
        *result.limitations, *extra_limitations,
    ]))
    matrix_out, activation_out = Path(matrix_path), Path(activation_path)
    inputs = [Path(p) for p in input_paths]
    if matrix_out.resolve() == activation_out.resolve():
        raise ValueError("matrix and activation record outputs must be different files")
    input_resolved = {p.resolve() for p in inputs}
    if matrix_out.resolve() in input_resolved or activation_out.resolve() in input_resolved:
        raise ValueError("derived outputs must not overwrite original inputs")
    matrix_out.parent.mkdir(parents=True, exist_ok=True)
    activation_out.parent.mkdir(parents=True, exist_ok=True)
    before = {p: sha256_file(p) for p in inputs}
    result.matrix.to_csv(matrix_out, sep="\t", index=True, index_label="gene_id",
                         lineterminator="\n", float_format="%.17g")
    activation_out.write_text(
        json.dumps(activation_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )
    after = {p: sha256_file(p) for p in inputs}
    if before != after:
        raise RuntimeError("an input changed while derived outputs were written")
    parameters = {
        "activation_record_path": str(activation_out),
        "activation_record": activation_payload,
        "limitations": step_limitations,
        "assessment_records": [r.to_dict() for r in result.records],
    }
    provenance.add_step(
        result.activation.rule_id,
        rule_versions.rule_version(result.activation.rule_id),
        parameters,
        [str(p) for p in inputs],
        [str(matrix_out), str(activation_out)],
    )
    return matrix_out, activation_out


def write_gene_mapping_report(
    result: GeneMappingResult,
    *,
    output_path: str | Path,
    input_paths: Iterable[str | Path],
    study: str,
    provenance: ProvenanceLog,
) -> Path:
    """Persist exact mapping dispositions and attach the N-01/N-02 evidence."""
    output = Path(output_path)
    inputs = [Path(p) for p in input_paths]
    if output.resolve() in {p.resolve() for p in inputs}:
        raise ValueError("mapping report must not overwrite an input")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps({"study": study, **result.to_dict()}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )
    rule_id = "N-02" if result.namespace == "symbol" else "N-01"
    provenance.add_step(
        rule_id, rule_versions.rule_version(rule_id),
        {"annotation_release": result.annotation_release,
         "annotation_sha256": result.annotation_sha256,
         "namespace": result.namespace,
         "resolved_count": len(result.mapping),
         "unresolved": result.unresolved,
         "activation_record": result.activation.to_dict() if result.activation else None},
        [str(p) for p in inputs], [str(output)],
    )
    return output

