"""Stage-specific metadata availability without stopping independent work."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import pandas as pd

from . import rule_versions
from .metadata import tier_a_check
from .records import AssessmentRecord, Outcome


@dataclass(frozen=True)
class StageAssessment:
    stage: str
    assessable: bool
    required_fields: tuple[str, ...]
    missing_fields: tuple[str, ...]
    records: tuple[AssessmentRecord, ...]


@dataclass(frozen=True)
class MetadataAssessment:
    tier_a_records: tuple[AssessmentRecord, ...]
    stages: dict[str, StageAssessment]


_STAGE_FIELDS = {
    "compatibility": ("condition", "tissue", "organism"),
    "integration": ("tissue",),
    "gene_mapping": (),
    "transformation": (),
    "output_validation": (),
    "export": (),
}


def assess_metadata_stages(
    metadata: pd.DataFrame,
    *,
    stages: Iterable[str] = tuple(_STAGE_FIELDS),
    scope: str = "matrix",
) -> MetadataAssessment:
    """Record M-03 facts once and mark only dependent stages not assessable.

    Missing condition remains a NEED_FACT record, but does not block gene
    mapping, transformations, output validation, or export. Missing tissue
    prevents integration readiness. No field values are inferred or modified.
    """
    selected = tuple(stages)
    unknown = sorted(set(selected) - set(_STAGE_FIELDS))
    if unknown:
        raise ValueError(f"unknown metadata-dependent stage(s): {unknown}")

    all_required = tuple(dict.fromkeys(
        field for stage in selected for field in _STAGE_FIELDS[stage]
    ))
    field_records = tier_a_check(metadata, all_required, scope=scope) if all_required else []
    missing = {
        rec.check_id.removeprefix("M-03."): rec
        for rec in field_records
        if rec.outcome is Outcome.NEED_FACT and rec.check_id.startswith("M-03.")
    }

    results: dict[str, StageAssessment] = {}
    for stage in selected:
        required = _STAGE_FIELDS[stage]
        absent = tuple(field for field in required if field in missing)
        records: list[AssessmentRecord] = []
        for field in absent:
            records.append(AssessmentRecord(
                check_id=f"{stage}.not_assessable.{field}",
                rule_id="M-03",
                rule_version=rule_versions.rule_version("M-03"),
                scope=scope,
                outcome=Outcome.NOT_ASSESSABLE,
                evidence={"field": field, "source_check": missing[field].to_dict()},
                confidence=None,
                limitations=(),
                decision_basis=f"{stage} requires authoritative {field} metadata",
            ))
        results[stage] = StageAssessment(
            stage=stage,
            assessable=not absent,
            required_fields=required,
            missing_fields=absent,
            records=tuple(records),
        )
    return MetadataAssessment(tuple(field_records), results)

