"""Conservative pairwise compatibility assessment using existing J rules."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import pandas as pd
from . import rule_versions
from .genes import GeneMappingResult, is_verified_gene_mapping_result
from .j02 import (ComponentClaim, VerifiedG1Pair, assess_j02_missing_g1_evidence,
                  assess_j02_pair, is_verified_g1_pair)
from .metadata import MatchResult
from .decisions import is_verified_mapping
from .metadata_assessment import MetadataAssessment
from .provenance import sha256_file
from .records import AssessmentRecord, Outcome, State, combine_outcomes
from .study_activation import study_accession_for_key
from .transforms import ActivationRecord
from .transforms import is_verified_t02_output, is_verified_t03_output


@dataclass(frozen=True)
class StudyCompatibilityEvidence:
    study: str
    organism: str | None
    technology: str | None
    level: str | None
    metadata_assessment: MetadataAssessment
    sample_match: MatchResult | None
    gene_mapping: GeneMappingResult | None
    feature_ids: tuple[str, ...]
    t02_activation: ActivationRecord | None
    t03_activation: ActivationRecord | None
    quantifier_family: str | None
    library_prep: str | None = None
    layout: str | None = None
    strandedness: str | None = None
    limitations: tuple[str, ...] = ()
    source_citations: dict[str, str] | None = None
    condition_levels: tuple[str, ...] | None = None
    patient_ids_within_study_only: bool = False
    source_matrix_sha256: str | None = None
    source_metadata_sha256: str | None = None
    expression_matrix: pd.DataFrame | None = None


@dataclass(frozen=True)
class CompatibilityResult:
    state: State
    records: tuple[AssessmentRecord, ...]
    comparison: tuple[str, str]
    sample_matches: dict[str, MatchResult | None]
    verified_t03_outputs: dict[str, dict] | None = None


def _t03_artifact_matches_t02_inputs(
    t03: ActivationRecord, t02: ActivationRecord, *, study_accession: str,
) -> bool:
    """Recheck the pinned T-03 artifact's metadata binding against its T-02 source."""
    decision = t03.verified_decision
    if decision is None:
        return False
    artifact_path = Path(decision.decision_artifact_path)
    try:
        if sha256_file(artifact_path) != decision.decision_artifact_sha256:
            return False
        payload = json.loads(artifact_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return False
    inputs = payload.get("inputs") if isinstance(payload, dict) else None
    activations = payload.get("rule_activations") if isinstance(payload, dict) else None
    if not isinstance(inputs, dict) or not isinstance(activations, list):
        return False
    matching = [
        item for item in activations
        if isinstance(item, dict)
        and item.get("rule_id") == "T-03"
        and item.get("decision_id") == decision.decision_id
    ]
    if len(matching) != 1:
        return False
    activation = matching[0]
    test_report = activation.get("test_report")
    return bool(
        payload.get("study") == study_accession
        and inputs.get("matrix_sha256") == t02.evidence.get("source_tpm_sha256")
        and inputs.get("metadata_sha256") == t02.evidence.get("metadata_sha256")
        and activation.get("rule_version") == decision.rule_version
        and activation.get("parameters") == decision.parameters
        and isinstance(test_report, dict)
        and test_report.get("sha256") == decision.test_report_sha256
    )


def assess_pair(
    left: StudyCompatibilityEvidence,
    right: StudyCompatibilityEvidence,
    *,
    scope: str | None = None,
    j02_g1_pair: VerifiedG1Pair | None = None,
    j02_components: dict[str, dict[str, ComponentClaim]] | None = None,
) -> CompatibilityResult:
    """Assess a pair; unknown identity or missing metadata never becomes PASS."""
    if not isinstance(left, StudyCompatibilityEvidence) or not isinstance(
        right, StudyCompatibilityEvidence
    ):
        raise TypeError("assess_pair requires StudyCompatibilityEvidence values")
    if not left.study or not right.study or left.study == right.study:
        raise ValueError("pairwise assessment requires two distinct named studies")
    pair = (left.study, right.study)
    record_scope = scope or f"{left.study}+{right.study}"
    records: list[AssessmentRecord] = []

    def sample_mapping_complete(study: StudyCompatibilityEvidence) -> bool:
        sample_match = study.sample_match
        matches = sample_match.matches if sample_match is not None else []
        mapping_matches = [m for m in matches if m.get("tier") == "mapping"]
        non_positional_matches = [m for m in matches if m.get("tier") != "positional"]
        tiered = all(
            m.get("tier") in {"exact", "normalized", "mapping", "positional"}
            for m in matches
        )
        positional_supported = (
            not any(m.get("tier") == "positional" for m in matches)
            or any(r.check_id == "M-01.positional" for r in sample_match.records)
        ) if sample_match is not None else False
        match_records = (
            [r for r in sample_match.records if r.check_id == "M-01.match"]
            if sample_match is not None else []
        )
        match_record = match_records[0] if len(match_records) == 1 else None
        positional_records = (
            [r for r in sample_match.records if r.check_id == "M-01.positional"]
            if sample_match is not None else []
        )
        positional_record = positional_records[0] if len(positional_records) == 1 else None
        record_matches = (
            match_record.evidence.get("matches") if match_record is not None else None
        )
        record_by_tier = (
            match_record.evidence.get("by_tier") if match_record is not None else None
        )
        expected_by_tier: dict[str, int] = {}
        for match in matches:
            if match.get("tier") != "positional":
                tier = match.get("tier")
                expected_by_tier[tier] = expected_by_tier.get(tier, 0) + 1
        mapping_decision_verified = (
            not mapping_matches
            or (
                sample_match is not None
                and is_verified_mapping(sample_match.verified_mapping)
                and match_record is not None
                and match_record.outcome is Outcome.PASS
                and match_record.evidence.get("study") == study.study
                and isinstance(match_record.evidence.get("decision_id"), str)
                and bool(match_record.evidence["decision_id"].strip())
                and match_record.evidence.get("decision_id")
                    == sample_match.verified_mapping.decision_id
                and all(
                    (m.get("matrix_id"), m.get("sample_id"))
                    in set(sample_match.verified_mapping.pairs)
                    for m in mapping_matches
                )
            )
        )
        match_evidence_verified = (
            bool(non_positional_matches)
            and match_record is not None
            and match_record.outcome is Outcome.PASS
            and match_record.evidence.get("study") == study.study
            and record_matches == non_positional_matches
            and record_by_tier == expected_by_tier
        ) or (
            not non_positional_matches
            and positional_record is not None
            and positional_record.outcome is Outcome.NOTE
            and positional_record.evidence.get("study") == study.study
            and positional_record.evidence.get("matches") == matches
        )
        return bool(
            sample_match is not None
            and all(m.get("study") == study.study for m in matches)
            and not sample_match.unmatched_matrix
            and not sample_match.unmatched_metadata
            and matches and tiered and positional_supported
            and match_evidence_verified
            and mapping_decision_verified
        )

    def gene_mapping_complete(study: StudyCompatibilityEvidence) -> bool:
        try:
            accession = study_accession_for_key(study.study)
        except (TypeError, ValueError):
            return False
        if (study.gene_mapping is None or not study.feature_ids
                or study.gene_mapping.activation is None
                or not is_verified_gene_mapping_result(
                    study.gene_mapping, study=accession,
                    source_matrix_sha256=study.source_matrix_sha256 or "",
                )):
            return False
        dispositions = set(study.gene_mapping.mapping) | set(study.gene_mapping.unresolved)
        return all(str(feature) in dispositions for feature in study.feature_ids)

    def target_representation(study: StudyCompatibilityEvidence) -> str | None:
        t02 = study.t02_activation
        t03 = study.t03_activation
        expected = {
            "A3": ("A3", "GSE54456", "RPKM"),
            "A6": ("A6_FPKM", "GSE67785", "FPKM"),
        }.get(study.study)
        if expected is None or t02 is None or t03 is None:
            return None
        study_key, accession, input_representation = expected
        try:
            verified_source_accession = study_accession_for_key(study.study)
        except (TypeError, ValueError):
            return None
        if (verified_source_accession != accession
                or not is_verified_t02_output(t02)
                or not is_verified_t03_output(t03)
                or not _t03_artifact_matches_t02_inputs(
                    t03, t02, study_accession=accession,
                )
                or t03.linked_t02_activation is None
                or t03.linked_t02_activation.to_dict() != t02.to_dict()
                or t03.evidence.get("t02_activation_record") != t02.to_dict()
                or t02.evidence.get("study_key") != study_key
                or t02.evidence.get("study_accession") != accession
                or t02.evidence.get("source_matrix_sha256") != study.source_matrix_sha256
                or t02.evidence.get("metadata_sha256") != study.source_metadata_sha256
                or t02.parameters.get("representation") != input_representation
                or t03.evidence.get("source_study") != study.study
                or t03.evidence.get("source_study_key") != study_key
                or t03.evidence.get("source_study_accession") != accession
                or t03.evidence.get("source_matrix_sha256")
                   != t02.evidence.get("source_tpm_sha256")
                or t02.parameters.get("output_representation") != "TPM"
                or t03.parameters.get("base") != 2
                or t03.parameters.get("offset") != 1.0):
            return None
        return "log2TPM"

    def add(check_id: str, outcome: Outcome, basis: str, evidence: dict, rule="J-01"):
        records.append(AssessmentRecord(
            check_id=check_id,
            rule_id=rule,
            rule_version=rule_versions.rule_version(rule),
            scope=record_scope,
            outcome=outcome,
            evidence=evidence,
            confidence=None,
            limitations=(),
            decision_basis=basis,
        ))

    core_values = {
        "organism": (left.organism, right.organism),
        "technology": (left.technology, right.technology),
        "level": (left.level, right.level),
    }
    for field, (a, b) in core_values.items():
        if (not isinstance(a, str) or not a.strip()
                or not isinstance(b, str) or not b.strip()):
            add(f"J-01.scope.{field}", Outcome.NEED_FACT,
                f"{field} evidence is required for both studies",
                {left.study: a, right.study: b})
        elif a.casefold() != b.casefold():
            add(f"J-01.scope.{field}", Outcome.BLOCKED,
                f"studies differ in {field}", {left.study: a, right.study: b})
        else:
            add(f"J-01.scope.{field}", Outcome.PASS,
                f"both studies have the same {field}", {left.study: a, right.study: b})

    for stage_field, label in (("condition", "condition"), ("tissue", "tissue")):
        a = stage_field not in left.metadata_assessment.stages["compatibility"].missing_fields
        b = stage_field not in right.metadata_assessment.stages["compatibility"].missing_fields
        if not a or not b:
            add(f"M-03.{label}", Outcome.NEED_FACT,
                f"{label} metadata is incomplete for one or both studies",
                {left.study: a, right.study: b}, rule="M-03")
        else:
            add(f"M-03.{label}", Outcome.PASS,
                f"{label} metadata is complete for both studies",
                {left.study: a, right.study: b}, rule="M-03")

    for label, a, b in (
        ("sample_identity", sample_mapping_complete(left), sample_mapping_complete(right)),
        ("gene_mapping", gene_mapping_complete(left), gene_mapping_complete(right)),
    ):
        if a and b:
            add(f"J-01.{label}", Outcome.PASS, f"{label} evidence is complete",
                {left.study: a, right.study: b})
        else:
            add(f"J-01.{label}", Outcome.NOT_ASSESSABLE,
                f"{label} has unresolved evidence",
                {left.study: a, right.study: b})

    left_space, right_space = target_representation(left), target_representation(right)
    if left_space is None or right_space is None:
        add("J-01.representation", Outcome.NOT_ASSESSABLE,
            "a supported common representation has not been established",
            {left.study: left_space, right.study: right_space})
    elif left_space != right_space:
        add("J-01.representation", Outcome.NOT_ASSESSABLE,
            "studies do not have a common target representation",
            {left.study: left_space, right.study: right_space})
    else:
        add("J-01.representation", Outcome.PASS,
            "both studies are in the same target representation",
            {left.study: left_space, right.study: right_space})

    if j02_g1_pair is None:
        records.extend(assess_j02_missing_g1_evidence(
            left.study, right.study,
            (j02_components or {}).get(left.study),
            (j02_components or {}).get(right.study),
        ))
    else:
        if not is_verified_g1_pair(j02_g1_pair):
            raise ValueError("J-02 evidence must be a live verified G1 pair")
        if set(j02_g1_pair.studies) != {left.study, right.study}:
            raise ValueError("verified J-02 G1 evidence does not match the assessed pair")
        for study in (left, right):
            verified = j02_g1_pair.studies[study.study]
            if (study.source_matrix_sha256 != verified.source_matrix_sha256
                    or study.source_metadata_sha256 != verified.source_metadata_sha256
                    or tuple(study.feature_ids) != verified.feature_ids
                    or study.gene_mapping is not verified.gene_mapping):
                raise ValueError(
                    f"{study.study}: assessed study inputs do not match verified J-02 G1 evidence"
                )
        records.extend(assess_j02_pair(j02_g1_pair))

    all_limitations = [
        {left.study: item} for item in left.limitations
    ] + [{right.study: item} for item in right.limitations]
    if all_limitations:
        add("J-03.limitations", Outcome.LIMITATION,
            "source limitations are retained for review", {"limitations": all_limitations}, rule="J-03")

    add("M-05.donor_overlap", Outcome.LIMITATION,
        "no authoritative cross-study donor identity evidence was supplied; no donor overlap is inferred",
        {left.study: "not_assessed", right.study: "not_assessed",
         "cross_study_donor_claim": False,
         "patient_ids_within_study_only": {
             left.study: left.patient_ids_within_study_only,
             right.study: right.patient_ids_within_study_only,
         }}, rule="M-05")
    if left.condition_levels is None or right.condition_levels is None:
        add("M-07.study_condition_structure", Outcome.LIMITATION,
            "explicit condition levels are required to classify study-condition structure",
            {left.study: left.condition_levels, right.study: right.condition_levels}, rule="M-07")
    else:
        levels = set(left.condition_levels) | set(right.condition_levels)
        overlap = {level: int(level in left.condition_levels) + int(level in right.condition_levels)
                   for level in sorted(levels)}
        if not overlap:
            structure = "not_applicable"
        elif all(count >= 2 for count in overlap.values()):
            structure = "none"
        elif all(count == 1 for count in overlap.values()):
            structure = "complete"
        else:
            structure = "partial"
        add("M-07.study_condition_structure", Outcome.PASS,
            "condition structure classified from exact source labels; labels were not harmonized",
            {"structure": structure, "level_study_counts": overlap,
             left.study: list(left.condition_levels), right.study: list(right.condition_levels)},
            rule="M-07")
    add("J-03.joint_inference", Outcome.LIMITATION,
        "joint biological inference has not been run; compatibility and integration do not establish inferential validity",
        {"condition_labels_preserved": True,
         "batch_correction": "disabled",
         "donor_independence_claim": False}, rule="J-03")
    add("B-05.uncorrected_primary", Outcome.PASS,
        "uncorrected integrated output remains primary; no batch correction is executed",
        {"batch_correction": "disabled", "uncorrected_output_primary": True},
        rule="B-05")

    state = combine_outcomes(records)
    sample_matches = {
        left.study: left.sample_match,
        right.study: right.sample_match,
    }
    return CompatibilityResult(state, tuple(records), pair, sample_matches)

