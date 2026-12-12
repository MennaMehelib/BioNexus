"""J-02 v0.2 evidence validation and conservative purpose assessment.

This module consumes the existing hash-linked G1 row evidence.  It never treats
the source-label keyed GeneMappingResult dictionaries as a substitute for the
row table, and it does not translate an impact label directly to an outcome.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
import re
import weakref
from typing import Any, Mapping, Sequence

from . import rule_versions
from .genes import (GeneMappingActivation, GeneMappingResult,
                    _register_persisted_g1_mapping_result,
                    _unregister_persisted_g1_mapping_result,
                    is_verified_gene_mapping_activation,
                    is_verified_gene_mapping_result)
from .records import AssessmentRecord, Outcome
from .study_activation import study_key_for_study

PURPOSES = ("J02-P1", "J02-P2")
CATEGORIES = (
    "INVALID_OR_DUPLICATE_LABEL",
    "UNRESOLVED_AMBIGUOUS",
    "UNRESOLVED_NON_PRIMARY_ONLY",
    "UNRESOLVED_NOT_IN_REFERENCE",
    "MAPPED_COLLISION",
    "MAPPED_SHARED",
    "MAPPED_STUDY_ONLY",
)
COMPONENTS = (
    "quantification_approach",
    "read_fragment_assignment_method",
    "ambiguous_multimapping_handling",
    "gene_level_value_calculation_normalization",
    "quantifier_software_identity_version",
    "relevant_software_settings",
    "read_length",
    "library_layout",
    "strandedness",
    "library_preparation",
    "source_annotation",
    "mapping_reference_feature_mapping_evidence",
)
CRITICALITY = {
    "quantification_approach": ("REQUIRED", "NOT_REQUIRED"),
    "read_fragment_assignment_method": ("CONDITIONAL", "NOT_REQUIRED"),
    "ambiguous_multimapping_handling": ("CONDITIONAL", "NOT_REQUIRED"),
    "gene_level_value_calculation_normalization": ("REQUIRED", "NOT_REQUIRED"),
    "quantifier_software_identity_version": ("CONDITIONAL", "NOT_REQUIRED"),
    "relevant_software_settings": ("CONDITIONAL", "NOT_REQUIRED"),
    "read_length": ("CONDITIONAL", "NOT_REQUIRED"),
    "library_layout": ("CONDITIONAL", "NOT_REQUIRED"),
    "strandedness": ("CONDITIONAL", "NOT_REQUIRED"),
    "library_preparation": ("CONDITIONAL", "NOT_REQUIRED"),
    "source_annotation": ("CONDITIONAL", "CONDITIONAL"),
    "mapping_reference_feature_mapping_evidence": ("REQUIRED", "REQUIRED"),
}
APPLICABILITY = {"APPLIES", "DOES_NOT_APPLY", "UNRESOLVED"}
# E1 (Owner-approved 2026-12-06, addendum 29.6.14): equal documented values. For these
# CONDITIONAL P1 components only, unresolved applicability does not block a PASS when both
# claims are complete, cited, file-bound, scoped to every included sample, equal and
# uncontradicted; applicability is recorded as "not determined; outcome-invariant".
# Never for REQUIRED components, #3-#6, partial-scope or contradicted claims.
E1_PURPOSE = "J02-P1"
E1_COMPONENTS = frozenset({"read_length", "library_layout", "strandedness",
                           "library_preparation", "source_annotation"})
SAMPLE_SCOPE_ALL = "all_included_samples"
E1_APPLICABILITY = "not determined; outcome-invariant (E1)"
IMPACTS = {"MATERIAL", "BOUNDED", "NO_DEMONSTRATED_IMPACT", "UNRESOLVED"}
_SHA256 = re.compile(r"^[0-9a-f]{64}$", re.ASCII)
_G1_SCRIPT_SHA256 = "6c14146320a817b83cbf69c28ce162aca552c4d6dd864c19cadd8c847efa3347"
_G1_MANIFEST_SHA256 = "bd78bbea39f4e9eff2017fb7e1d64224768cf5287056d79a93eeca5c0b496ba9"
_G1_SUMMARY_SHA256 = "2b304d4d7ee65a73d1c7d039c1bc7b14d37a7db3f4acebadc96629323df467b2"
_G1_EXECUTION_SHA256 = "3ec0a2d05be06b285d9db8f13cd7936b3e581416127d985b46694ee222fc8e1a"
_G1_INPUT_HASHES = {
    "A3": {"matrix": "d33603a9b15136a9b3e9b1746946b6c8f7114579c6a6ba8ded616df44e5b47d9",
           "metadata": "0799496ec59383a77841dfa5f5b270614e21db5971c821d1afc6803e9ac38ada"},
    "A6": {"matrix": "3836584bb991008da2d25b870f02ca329d7453fae98d1523520127f8d6798507",
           "metadata": "f24c0b25c326bbad1926befeb86b7baacf42ea6823425110fadd2e4b053e6c6a"},
}
_ORIGINAL_EVIDENCE = {
    "A3": ("A3_RPKM_mapping_evidence.tsv", "56d7c276954208923fbb8e710cce2c9536d7d364a3639e143efe688a0d5fe424", "A3"),
    "A6": ("A6_FPKM_mapping_evidence.tsv", "ec2dd66552642155cd7e534c87355d0dfb9283f3df1f0e7e837a9b9d6a3629d5", "A6_FPKM"),
}
_SCOPED_HASHES = {
    "A3_gene_mapping_result.json": "cb0aa1bfce4339eecd808662f1520170967554fd3514aa6a5ca13cdc02fcc384",
    "A3_G1_category_preservation.json": "3c7900c7112cd3a514a9213bd03fbe51a094fd9334df119c89d718ca6873897c",
    "A3_gene_mapping_provenance.json": "a249a225f9462b677f40a878b0738e7b65fbf9783f9fd249f72110d522eef48a",
    "A3_execution_manifest.json": "137894cc1a61b9dad769abd83c8d59acba43d26add51dbea52f6168d211b5359",
    "A6_gene_mapping_result.json": "67d4d89d51b0c1e5caa36763fbf7e1f10c47582a2f3b749e2decb29469c4ffb2",
    "A6_G1_category_preservation.json": "fb30b89f1372dd23ec208d56a5c982a09227d099266abaa2fc7ff0b1bcca58c4",
    "A6_gene_mapping_provenance.json": "f39513cd712a9517e985f712a9a39d5bca5e4e8e5fb3a95f969ddef540c41157",
    "A6_execution_manifest.json": "9fdbab252f80ffc47d6d3103b793cb231463afdd05446e89902184cc2731eae9",
}


class J02EvidenceError(ValueError):
    """Raised when J-01/G1 evidence cannot be verified for J-02."""


@dataclass(frozen=True)
class ComponentClaim:
    value: Any
    citation: str | None
    source_scope: str
    source_level: str
    evidence_sha256: tuple[str, ...] = ()
    evidence_quality: str | None = None
    known_uncertainty: tuple[str, ...] = ()
    complete: bool = True
    missing_route: str | None = None
    missing_fact_key: str | None = None
    applicability: str | None = None
    applicability_basis: str | None = None
    applicability_evidence: tuple[str, ...] = ()
    impact: str | None = None
    impact_basis: str | None = None
    impact_evidence: tuple[str, ...] = ()
    bounded_limits_purpose: bool | None = None
    purpose_adjudication_basis: str | None = None
    purpose_adjudication_evidence: tuple[str, ...] = ()
    purpose_achievable: bool | None = None
    conflicting_evidence: tuple[str, ...] = ()
    temporarily_inaccessible: tuple[str, ...] = ()
    # Sample coverage of the claim. E1 requires SAMPLE_SCOPE_ALL: the cited evidence holds
    # for every included sample of the study (not only part of them).
    sample_scope: str | None = None


@dataclass(frozen=True)
class BoundComponentClaim:
    study_key: str
    study_accession: str
    source_matrix_sha256: str
    source_metadata_sha256: str
    purpose: str
    component: str
    claim: ComponentClaim


@dataclass(frozen=True)
class PreparedJ02ComponentClaims:
    study_key: str
    study_accession: str
    source_matrix_sha256: str
    source_metadata_sha256: str
    claims: tuple[BoundComponentClaim, ...]


_VERIFIED_COMPONENT_CLAIMS: dict[int, tuple[weakref.ref, str]] = {}


def _component_claims_fingerprint(bundle: PreparedJ02ComponentClaims) -> str:
    payload = [
        {"study_key": item.study_key, "study_accession": item.study_accession,
         "matrix": item.source_matrix_sha256, "metadata": item.source_metadata_sha256,
         "purpose": item.purpose, "component": item.component,
         "claim": asdict(item.claim)}
        for item in bundle.claims
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                     default=str).encode("utf-8")).hexdigest()


def is_verified_j02_component_claims(value: object) -> bool:
    if not isinstance(value, PreparedJ02ComponentClaims):
        return False
    entry = _VERIFIED_COMPONENT_CLAIMS.get(id(value))
    return bool(entry and entry[0]() is value and entry[1] == _component_claims_fingerprint(value))


def prepare_j02_component_claims(
    *, study_key: str, study_accession: str, source_matrix_sha256: str,
    source_metadata_sha256: str, claims: Sequence[BoundComponentClaim],
) -> PreparedJ02ComponentClaims:
    """Validate and bind source-linked claims to the approved study and purpose.

    Every P1/P2 component that is not NOT_REQUIRED (with the mapping evidence
    handled by the verified G1 pair) must appear exactly once. No trigger,
    impact, missing-fact route, or scientific classification is inferred here.
    """
    expected_accessions = {"A3": "GSE54456", "A6": "GSE67785"}
    if study_key not in expected_accessions or study_accession != expected_accessions[study_key]:
        raise ValueError("J-02 component claims require an exact A3/A6 study binding")
    expected_hashes = _G1_INPUT_HASHES[study_key]
    if (source_matrix_sha256 != expected_hashes["matrix"]
            or source_metadata_sha256 != expected_hashes["metadata"]):
        raise ValueError("J-02 component claims are not bound to the approved matrix and metadata hashes")
    expected_pairs = {
        (purpose, component)
        for component, criticalities in CRITICALITY.items()
        if component != "mapping_reference_feature_mapping_evidence"
        for purpose, criticality in zip(PURPOSES, criticalities)
        if criticality != "NOT_REQUIRED"
    }
    found: dict[tuple[str, str], BoundComponentClaim] = {}
    for item in claims:
        if not isinstance(item, BoundComponentClaim):
            raise TypeError("J-02 claims must use BoundComponentClaim records")
        pair = (item.purpose, item.component)
        if pair not in expected_pairs or pair in found:
            raise ValueError("J-02 component claim is unexpected or duplicated")
        if (item.study_key != study_key or item.study_accession != study_accession
                or item.source_matrix_sha256 != source_matrix_sha256
                or item.source_metadata_sha256 != source_metadata_sha256
                or not isinstance(item.claim, ComponentClaim)):
            raise ValueError("J-02 component claim study or source-hash binding mismatch")
        claim = item.claim
        if not isinstance(claim.complete, bool) or not _has_text(claim.source_scope) \
                or not _has_text(claim.source_level) or not _has_text(claim.citation):
            raise ValueError("J-02 component claim lacks source scope, level, citation, or completeness")
        if claim.applicability is not None and claim.applicability not in APPLICABILITY:
            raise ValueError("J-02 component claim has an invalid applicability state")
        if claim.impact is not None and claim.impact not in IMPACTS:
            raise ValueError("J-02 component claim has an invalid impact state")
        if item.component in COMPONENTS and CRITICALITY[item.component][PURPOSES.index(item.purpose)] == "CONDITIONAL":
            if claim.applicability not in APPLICABILITY:
                raise ValueError("conditional J-02 claim must state its applicability independently")
            if claim.applicability in {"APPLIES", "DOES_NOT_APPLY"} and (
                    not claim.applicability_evidence or not _has_text(claim.applicability_basis)):
                raise ValueError("resolved J-02 applicability requires positive evidence and a basis")
        if not claim.complete and claim.missing_route not in {
                None, Outcome.NEED_FACT.value, Outcome.NEED_DECISION.value,
                Outcome.NOT_ASSESSABLE.value}:
            raise ValueError("incomplete J-02 claim has an unsupported missing-information route")
        if any(not isinstance(digest, str) or not _SHA256.fullmatch(digest)
               for digest in claim.evidence_sha256):
            raise ValueError("J-02 component claim has a malformed evidence hash")
        found[pair] = item
    if set(found) != expected_pairs:
        missing = sorted(expected_pairs - set(found))
        raise ValueError(f"J-02 component claim bundle is incomplete: {missing}")
    ordered = tuple(found[key] for key in sorted(found))
    bundle = PreparedJ02ComponentClaims(
        study_key, study_accession, source_matrix_sha256, source_metadata_sha256, ordered,
    )
    oid = id(bundle)
    _VERIFIED_COMPONENT_CLAIMS[oid] = (
        weakref.ref(bundle, lambda _ref, key=oid: _VERIFIED_COMPONENT_CLAIMS.pop(key, None)),
        _component_claims_fingerprint(bundle),
    )
    return bundle


def _claims_for_assessment(value: object, *, study_key: str) -> dict[str, ComponentClaim]:
    if not is_verified_j02_component_claims(value) or value.study_key != study_key:
        raise J02EvidenceError(f"{study_key}: source-linked J-02 component claims are not verified")
    return {f"{item.purpose}:{item.component}": item.claim for item in value.claims}


def prepare_a3_a6_fpkm_component_claims() -> dict[str, PreparedJ02ComponentClaims]:
    """Build bound claims from the already documented A3/A6 evidence inventory.

    Claims are explicitly agent-reported source summaries. Unknown source
    annotation vintages, strandedness, incomplete A6 RunInfo coverage, and
    unknown settings remain unresolved; no clinical/scientific trigger is
    marked inapplicable and no impact is assumed harmless.
    """
    definitions = {
        "A3": {
            "quantification_approach": ("RefSeq exon read-count sum per gene, RPKM; software unidentified (GEO GSM1315779; PMC4057954)", "PMC4057954 Methods and Results; https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSM1315779", "study/cohort", True, ()),
            "read_fragment_assignment_method": ("RefSeq exon read-count sum per gene; assignment software/settings not identified", "PMC4057954 Methods; https://pmc.ncbi.nlm.nih.gov/articles/PMC4057954/", "study/cohort", False, ("Exact assignment software and options are not identified in the reviewed source.",)),
            "ambiguous_multimapping_handling": (None, "https://pmc.ncbi.nlm.nih.gov/articles/PMC4057954/", "study/methods reviewed", False, ("Ambiguous and multimapping policy not explicitly established.",)),
            "gene_level_value_calculation_normalization": ("Source RPKM; T-02 TPM over uploaded study feature universe; T-03 log2(TPM+1.0)", "A3 T-02/T-03 manifests and PMC4057954 Methods; https://pmc.ncbi.nlm.nih.gov/articles/PMC4057954/", "study/run", True, ("T-02/T-03 do not correct upstream read assignment.",)),
            "quantifier_software_identity_version": ("Software unidentified; approved descriptive quantifier_family preserved", "GEO GSM1315779; PMC4057954; https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSM1315779", "sample/study", True, ("Quantifier software/version remains unidentified.",)),
            "relevant_software_settings": (None, "PMC4057954 Methods", "study/methods reviewed", False, ("Quantifier options are not established because software identity is unavailable.",)),
            "read_length": ("80 bp", "GEO GSE54456 Series Matrix cohort fields; PMC4057954 Methods", "sample/cohort", True, ()),
            "library_layout": ("single-end", "GEO GSE54456 Series Matrix cohort fields; PMC4057954 Methods", "sample/cohort", True, ()),
            "strandedness": (None, "GEO GSE54456 Series Matrix and PMC4057954 reviewed; no explicit value", "sample/cohort", False, ("No direct strandedness statement located.",)),
            "library_preparation": ("Illumina mRNA-Seq; poly(A)-selected RNA", "GEO GSM1315779 and PMC4057954 Methods", "sample/cohort", True, ()),
            "source_annotation": ("RefSeq-annotated genes; NCBI Build 37; exact RefSeq annotation release unknown", "PMC4057954 Methods/Results", "study/cohort", False, ("Genome build is not an annotation release.",)),
        },
        "A6": {
            "quantification_approach": ("Cufflinks 2.2.1 gene-level FPKM", "GEO GSE67785 processing fields; PMC4527112 Methods; https://pmc.ncbi.nlm.nih.gov/articles/PMC4527112/", "study/cohort", True, ()),
            "read_fragment_assignment_method": ("TopHat2 2.0.12 alignment; HTSeq 0.5.4p3 gene-feature processing", "GEO GSE67785 processing fields; PMC4527112 Methods", "study/cohort", True, ()),
            "ambiguous_multimapping_handling": (None, "GEO GSE67785 and PMC4527112 reviewed; exact options not stated", "study/methods reviewed", False, ("Ambiguous/multimapping settings are not established.",)),
            "gene_level_value_calculation_normalization": ("Source Cufflinks FPKM; T-02 TPM over uploaded study feature universe; T-03 log2(TPM+1.0)", "GEO GSE67785 and A6 T-02/T-03 manifests; PMC4527112 Methods", "study/run", True, ("T-02/T-03 do not correct upstream read assignment.",)),
            "quantifier_software_identity_version": ("TopHat2 2.0.12; HTSeq 0.5.4p3; Cufflinks 2.2.1", "GEO GSE67785 processing fields; PMC4527112 Methods", "study/cohort", True, ()),
            "relevant_software_settings": (None, "GEO GSE67785 and PMC4527112 reviewed; exact options not stated", "study/methods reviewed", False, ("Relevant quantifier and assignment options are not established.",)),
            "read_length": ("50 bp", "PMC4527112 Methods, High-throughput sequencing", "study/cohort", True, ("Paper reports read length; it does not establish LibraryLayout.",)),
            "library_layout": ("SINGLE for 28 Owner-provided rows", "Owner-provided RunInfo-like table in current conversation", "28 supplied run rows only", False, ("Original URL, retrieval time, query scope and full selected-run completeness are unavailable.",)),
            "strandedness": (None, "GEO GSE67785 metadata and PMC4527112 reviewed; no explicit value", "sample/cohort", False, ("No direct strandedness statement located.",)),
            "library_preparation": ("QIAGEN RNeasy mini extraction; fragmented cDNA sequencing", "GEO GSE67785 processing fields; PMC4527112 Methods", "study/cohort", False, ("Exact library kit and RNA-selection chemistry are not established.",)),
            "source_annotation": ("UCSC gene-model annotation on hg19; exact UCSC annotation release unknown", "GEO GSE67785 metadata; PMC4527112 Methods", "study/cohort", False, ("Assembly label does not establish annotation vintage.",)),
        },
    }
    result = {}
    for key, accession in (("A3", "GSE54456"), ("A6", "GSE67785")):
        matrix_sha = _G1_INPUT_HASHES[key]["matrix"]
        metadata_sha = _G1_INPUT_HASHES[key]["metadata"]
        bound = []
        for component, (value, citation, level, complete, uncertainty) in definitions[key].items():
            purposes = [purpose for purpose, criticality in zip(PURPOSES, CRITICALITY[component])
                        if criticality != "NOT_REQUIRED"]
            for purpose in purposes:
                claim = ComponentClaim(
                    value=value, citation=citation,
                    source_scope=f"{accession}:{component}", source_level=level,
                    evidence_sha256=(metadata_sha,) if level in {"sample/cohort", "study/cohort"} else (),
                    evidence_quality=("owner_provided_source_provenance_unavailable"
                                      if key == "A6" and component == "library_layout"
                                      else "agent_reported_source_inventory"),
                    known_uncertainty=uncertainty, complete=complete,
                    missing_route=(Outcome.NEED_FACT.value if key == "A6" and component == "library_layout"
                                   else Outcome.NOT_ASSESSABLE.value if not complete else None),
                    missing_fact_key=("complete_A6_runinfo_provenance" if key == "A6" and component == "library_layout" else None),
                    applicability=("UNRESOLVED" if CRITICALITY[component][PURPOSES.index(purpose)] == "CONDITIONAL" else None),
                    impact="UNRESOLVED",
                    temporarily_inaccessible=("Original RunInfo export provenance was not supplied.",)
                    if key == "A6" and component == "library_layout" else (),
                )
                bound.append(BoundComponentClaim(
                    key, accession, matrix_sha, metadata_sha, purpose, component, claim,
                ))
        result[key] = prepare_j02_component_claims(
            study_key=key, study_accession=accession,
            source_matrix_sha256=matrix_sha, source_metadata_sha256=metadata_sha,
            claims=bound,
        )
    return result


@dataclass(frozen=True)
class J02StudyEvidence:
    study: str
    source_matrix_sha256: str
    source_metadata_sha256: str
    feature_ids: tuple[str, ...]
    components: Mapping[str, ComponentClaim]
    gene_mapping: GeneMappingResult
    g1_rows: tuple[Mapping[str, str], ...]
    evidence_digest: str
    g1_evidence_sha256: str
    scoped_result_sha256: str
    scoped_category_sha256: str


@dataclass(frozen=True)
class VerifiedG1Pair:
    studies: Mapping[str, J02StudyEvidence]
    reference_sha256: str


@dataclass(frozen=True)
class _PersistedMappingRequest:
    activation: GeneMappingActivation


_VERIFIED_PAIRS: dict[int, tuple[weakref.ref, str]] = {}


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _has_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _route_from_claims(claims: Sequence[ComponentClaim], default: Outcome) -> Outcome:
    routes = {claim.missing_route for claim in claims}
    for outcome in (Outcome.NEED_FACT, Outcome.NEED_DECISION, Outcome.NOT_ASSESSABLE):
        if outcome.value in routes:
            return outcome
    return default


def _json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise J02EvidenceError(f"cannot read valid JSON evidence: {path.name}") from exc
    if not isinstance(value, dict):
        raise J02EvidenceError(f"expected JSON object: {path.name}")
    return value


def _read_g1_rows(path: Path) -> list[dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
    except (OSError, UnicodeError, csv.Error) as exc:
        raise J02EvidenceError(f"cannot read G1 row evidence: {path.name}") from exc
    required = {
        "source_row_index", "source_physical_line", "source_label", "category", "reason",
        "mapped_gene_id", "pair_comparator", "target_mapped_in_comparator",
        "primary_gene_ids", "primary_gtf_seqnames", "non_primary_gene_ids",
        "non_primary_gtf_seqnames", "non_primary_kinds",
    }
    if not rows or not required <= set(rows[0]):
        raise J02EvidenceError(f"G1 evidence schema is incomplete: {path.name}")
    if any(None in row for row in rows):
        raise J02EvidenceError(f"malformed G1 TSV row: {path.name}")
    return rows


def _check_rows(study: str, rows: list[dict[str, str]], feature_ids: Sequence[str],
                mapping: GeneMappingResult, comparator: str) -> None:
    if len(rows) != len(feature_ids):
        raise J02EvidenceError(f"{study}: G1 evidence row count differs from source features")
    indexes = []
    physical_lines = []
    labels = []
    counts: dict[str, int] = {cat: 0 for cat in CATEGORIES}
    mapped_targets: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        try:
            index = int(row["source_row_index"])
        except (TypeError, ValueError) as exc:
            raise J02EvidenceError(f"{study}: invalid source_row_index") from exc
        indexes.append(index)
        try:
            physical_lines.append(int(row["source_physical_line"]))
        except (TypeError, ValueError) as exc:
            raise J02EvidenceError(f"{study}: invalid source_physical_line") from exc
        labels.append(row["source_label"])
        category = row["category"]
        if category not in CATEGORIES or not row["reason"]:
            raise J02EvidenceError(f"{study}: invalid category or missing row reason")
        counts[category] += 1
        if row["pair_comparator"] != comparator:
            raise J02EvidenceError(f"{study}: unexpected G1 comparator binding")
        if row["category"].startswith("MAPPED"):
            target = row["mapped_gene_id"]
            if not target or row["primary_gene_ids"] != target or not row["primary_gtf_seqnames"]:
                raise J02EvidenceError(f"{study}: mapped target lacks primary evidence")
            mapped_targets.setdefault(target, []).append(row)
            if mapping.mapping.get(row["source_label"]) != target:
                raise J02EvidenceError(f"{study}: row target differs from verified mapping result")
        elif row["source_label"] not in mapping.unresolved:
            raise J02EvidenceError(f"{study}: unresolved row is absent from verified mapping result")
    if labels != [str(x) for x in feature_ids]:
        raise J02EvidenceError(f"{study}: G1 source-label order differs from current source features")
    if len(set(indexes)) != len(indexes) or sorted(indexes) != list(range(1, len(rows) + 1)):
        raise J02EvidenceError(f"{study}: source rows are missing or duplicated")
    if len(set(physical_lines)) != len(physical_lines) or any(line < 1 for line in physical_lines):
        raise J02EvidenceError(f"{study}: source physical line identifiers are missing or duplicated")
    duplicate_labels = {x for x, count in Counter(labels).items() if count > 1}
    for row in rows:
        if row["source_label"] in duplicate_labels and row["category"] != "INVALID_OR_DUPLICATE_LABEL":
            raise J02EvidenceError(f"{study}: duplicate source label lacks its classifier category")
        if row["category"] == "INVALID_OR_DUPLICATE_LABEL" and row["reason"] not in {
            "empty_label", "duplicate_source_label", "PAR_Y_suffix",
        }:
            raise J02EvidenceError(f"{study}: invalid/duplicate row reason is unrecognized")
    for target, target_rows in mapped_targets.items():
        expected = "MAPPED_COLLISION" if len(target_rows) > 1 else None
        if expected and any(row["category"] != expected for row in target_rows):
            raise J02EvidenceError(f"{study}: target collision is not completely classified")
        if not expected and target_rows[0]["category"] == "MAPPED_COLLISION":
            raise J02EvidenceError(f"{study}: collision category has no target collision")
    # Mapping and unresolved dictionaries are label-keyed, so they cannot prove
    # row closure; they are cross-checks only after the indexed row table is closed.
    if len(set(labels)) == len(labels):
        if set(labels) != set(mapping.mapping) | set(mapping.unresolved):
            raise J02EvidenceError(f"{study}: result dictionaries do not cover row labels")
        if set(mapping.mapping) & set(mapping.unresolved):
            raise J02EvidenceError(f"{study}: a label is both mapped and unresolved")
    if sum(counts.values()) != len(rows):
        raise J02EvidenceError(f"{study}: category accounting does not close")


def _check_comparator_rows(
    study: str, rows: Sequence[Mapping[str, str]], comparator_rows: Sequence[Mapping[str, str]]
) -> None:
    """Verify shared/study-only claims against the other study's exact target rows."""
    comparator_targets = {
        row["mapped_gene_id"] for row in comparator_rows
        if row["category"].startswith("MAPPED") and row["mapped_gene_id"]
    }
    for row in rows:
        target = row["mapped_gene_id"]
        target_present = bool(target and target in comparator_targets)
        raw_flag = row["target_mapped_in_comparator"]
        if raw_flag not in {"True", "False"}:
            raise J02EvidenceError(f"{study}: comparator presence flag is malformed")
        if (raw_flag == "True") != target_present:
            raise J02EvidenceError(f"{study}: comparator flag lacks matching row-level target evidence")
        if row["category"] == "MAPPED_SHARED" and not target_present:
            raise J02EvidenceError(f"{study}: MAPPED_SHARED lacks comparator target identity")
        if row["category"] == "MAPPED_STUDY_ONLY" and target_present:
            raise J02EvidenceError(f"{study}: MAPPED_STUDY_ONLY target exists in comparator evidence")


def _pair_fingerprint(value: VerifiedG1Pair) -> str:
    payload = {
        study: {
            "matrix": evidence.source_matrix_sha256,
            "metadata": evidence.source_metadata_sha256,
            "features": evidence.feature_ids,
            "rows": [dict(row) for row in evidence.g1_rows],
            "digest": evidence.evidence_digest,
            "mapping": evidence.gene_mapping.to_dict(),
        }
        for study, evidence in value.studies.items()
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                     default=str).encode("utf-8")).hexdigest()


def is_verified_g1_pair(value: object) -> bool:
    if not isinstance(value, VerifiedG1Pair):
        return False
    entry = _VERIFIED_PAIRS.get(id(value))
    return bool(entry and entry[0]() is value and entry[1] == _pair_fingerprint(value))


def verify_g1_evidence_pair(
    *, original_g1_dir: str | Path, scoped_g1_dir: str | Path,
    studies: Mapping[str, tuple[str, Sequence[str], GeneMappingResult,
                                Mapping[str, ComponentClaim], str]],
) -> VerifiedG1Pair:
    """Revalidate pinned G1 evidence against current, verified mapping results."""
    return _verify_g1_evidence_pair(
        original_g1_dir=original_g1_dir, scoped_g1_dir=scoped_g1_dir, studies=studies,
    )


def restore_g1_evidence_pair(
    *, original_g1_dir: str | Path, scoped_g1_dir: str | Path,
    studies: Mapping[str, tuple[str, Sequence[str], GeneMappingActivation,
                                Mapping[str, ComponentClaim], str]],
) -> VerifiedG1Pair:
    """Restore mapping results from pinned G1 files without rerunning mapping.

    A study entry is ``(accession, source_feature_ids, verified_N02_handle,
    claims, metadata_sha256)``. The persisted result is not trusted by its own
    hash: the pinned original/scoped manifests, row-level evidence, summaries,
    category accounting, provenance, N-02 source binding and current feature
    sequence are all revalidated before a runtime mapping result is registered.
    """
    requests = {}
    for study, item in studies.items():
        if not isinstance(item, tuple) or len(item) != 5:
            raise J02EvidenceError(f"{study}: malformed persisted G1 restore input")
        accession, features, activation, claims, metadata_sha = item
        if not isinstance(activation, GeneMappingActivation):
            raise J02EvidenceError(f"{study}: a verified study-scoped N-02 handle is required")
        if (not is_verified_j02_component_claims(claims)
                or claims.study_key != study
                or claims.study_accession != accession
                or claims.source_matrix_sha256 != _G1_INPUT_HASHES.get(study, {}).get("matrix")
                or claims.source_metadata_sha256 != metadata_sha):
            raise J02EvidenceError(f"{study}: source-linked J-02 component claim bundle is missing or mismatched")
        requests[study] = (accession, features, _PersistedMappingRequest(activation),
                           claims, metadata_sha)
    return _verify_g1_evidence_pair(
        original_g1_dir=original_g1_dir, scoped_g1_dir=scoped_g1_dir, studies=requests,
    )


def _verify_g1_evidence_pair(
    *, original_g1_dir: str | Path, scoped_g1_dir: str | Path,
    studies: Mapping[str, tuple[str, Sequence[str], GeneMappingResult | _PersistedMappingRequest,
                                Mapping[str, ComponentClaim], str]],
) -> VerifiedG1Pair:
    """Shared validator for live-map cross-checks and persisted restoration."""
    if set(studies) != {"A3", "A6"}:
        raise J02EvidenceError("J-02 v0.2 G1 verification requires exactly A3 and A6 FPKM")
    original = Path(original_g1_dir).resolve()
    scoped = Path(scoped_g1_dir).resolve()
    manifest_path = original / "sha256_manifest.json"
    summary_path = original / "mapping_summary.json"
    execution_path = original / "execution_summary.json"
    for path, expected in ((manifest_path, _G1_MANIFEST_SHA256),
                           (summary_path, _G1_SUMMARY_SHA256),
                           (execution_path, _G1_EXECUTION_SHA256)):
        if not path.is_file() or _sha(path) != expected:
            raise J02EvidenceError(f"pinned G1 evidence hash mismatch: {path.name}")
    manifest = _json(manifest_path)
    summary = _json(summary_path)
    execution = _json(execution_path)
    if execution.get("sha256_manifest_sha256") != _sha(manifest_path):
        raise J02EvidenceError("G1 execution summary does not bind its manifest")
    if (execution.get("repository_head") != "23f3ef8d8f335a3eb0053d3a2ea8cc5637ad7eaa"
            or execution.get("script_sha256") != _G1_SCRIPT_SHA256):
        raise J02EvidenceError("G1 execution identity differs from the accepted bundle")
    script_info = manifest.get("g1_script", {})
    script_path = Path(script_info.get("path", ""))
    if (script_info.get("sha256") != _G1_SCRIPT_SHA256 or not script_path.is_file()
            or _sha(script_path) != _G1_SCRIPT_SHA256):
        raise J02EvidenceError("hash-pinned G1 classifier is unavailable or changed")
    if _sha(scoped / "A3_execution_manifest.json") != _SCOPED_HASHES["A3_execution_manifest.json"]:
        raise J02EvidenceError("A3 scoped G1 manifest hash mismatch")
    if _sha(scoped / "A6_execution_manifest.json") != _SCOPED_HASHES["A6_execution_manifest.json"]:
        raise J02EvidenceError("A6 scoped G1 manifest hash mismatch")

    verified: dict[str, J02StudyEvidence] = {}
    row_sets: dict[str, list[dict[str, str]]] = {}
    restored_mappings: list[GeneMappingResult] = []
    ref_hashes = set()

    def matches_approved_study_alias(value: object, expected_key: str) -> bool:
        try:
            return study_key_for_study(value) == expected_key  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return False

    for study in ("A3", "A6"):
        accession, features, mapping_or_request, components, metadata_sha256 = studies[study]
        if is_verified_j02_component_claims(components):
            if (components.study_key != study or components.study_accession != accession
                    or components.source_matrix_sha256 != _G1_INPUT_HASHES[study]["matrix"]
                    or components.source_metadata_sha256 != metadata_sha256):
                raise J02EvidenceError(f"{study}: J-02 component claim bundle binding mismatch")
            component_claims = _claims_for_assessment(components, study_key=study)
        elif not components:
            # Keep absent claims visible as NEED_FACT/NOT_ASSESSABLE downstream;
            # caller-supplied plain mappings are never treated as verified.
            component_claims = {}
        else:
            raise J02EvidenceError(f"{study}: J-02 claims must be a verified prepared bundle")
        filename, expected_tsv_hash, summary_key = _ORIGINAL_EVIDENCE[study]
        tsv_path = original / filename
        if _sha(tsv_path) != expected_tsv_hash:
            raise J02EvidenceError(f"{study}: original G1 TSV hash mismatch")
        if manifest.get("outputs", {}).get(filename) != expected_tsv_hash:
            raise J02EvidenceError(f"{study}: G1 manifest does not pin its row evidence")
        expected_hashes = _G1_INPUT_HASHES[study]
        restore_request = isinstance(mapping_or_request, _PersistedMappingRequest)
        if restore_request:
            source_hash = expected_hashes["matrix"]
            activation = mapping_or_request.activation
            if (not is_verified_gene_mapping_activation(
                    activation, study=accession, source_matrix_sha256=source_hash)
                    or activation.verified_decision is None
                    or activation.verified_decision.rule_id != "N-02"):
                raise J02EvidenceError(f"{study}: persisted G1 restoration requires a verified N-02 handle")
            scoped_result_path = scoped / f"{study}_gene_mapping_result.json"
            if _sha(scoped_result_path) != _SCOPED_HASHES.get(scoped_result_path.name):
                raise J02EvidenceError(f"{study}: scoped mapping result hash mismatch")
            persisted = _json(scoped_result_path)
            if (not isinstance(persisted.get("mapping"), dict)
                    or not isinstance(persisted.get("unresolved"), dict)
                    or any(not isinstance(k, str) or not isinstance(v, str)
                           for k, v in {**persisted["mapping"], **persisted["unresolved"]}.items())
                    or set(persisted["mapping"]) & set(persisted["unresolved"])):
                raise J02EvidenceError(f"{study}: persisted mapping dictionaries are malformed or overlap")
            mapping = GeneMappingResult(
                mapping=dict(persisted["mapping"]), unresolved=dict(persisted["unresolved"]),
                annotation_path=persisted.get("annotation_path", ""),
                annotation_release=persisted.get("annotation_release", ""),
                annotation_sha256=persisted.get("annotation_sha256", ""),
                namespace=persisted.get("namespace", ""), activation=activation,
                source_study=accession, source_matrix_sha256=source_hash,
            )
            if (not matches_approved_study_alias(persisted.get("study"), study)
                    or persisted.get("source_study") != accession
                    or persisted.get("source_matrix_sha256") != source_hash
                    or persisted.get("annotation_sha256") != activation.annotation_sha256
                    or persisted.get("namespace") != "symbol"):
                raise J02EvidenceError(f"{study}: persisted mapping does not match its verified activation")
        else:
            mapping = mapping_or_request
            if not is_verified_gene_mapping_result(
                mapping, study=accession, source_matrix_sha256=mapping.source_matrix_sha256 or ""
            ):
                raise J02EvidenceError(f"{study}: runtime N-02 mapping is not verified")
            source_hash = mapping.source_matrix_sha256
        rows = _read_g1_rows(tsv_path)
        manifest_input = manifest.get("inputs", {}).get(
            "A3_RPKM_matrix" if study == "A3" else "A6_FPKM_matrix", {}
        )
        metadata_input = manifest.get("inputs", {}).get(
            "A3_metadata" if study == "A3" else "A6_metadata", {}
        )
        if (not source_hash or mapping.source_study != accession
                or source_hash != expected_hashes["matrix"]
                or metadata_sha256 != expected_hashes["metadata"]
                or manifest_input.get("sha256") != source_hash
                or metadata_input.get("sha256") != metadata_sha256):
            raise J02EvidenceError(f"{study}: runtime mapping source binding is incomplete")
        if mapping.annotation_sha256 != manifest.get("outputs", {}).get("primary_reference_table.tsv"):
            raise J02EvidenceError(f"{study}: pinned mapping reference differs from G1 reference")
        ref_hashes.add(mapping.annotation_sha256)
        closure = summary.get("partition_closure", {}).get(summary_key, {})
        if (closure.get("closed") is not True or closure.get("source_rows") != len(rows)
                or closure.get("evidence_rows") != len(rows)
                or closure.get("category_count_sum") != len(rows)
                or closure.get("category_counts") != {
                    category: sum(row["category"] == category for row in rows)
                    for category in CATEGORIES
                }):
            raise J02EvidenceError(f"{study}: G1 summary does not close over row evidence")
        _check_rows(study, rows, features, mapping, "A6_FPKM" if study == "A3" else "A3")
        row_sets[study] = rows
        scoped_manifest = _json(scoped / f"{study}_execution_manifest.json")
        scoped_result_path = scoped / f"{study}_gene_mapping_result.json"
        scoped_category_path = scoped / f"{study}_G1_category_preservation.json"
        scoped_provenance_path = scoped / f"{study}_gene_mapping_provenance.json"
        scoped_result = _json(scoped_result_path)
        scoped_category = _json(scoped_category_path)
        scoped_provenance = _json(scoped_provenance_path)
        if (_sha(scoped_result_path) != _SCOPED_HASHES[scoped_result_path.name]
                or _sha(scoped_category_path) != _SCOPED_HASHES[scoped_category_path.name]
                or _sha(scoped_provenance_path) != _SCOPED_HASHES[scoped_provenance_path.name]):
            raise J02EvidenceError(f"{study}: scoped G1 artifact hash mismatch")
        if (scoped_manifest.get("mapping_result_sha256") != _sha(scoped_result_path)
                or scoped_manifest.get("category_preservation_sha256") != _sha(scoped_category_path)
                or scoped_manifest.get("provenance_sha256") != _sha(scoped_provenance_path)
                or scoped_provenance.get("steps", [{}])[0].get("outputs", [{}])[0].get("sha256")
                != _sha(scoped_result_path)):
            raise J02EvidenceError(f"{study}: scoped manifest/provenance links do not verify")
        if (not matches_approved_study_alias(scoped_result.get("study"), study)
                or scoped_result.get("source_study") != accession
                or scoped_result.get("source_matrix_sha256") != source_hash
                or scoped_result.get("annotation_sha256") != mapping.annotation_sha256
                or scoped_result.get("mapping") != mapping.mapping
                or scoped_result.get("unresolved") != mapping.unresolved):
            raise J02EvidenceError(f"{study}: scoped mapping result differs from the verified runtime result")
        provenance_inputs = {
            Path(item.get("path", "")).name: item.get("sha256")
            for item in scoped_provenance.get("inputs", [])
            if isinstance(item, dict)
        }
        expected_provenance_inputs = {
            filename: expected_tsv_hash,
            "mapping_summary.json": _G1_SUMMARY_SHA256,
            f"{study}_G1_category_preservation.json": _sha(scoped_category_path),
        }
        for logical_name, expected_digest in expected_provenance_inputs.items():
            if provenance_inputs.get(logical_name) != expected_digest:
                raise J02EvidenceError(f"{study}: scoped provenance input hash mismatch for {logical_name}")
        source_path_hashes = {item.get("sha256") for item in scoped_provenance.get("inputs", [])
                              if isinstance(item, dict)}
        if (source_hash not in source_path_hashes or metadata_sha256 not in source_path_hashes
                or mapping.annotation_sha256 not in source_path_hashes):
            raise J02EvidenceError("scoped provenance does not bind matrix, metadata, and mapping reference hashes")
        if (scoped_manifest.get("study_accession") != accession
                or scoped_manifest.get("study_key") != study
                or scoped_manifest.get("status") != "COMPLETE"
                or scoped_manifest.get("matrix_sha256") != source_hash
                or scoped_manifest.get("metadata_sha256") != metadata_sha256
                or scoped_manifest.get("annotation_sha256") != mapping.annotation_sha256
                or scoped_manifest.get("source_feature_rows") != len(rows)):
            raise J02EvidenceError(f"{study}: scoped G1 study/source/reference binding mismatch")
        dispositions = scoped_category.get("row_dispositions", [])
        category_counts = {category: sum(row["category"] == category for row in rows)
                           for category in CATEGORIES}
        persisted_category_counts = scoped_category.get("category_counts")
        category_counts_match = (
            isinstance(persisted_category_counts, dict)
            and set(persisted_category_counts) <= set(CATEGORIES)
            and all(type(count) is int and count >= 0
                    for count in persisted_category_counts.values())
            and all(persisted_category_counts.get(category, 0) == category_counts[category]
                    for category in CATEGORIES)
        )
        if (len(dispositions) != len(rows)
                or [(r.get("source_label"), r.get("category")) for r in dispositions]
                != [(r["source_label"], r["category"]) for r in rows]
                or scoped_category.get("source_feature_row_count") != len(rows)
                or not category_counts_match
                or scoped_category.get("all_rows_exactly_one_canonical_category") is not True
                or scoped_category.get("source_label_order_matches_matrix") is not True):
            raise J02EvidenceError(f"{study}: category-preservation rows differ from original G1 evidence")
        digest = hashlib.sha256((expected_tsv_hash + _sha(scoped_result_path)
                                 + _sha(scoped_category_path)).encode("ascii")).hexdigest()
        verified[study] = J02StudyEvidence(
            study=accession, source_matrix_sha256=source_hash,
            source_metadata_sha256=metadata_sha256,
            feature_ids=tuple(str(x) for x in features), components=component_claims,
            gene_mapping=mapping, g1_rows=tuple(rows), evidence_digest=digest,
            g1_evidence_sha256=expected_tsv_hash,
            scoped_result_sha256=_sha(scoped_result_path),
            scoped_category_sha256=_sha(scoped_category_path),
        )
        if restore_request:
            restored_mappings.append(mapping)
    _check_comparator_rows("A3", row_sets["A3"], row_sets["A6"])
    _check_comparator_rows("A6", row_sets["A6"], row_sets["A3"])
    if len(ref_hashes) != 1:
        raise J02EvidenceError("A3 and A6 G1 evidence do not share the pinned mapping reference")
    pair = VerifiedG1Pair(verified, next(iter(ref_hashes)))
    _VERIFIED_PAIRS[id(pair)] = (
        weakref.ref(pair, lambda _ref, key=id(pair): _VERIFIED_PAIRS.pop(key, None)),
        _pair_fingerprint(pair),
    )
    registered_mappings: list[GeneMappingResult] = []
    for mapping in restored_mappings:
        try:
            _register_persisted_g1_mapping_result(mapping, verified_g1_pair=pair)
            registered_mappings.append(mapping)
        except (TypeError, ValueError) as exc:
            _VERIFIED_PAIRS.pop(id(pair), None)
            for registered in registered_mappings:
                _unregister_persisted_g1_mapping_result(registered)
            raise J02EvidenceError("persisted mapping failed verified G1 registration") from exc
    return pair


def _e1_eligible(component: str, purpose: str, criticality: str,
                 left: ComponentClaim | None, right: ComponentClaim | None) -> bool:
    """E1 eligibility; equality of values is part of the test."""
    if (purpose != E1_PURPOSE or component not in E1_COMPONENTS
            or criticality != "CONDITIONAL" or left is None or right is None):
        return False
    for claim in (left, right):
        if (claim.complete is not True or claim.conflicting_evidence
                or claim.temporarily_inaccessible
                or claim.sample_scope != SAMPLE_SCOPE_ALL
                or claim.value is None
                or (isinstance(claim.value, str) and not claim.value.strip())
                or not _has_text(claim.citation) or not _has_text(claim.source_scope)
                or not _has_text(claim.source_level)
                or not claim.evidence_sha256
                or any(not isinstance(h, str) or not _SHA256.fullmatch(h)
                       for h in claim.evidence_sha256)
                or (claim.applicability is not None and claim.applicability not in APPLICABILITY)
                or (claim.impact is not None and claim.impact not in IMPACTS)):
            return False
        try:
            json.dumps(claim.value, allow_nan=False)
        except (TypeError, ValueError):
            return False
    if not any(c.applicability in (None, "UNRESOLVED") for c in (left, right)):
        return False        # applicability resolved on both sides: E1 not needed
    return left.value == right.value


def _component_outcome(component: str, purpose: str, left: ComponentClaim | None,
                       right: ComponentClaim | None, *,
                       study_labels: tuple[str, str] = ("left", "right")) -> tuple[Outcome, str, dict, tuple[str, ...]]:
    criticality = CRITICALITY[component][0 if purpose == "J02-P1" else 1]
    evidence = {"purpose": purpose, "component": component, "criticality": criticality,
                "impact": "UNRESOLVED"}
    # NOT_REQUIRED describes purpose scope; it does not create an evidence demand.
    if criticality == "NOT_REQUIRED":
        return Outcome.PASS, "component is not required for this purpose", evidence, ()
    claims = {study_labels[0]: left, study_labels[1]: right}
    e1 = _e1_eligible(component, purpose, criticality, left, right)
    if e1:
        evidence["evidence_policy"] = "E1"
        evidence["applicability_determination"] = E1_APPLICABILITY
    missing_routes: list[Outcome] = []
    for side, claim in claims.items():
        if claim is None:
            missing_routes.append(Outcome.NEED_FACT)
            evidence.setdefault("missing_claims", []).append(side)
            evidence.setdefault("missing_fact_keys", []).append(
                f"{purpose}:{side}:{component}:source_value_or_evidence"
            )
            continue
        if not isinstance(claim.complete, bool):
            evidence.setdefault("invalid_evidence", []).append(f"{side}:complete_not_boolean")
            missing_routes.append(Outcome.NOT_ASSESSABLE)
            continue
        if claim.temporarily_inaccessible:
            evidence.setdefault("temporarily_inaccessible", {})[side] = list(
                claim.temporarily_inaccessible
            )
        evidence.setdefault("claims", {})[side] = {
            "value": claim.value,
            "citation": claim.citation,
            "source_scope": claim.source_scope,
            "source_level": claim.source_level,
            "evidence_sha256": list(claim.evidence_sha256),
            "evidence_quality": claim.evidence_quality,
            "complete": claim.complete,
            "known_uncertainty": list(claim.known_uncertainty),
        }
        if claim.applicability is not None and claim.applicability not in APPLICABILITY:
            evidence.setdefault("invalid_evidence", []).append(f"{side}:invalid_applicability")
            missing_routes.append(Outcome.NOT_ASSESSABLE)
        if claim.impact is not None and claim.impact not in IMPACTS:
            evidence.setdefault("invalid_evidence", []).append(f"{side}:invalid_impact")
            missing_routes.append(Outcome.NOT_ASSESSABLE)
        try:
            json.dumps(claim.value, allow_nan=False)
        except (TypeError, ValueError):
            evidence.setdefault("invalid_evidence", []).append(f"{side}:value_not_json_safe")
            missing_routes.append(Outcome.NOT_ASSESSABLE)
        if claim.conflicting_evidence:
            evidence.setdefault("conflicting_evidence", {})[side] = list(claim.conflicting_evidence)
            route = claim.missing_route
            if route not in {Outcome.NEED_FACT.value, Outcome.NEED_DECISION.value,
                             Outcome.NOT_ASSESSABLE.value}:
                route = Outcome.NEED_FACT.value
            missing_routes.append(Outcome(route))
        if criticality == "CONDITIONAL":
            evidence.setdefault("applicability", {})[side] = claim.applicability
            evidence.setdefault("applicability_basis", {})[side] = claim.applicability_basis
            evidence.setdefault("applicability_evidence", {})[side] = list(
                claim.applicability_evidence
            )
            if e1 and claim.applicability in (None, "UNRESOLVED"):
                pass        # E1: outcome-invariant; completeness checks below still apply
            elif claim.applicability not in APPLICABILITY:
                # Do not infer that an unknown trigger fact is obtainable.
                # Callers must identify an acquisition path before this is a
                # NEED_FACT; otherwise the applicability is not assessable.
                route = claim.missing_route
                if route not in {Outcome.NEED_FACT.value, Outcome.NEED_DECISION.value,
                                 Outcome.NOT_ASSESSABLE.value}:
                    route = Outcome.NOT_ASSESSABLE.value
                missing_routes.append(Outcome(route))
                input_key = f"{purpose}:{side}:{component}:applicability"
                key_name = "missing_fact_keys" if route == Outcome.NEED_FACT.value else "unresolved_inputs"
                evidence.setdefault(key_name, []).append(input_key)
                continue
            elif claim.applicability == "UNRESOLVED":
                route = claim.missing_route
                if route not in {Outcome.NEED_FACT.value, Outcome.NEED_DECISION.value,
                                 Outcome.NOT_ASSESSABLE.value}:
                    route = Outcome.NOT_ASSESSABLE.value
                missing_routes.append(Outcome(route))
                if route == Outcome.NEED_FACT.value:
                    evidence.setdefault("missing_fact_keys", []).append(
                        f"{purpose}:{side}:{claim.source_scope}:{claim.missing_fact_key or component + ':applicability'}"
                    )
                continue
            elif (not claim.applicability_evidence or not _has_text(claim.applicability_basis)
                    or not _has_text(claim.citation) or not _has_text(claim.source_scope)):
                route = claim.missing_route
                if route not in {Outcome.NEED_FACT.value, Outcome.NEED_DECISION.value,
                                 Outcome.NOT_ASSESSABLE.value}:
                    route = Outcome.NOT_ASSESSABLE.value
                missing_routes.append(Outcome(route))
                input_key = (f"{purpose}:{side}:{claim.source_scope}:"
                             f"{claim.missing_fact_key or component + ':applicability_evidence'}")
                key_name = "missing_fact_keys" if route == Outcome.NEED_FACT.value else "unresolved_inputs"
                evidence.setdefault(key_name, []).append(input_key)
            if claim.applicability == "DOES_NOT_APPLY":
                # Positive evidence resolves applicability; an irrelevant value
                # need not be fabricated or used to infer a difference.
                continue
        if not claim.complete:
            route = claim.missing_route
            if route not in {Outcome.NEED_FACT.value, Outcome.NEED_DECISION.value,
                             Outcome.NOT_ASSESSABLE.value}:
                route = Outcome.NEED_FACT.value
            missing_routes.append(Outcome(route))
            if route == Outcome.NEED_FACT.value:
                evidence.setdefault("missing_fact_keys", []).append(
                    f"{purpose}:{side}:{claim.source_scope}:{claim.missing_fact_key or component + ':value'}"
                )
            continue
        if (claim.value is None or (isinstance(claim.value, str) and not claim.value.strip())
                or not _has_text(claim.citation) or not _has_text(claim.source_scope)
                or not _has_text(claim.source_level)):
            missing_routes.append(Outcome.NEED_FACT)
            evidence.setdefault("missing_fact_keys", []).append(
                f"{purpose}:{side}:{claim.source_scope}:{claim.missing_fact_key or component + ':value'}"
            )
        if claim.evidence_sha256 and any(
            not isinstance(h, str) or not _SHA256.fullmatch(h) for h in claim.evidence_sha256
        ):
            missing_routes.append(Outcome.NOT_ASSESSABLE)
    if missing_routes:
        priority = (Outcome.BLOCKED, Outcome.NEED_FACT, Outcome.NEED_DECISION,
                    Outcome.NOT_ASSESSABLE)
        evidence["unresolved_routes"] = list(dict.fromkeys(route.value for route in missing_routes))
        if "missing_fact_keys" in evidence:
            evidence["missing_fact_keys"] = list(dict.fromkeys(evidence["missing_fact_keys"]))
        chosen = next((outcome for outcome in priority if outcome in missing_routes), Outcome.NEED_FACT)
        return chosen, "required evidence or applicability is incomplete", evidence, ()
    if criticality == "CONDITIONAL" and all(claim.applicability == "DOES_NOT_APPLY"
                                             for claim in claims.values()):
        evidence["impact"] = None
        evidence["impact_assessed"] = False
        return Outcome.PASS, "positive evidence establishes that the conditional mechanism does not apply", evidence, ()
    lv = left.value if left else None
    rv = right.value if right else None
    different = lv != rv
    evidence.update({"left_value": lv, "right_value": rv, "difference_observed": different})
    relevant_claims = [claim for claim in claims.values() if claim is not None]
    impacts = [claim.impact for claim in relevant_claims]
    if not impacts or any(item is None for item in impacts):
        impact = "UNRESOLVED"
    elif len(set(impacts)) > 1:
        evidence["conflicting_impacts"] = impacts
        return Outcome.NEED_DECISION, "impact assessments conflict and require adjudication", evidence, ()
    else:
        impact = impacts[0]
    evidence["impact"] = impact
    if not different:
        if e1:
            return (Outcome.PASS, "E1: both studies document the same value (complete, cited, "
                    "file-bound, all included samples, uncontradicted); applicability not "
                    "determined and outcome-invariant", evidence, ())
        return Outcome.PASS, "component values agree and evidence is sufficient", evidence, ()
    if impact == "NO_DEMONSTRATED_IMPACT":
        if (not any(claim.impact_basis for claim in relevant_claims)
                or not any(claim.impact_evidence for claim in relevant_claims)):
            return (_route_from_claims(relevant_claims, Outcome.NOT_ASSESSABLE),
                    "no-demonstrated-impact claim lacks its evidence basis", evidence, ())
        evidence["impact_basis"] = [claim.impact_basis for claim in relevant_claims]
        evidence["impact_evidence"] = [ref for claim in relevant_claims for ref in claim.impact_evidence]
        return Outcome.PASS, "difference documented; sufficient evidence found no demonstrated impact", evidence, ()
    if impact == "BOUNDED":
        adjudications = [claim.bounded_limits_purpose for claim in relevant_claims]
        adjudication_evidence = [ref for claim in relevant_claims for ref in claim.purpose_adjudication_evidence]
        adjudication_bases = [claim.purpose_adjudication_basis for claim in relevant_claims]
        if (any(value is None for value in adjudications) or not adjudication_evidence
                or any(not basis for basis in adjudication_bases)):
            acquisition_routes = {claim.missing_route for claim in relevant_claims}
            if Outcome.NEED_FACT.value in acquisition_routes:
                return Outcome.NEED_FACT, "bounded-impact adjudication needs an obtainable fact", evidence, ()
            if Outcome.NOT_ASSESSABLE.value in acquisition_routes:
                return Outcome.NOT_ASSESSABLE, "bounded-impact adjudication evidence has no supported acquisition path", evidence, ()
            return Outcome.NEED_DECISION, "bounded impact lacks a purpose-specific adjudication", evidence, ()
        if all(value is False for value in adjudications):
            evidence["bounded_impact_basis"] = adjudication_bases
            evidence["bounded_impact_evidence"] = adjudication_evidence
            return Outcome.PASS, "difference documented; evidence-supported bound does not limit this purpose", evidence, ()
        if all(value is True for value in adjudications):
            evidence["bounded_impact_basis"] = [claim.purpose_adjudication_basis for claim in relevant_claims]
            evidence["bounded_impact_evidence"] = adjudication_evidence
            return Outcome.LIMITATION, "evidence-supported bound limits the assessed purpose", evidence, (
                "Purpose-specific bounded impact retained as a limitation.",
            )
        return Outcome.NEED_DECISION, "bounded-impact adjudications conflict", evidence, ()
    if impact == "MATERIAL":
        achievable = [claim.purpose_achievable for claim in relevant_claims]
        evidence["purpose_achievable"] = achievable
        if all(value is False for value in achievable):
            if all(claim.impact_basis and claim.impact_evidence for claim in relevant_claims):
                return Outcome.BLOCKED, "evidence establishes that the assessed purpose cannot be achieved within scope", evidence, ()
            return (_route_from_claims(relevant_claims, Outcome.NEED_DECISION),
                    "evidence does not establish scoped impossibility; disposition remains for review", evidence, ())
        return Outcome.NEED_DECISION, "acceptance of material impact requires scientific/Owner judgment", evidence, ()
    # UNRESOLVED impact routes by the evidence-acquisition path, not by the difference itself.
    routes = [claim.missing_route for claim in relevant_claims if claim.missing_route]
    if Outcome.NEED_FACT.value in routes:
        return Outcome.NEED_FACT, "impact unresolved; a specific obtainable fact is required", evidence, ()
    if Outcome.NEED_DECISION.value in routes:
        return Outcome.NEED_DECISION, "impact evidence is sufficient but disposition requires a decision", evidence, ()
    return Outcome.NOT_ASSESSABLE, "impact cannot be assessed and no fact-acquisition route remains", evidence, ()


def _mapping_evidence_record(pair: VerifiedG1Pair, purpose: str) -> AssessmentRecord:
    by_study = {}
    for study_key, study in pair.studies.items():
        counts = Counter(row["category"] for row in study.g1_rows)
        shared_targets = {
            row["mapped_gene_id"] for row in study.g1_rows
            if row["category"] == "MAPPED_SHARED"
        }
        by_study[study_key] = {
            "study": study.study,
            "source_matrix_sha256": study.source_matrix_sha256,
            "source_metadata_sha256": study.source_metadata_sha256,
            "source_feature_rows": len(study.g1_rows),
            "category_counts": {category: counts.get(category, 0) for category in CATEGORIES},
            "row_accounting_closed": sum(counts.values()) == len(study.g1_rows),
            "g1_row_evidence_sha256": study.g1_evidence_sha256,
            "scoped_mapping_result_sha256": study.scoped_result_sha256,
            "scoped_category_preservation_sha256": study.scoped_category_sha256,
            "verified_shared_target_count": len(shared_targets),
            "p1_shared_identity_row_count": counts.get("MAPPED_SHARED", 0),
            "p1_explicitly_accounted_out_of_scope_row_count": (
                len(study.g1_rows) - counts.get("MAPPED_SHARED", 0)
            ),
        }
    evidence = {
        "purpose": purpose,
        "component": "mapping_reference_feature_mapping_evidence",
        "criticality": "REQUIRED",
        "mapping_reference_sha256": pair.reference_sha256,
        "studies": by_study,
        "p1_shared_identity_scope": purpose == "J02-P1",
        "feature_dispositions": "See the hash-linked row-level G1 evidence identified above; every source row has one category and reason.",
    }
    return AssessmentRecord(
        check_id=f"J-02.{purpose}.mapping_reference_feature_mapping_evidence",
        rule_id="J-02", rule_version=rule_versions.rule_version("J-02"),
        scope="A3+GSE54456+A6+GSE67785-FPKM", outcome=Outcome.PASS,
        evidence=evidence, confidence=None, limitations=(),
        decision_basis=("verified G1 row evidence closes over every source feature; P1 eligibility is limited to "
                        "MAPPED_SHARED targets cross-checked against comparator rows"),
    )


def assess_j02_pair(pair: VerifiedG1Pair) -> tuple[AssessmentRecord, ...]:
    if not is_verified_g1_pair(pair):
        raise J02EvidenceError("J-02 requires a live, verified hash-linked G1 pair")
    left, right = pair.studies["A3"], pair.studies["A6"]
    records = []
    for purpose in PURPOSES:
        records.append(_mapping_evidence_record(pair, purpose))
    for purpose in PURPOSES:
        for component in COMPONENTS:
            if component == "mapping_reference_feature_mapping_evidence":
                # This required component is supplied by the verified reference
                # and the closed row-level/comparator evidence above.
                continue
            outcome, basis, evidence, limitations = _component_outcome(
                component, purpose,
                pair.studies["A3"].components.get(f"{purpose}:{component}",
                                                   pair.studies["A3"].components.get(component)),
                pair.studies["A6"].components.get(f"{purpose}:{component}",
                                                   pair.studies["A6"].components.get(component)),
                study_labels=(pair.studies["A3"].study, pair.studies["A6"].study),
            )
            records.append(AssessmentRecord(
                check_id=f"J-02.{purpose}.{component}", rule_id="J-02",
                rule_version=rule_versions.rule_version("J-02"), scope="A3+GSE54456+A6+GSE67785-FPKM",
                outcome=outcome, evidence={**evidence,
                    "g1_evidence_digest": {"A3": left.evidence_digest, "A6": right.evidence_digest},
                    "mapping_reference_sha256": pair.reference_sha256},
                confidence=None, limitations=limitations, decision_basis=basis,
            ))
    return tuple(records)


def assess_j02_missing_g1_evidence(
    left_study: str, right_study: str,
    left_components: Mapping[str, ComponentClaim] | None = None,
    right_components: Mapping[str, ComponentClaim] | None = None,
) -> tuple[AssessmentRecord, ...]:
    """Fail closed while keeping every J-02 component/purpose visible."""
    if not left_study or not right_study or left_study == right_study:
        raise ValueError("J-02 requires two distinct study scopes")
    left_components = left_components or {}
    right_components = right_components or {}
    records = []
    scope = f"{left_study}+{right_study}"
    for purpose in PURPOSES:
        for component in COMPONENTS:
            left = left_components.get(component)
            right = right_components.get(component)
            if component == "mapping_reference_feature_mapping_evidence":
                outcome = Outcome.NEED_FACT
                basis = "verified hash-linked J-01 row and comparator evidence is required"
                evidence = {"purpose": purpose, "component": component,
                            "criticality": "REQUIRED", "verified_g1_pair": False,
                            "missing_fact_key": f"{purpose}:verified_g1_row_evidence:{scope}"}
                limitations = ()
            else:
                outcome, basis, evidence, limitations = _component_outcome(
                    component, purpose, left, right, study_labels=(left_study, right_study)
                )
            records.append(AssessmentRecord(
                check_id=f"J-02.{purpose}.{component}", rule_id="J-02",
                rule_version=rule_versions.rule_version("J-02"), scope=scope,
                outcome=outcome, evidence=evidence, confidence=None,
                limitations=limitations, decision_basis=basis,
            ))
    return tuple(records)


# ---------- J-02 v0.3 tiered missing-evidence and scenario-trigger evaluator (AMEND-V1-J02-0.3) ----------

J02_V03_TIERS: dict[str, str] = {
    "gene_level_value_calculation_normalization": "ESSENTIAL_SCALE",
    "quantification_approach": "SUPPORTING_CONDITIONAL",
    "source_annotation": "SUPPORTING_CONDITIONAL",
    "library_preparation": "SUPPORTING_CONDITIONAL",
    "library_layout": "SUPPORTING_CONDITIONAL",
    "read_length": "SUPPORTING_CONDITIONAL",
    "quantifier_software_identity_version": "SUPPORTING",
    "read_fragment_assignment_method": "SCENARIO_DEPENDENT",
    "ambiguous_multimapping_handling": "SCENARIO_DEPENDENT",
    "strandedness": "SCENARIO_DEPENDENT",
    "relevant_software_settings": "SUPPORTING_CONDITIONAL",
    "mapping_reference_feature_mapping_evidence": "ESSENTIAL",
}


def _claim_is_missing_or_incomplete(
    claim: ComponentClaim | None,
    criticality: str,
    e1: bool,
) -> bool:
    if claim is None:
        return True
    if not isinstance(claim.complete, bool) or not claim.complete:
        return True
    if (
        claim.value is None
        or (isinstance(claim.value, str) and not claim.value.strip())
        or not _has_text(claim.citation)
        or not _has_text(claim.source_scope)
        or not _has_text(claim.source_level)
    ):
        return True
    if criticality == "CONDITIONAL" and not (e1 and claim.applicability in (None, "UNRESOLVED")):
        if claim.applicability not in APPLICABILITY or claim.applicability == "UNRESOLVED":
            return True
        if not claim.applicability_evidence or not _has_text(claim.applicability_basis):
            return True
    return False


def _route_to_outcome(route: str | None) -> Outcome:
    if route == "blocked":
        return Outcome.BLOCKED
    if route == "need_decision":
        return Outcome.NEED_DECISION
    if route == "not_assessable":
        return Outcome.NOT_ASSESSABLE
    return Outcome.NEED_FACT


def evaluate_j02_v03_component(
    component: str,
    purpose: str,
    left: ComponentClaim | None,
    right: ComponentClaim | None,
    *,
    study_labels: tuple[str, str] = ("left", "right"),
    policy_context: Mapping[str, Any] | None = None,
) -> tuple[Outcome, str, dict, tuple[str, ...]]:
    """J-02 v0.3 tiered component evaluation (AMEND-V1-J02-0.3).

    Missing evidence never emits PASS: non-triggered Supporting / Scenario-Dependent gaps
    emit LIMITATION (with limitation_kind='documentation_gap' and
    plausible_quantitative_impact=False); essential gaps or triggered scenarios escalate
    to NEED_FACT, NEED_DECISION, or BLOCKED.
    """
    criticality = CRITICALITY[component][0 if purpose == "J02-P1" else 1]
    if criticality == "NOT_REQUIRED":
        return _component_outcome(component, purpose, left, right, study_labels=study_labels)

    ctx = policy_context or {}
    claims = {study_labels[0]: left, study_labels[1]: right}
    e1 = _e1_eligible(component, purpose, criticality, left, right)

    # Hard validation / conflicting evidence always delegates cleanly to fail closed.
    for claim in (left, right):
        if claim is not None and (
            not isinstance(claim.complete, bool)
            or bool(claim.conflicting_evidence)
            or (claim.applicability is not None and claim.applicability not in APPLICABILITY)
            or (claim.impact is not None and claim.impact not in IMPACTS)
        ):
            return _component_outcome(component, purpose, left, right, study_labels=study_labels)

    left_missing = _claim_is_missing_or_incomplete(left, criticality, e1)
    right_missing = _claim_is_missing_or_incomplete(right, criticality, e1)

    if not left_missing and not right_missing:
        # Space-specific / observable scenario triggers apply even when claim containers are complete
        # (e.g., SP-C counting_semantics conflict, SP-C E1+E2, SP-T effective_length_class mismatch).
        space_trig_route: str | None = None
        space_trig_reason = ""
        if component == "gene_level_value_calculation_normalization" and ctx.get("scale_contradicted"):
            space_trig_route = "blocked"
            space_trig_reason = "declared expression scale contradicts observed matrix numeric properties or verified source evidence"
        elif component == "quantification_approach" and ctx.get("quantification_trigger") in {"need_fact", "need_decision", "blocked"}:
            space_trig_route = str(ctx["quantification_trigger"])
            space_trig_reason = str(ctx.get("quantification_reason") or "quantification estimand requires verification or decision")
        elif component in {"read_fragment_assignment_method", "ambiguous_multimapping_handling"} and ctx.get("counting_trigger") in {"need_fact", "need_decision"}:
            space_trig_route = str(ctx["counting_trigger"])
            space_trig_reason = str(ctx.get("counting_reason") or f"{component}: counting semantics conflict requires resolution")
        elif component == "strandedness" and ctx.get("strandedness_trigger") in {"need_fact", "need_decision"}:
            space_trig_route = str(ctx["strandedness_trigger"])
            space_trig_reason = str(ctx.get("strandedness_reason") or "strandedness conflict requires resolution")
        elif component == "relevant_software_settings" and ctx.get("conflicting_software_settings"):
            space_trig_route = "need_decision"
            space_trig_reason = "conflicting non-standard software settings require adjudication"
        if space_trig_route is not None:
            ev = {
                "purpose": purpose, "component": component, "tier": J02_V03_TIERS[component],
                "left_value": left.value if left else None, "right_value": right.value if right else None,
                "plausible_quantitative_impact": True, "trigger": space_trig_route,
            }
            return _route_to_outcome(space_trig_route), space_trig_reason, ev, ()

        # Both claims complete; check v0.3 purpose/scenario overrides when values differ and impact is unresolved.
        if left is not None and right is not None and left.value != right.value:
            unresolved_impact = left.impact in (None, "UNRESOLVED") or right.impact in (None, "UNRESOLVED")
            if component == "gene_level_value_calculation_normalization" and unresolved_impact and ctx.get("spp_harmonized_mixed_scales"):
                ev = {
                    "purpose": purpose, "component": component, "tier": J02_V03_TIERS[component],
                    "left_value": left.value, "right_value": right.value, "difference_observed": True,
                    "limitation_kind": "spp_t01_harmonized_mixed_scales",
                    "plausible_quantitative_impact": True,
                }
                msg = (
                    f"Mixed SP-P source representations ({left.value} vs {right.value}) are harmonized "
                    "to log2(CPM + c_P) via T-01; does not imply SP-C equivalence or preserve composition factors."
                )
                return Outcome.LIMITATION, msg, ev, (msg,)
            if (
                component == "gene_level_value_calculation_normalization"
                and unresolved_impact
                and ctx.get("spt_t02_harmonized_mixed_scales")
                and not ctx.get("scale_contradicted")
            ):
                ev = {
                    "purpose": purpose, "component": component, "tier": J02_V03_TIERS[component],
                    "left_value": left.value, "right_value": right.value, "difference_observed": True,
                    "limitation_kind": "spt_t02_harmonized_mixed_scales",
                    "plausible_quantitative_impact": True,
                }
                msg = (
                    f"Mixed SP-T source representations ({left.value} vs {right.value}) were harmonized by T-02 "
                    "converting FPKM/RPKM to TPM over the study's uploaded gene universe; this does not prove "
                    "effective-length equivalence or full quantitative equivalence."
                )
                return Outcome.LIMITATION, msg, ev, (msg,)
            if component == "quantification_approach" and unresolved_impact and ctx.get("spp_harmonized_mixed_scales"):
                ev = {
                    "purpose": purpose, "component": component, "tier": J02_V03_TIERS[component],
                    "left_value": left.value, "right_value": right.value, "difference_observed": True,
                    "limitation_kind": "spp_mixed_quantification_approach",
                    "plausible_quantitative_impact": True,
                }
                msg = (
                    f"Differing quantification approaches ({left.value} vs {right.value}) across SP-P "
                    "harmonized representations are disclosed as a quantitative limitation (does not imply SP-C equivalence)."
                )
                return Outcome.LIMITATION, msg, ev, (msg,)
            if component == "library_preparation" and unresolved_impact:
                trig = ctx.get("library_prep_trigger")
                if trig in {"need_fact", "need_decision", "blocked"}:
                    ev = {
                        "purpose": purpose, "component": component, "tier": J02_V03_TIERS[component],
                        "left_value": left.value, "right_value": right.value, "difference_observed": True,
                        "plausible_quantitative_impact": True, "trigger": trig,
                    }
                    return _route_to_outcome(trig), "library preparation mismatch requires review under stated purpose", ev, ()
                if ctx.get("same_selection_class_diff_kit"):
                    ev = {
                        "purpose": purpose, "component": component, "tier": J02_V03_TIERS[component],
                        "left_value": left.value, "right_value": right.value, "difference_observed": True,
                        "limitation_kind": "same_selection_class_kit_platform_difference",
                        "plausible_quantitative_impact": False,
                    }
                    return (
                        Outcome.LIMITATION,
                        "same RNA-selection class across different kits/platforms (matching selection class does not prove equivalence; platform difference alone without chemistry/protocol conflict does not establish quantitative impact)",
                        ev,
                        ("Library preparation kit/platform differs within same RNA-selection class (non-blocking limitation; no demonstrated protocol conflict).",),
                    )
            if component in {"library_layout", "read_length"} and unresolved_impact:
                trig = ctx.get("layout_length_trigger")
                if trig in {"need_fact", "need_decision"}:
                    ev = {
                        "purpose": purpose, "component": component, "tier": J02_V03_TIERS[component],
                        "left_value": left.value, "right_value": right.value, "difference_observed": True,
                        "plausible_quantitative_impact": True,
                        "read_spec_attempted": bool(ctx.get("read_spec_attempted", False)),
                    }
                    return _route_to_outcome(trig), f"{component} disparity may materially affect integration purpose", ev, ()
                if trig == "exploratory_limitation":
                    ev = {
                        "purpose": purpose, "component": component, "tier": J02_V03_TIERS[component],
                        "left_value": left.value, "right_value": right.value, "difference_observed": True,
                        "limitation_kind": "exploratory_layout_read_length_disparity",
                        "plausible_quantitative_impact": True,
                        "assessed_purpose": "exploratory_analysis_and_pattern_discovery",
                        "read_spec_attempted": bool(ctx.get("read_spec_attempted", False)),
                    }
                    msg = (
                        f"{component} disparity ({left.value} vs {right.value}) evaluated under default "
                        "Exploratory Analysis & Pattern Discovery purpose (non-blocking limitation; does not prove incompatibility)"
                    )
                    return Outcome.LIMITATION, msg, ev, (msg,)
        out, basis, ev, lims = _component_outcome(component, purpose, left, right, study_labels=study_labels)
        ev["tier"] = J02_V03_TIERS[component]
        has_hash = all(c is not None and bool(c.evidence_sha256) for c in (left, right))
        ev["evidence_status"] = "source_verified" if has_hash else "complete"
        if out is Outcome.LIMITATION and "plausible_quantitative_impact" not in ev:
            ev["plausible_quantitative_impact"] = True
        return out, basis, ev, lims

    # At least one side has missing or incomplete evidence -> NEVER PASS.
    any_present = (left is not None) or (right is not None)
    ev_status = "partially_supported" if any_present else "unavailable"
    missing_sides = [s for s, c in claims.items() if _claim_is_missing_or_incomplete(c, criticality, e1)]
    base_ev: dict[str, Any] = {
        "purpose": purpose,
        "component": component,
        "criticality": criticality,
        "tier": J02_V03_TIERS[component],
        "evidence_status": ev_status,
        "missing_claims": missing_sides,
        "claims": {
            s: (
                None if c is None else {
                    "value": c.value, "citation": c.citation, "complete": c.complete,
                    "evidence_sha256": list(c.evidence_sha256), "evidence_quality": c.evidence_quality,
                    "known_uncertainty": list(c.known_uncertainty),
                }
            )
            for s, c in claims.items()
        },
    }

    # Check scenario triggers & essential components
    trigger_route: str | None = None
    trigger_reason = ""
    if component == "gene_level_value_calculation_normalization":
        if ctx.get("scale_contradicted"):
            trigger_route, trigger_reason = "blocked", "declared expression scale contradicts observed matrix numeric properties or verified source evidence"
        elif ctx.get("scale_unavailable_exploratory"):
            base_ev["limitation_kind"] = "unavailable_scale_exploratory_only"
            base_ev["plausible_quantitative_impact"] = True
            base_ev["assessed_purpose"] = "exploratory_analysis_and_pattern_discovery"
            exp_msg = (
                "expression scale is unknown/unavailable after authoritative source search; preserved verbatim "
                "without scale assumption under default Exploratory Analysis & Pattern Discovery purpose"
            )
            return Outcome.LIMITATION, exp_msg, base_ev, (exp_msg,)
        elif not ctx.get("scale_verified_or_confirmed", False):
            trigger_route, trigger_reason = "need_fact", "expression representation scale is not source-verified or user-confirmed"
        elif ctx.get("cross_scale_unverified_norm"):
            trigger_route, trigger_reason = "need_fact", "cross-scale FPKM vs RPKM pairing requires verified normalization calculation claims"
    elif component == "quantification_approach":
        if ctx.get("quantification_trigger") in {"need_fact", "need_decision", "blocked"}:
            trigger_route = str(ctx["quantification_trigger"])
            trigger_reason = str(ctx.get("quantification_reason") or "quantification estimand requires verification or decision")
        elif ctx.get("mixed_scales_unknown_quantifier"):
            trigger_route = "need_fact"
            trigger_reason = "mixed expression representations without documented quantification approach require fact verification"
        elif ctx.get("n03_step3"):
            trigger_route = "need_fact"
            trigger_reason = "N-03 Step 3 many-to-one aggregation requires quantification/assignment verification"
    elif component == "source_annotation":
        if ctx.get("annotation_trigger") in {"need_fact", "need_decision", "blocked"}:
            trigger_route = str(ctx["annotation_trigger"])
            trigger_reason = str(ctx.get("annotation_reason") or "source annotation/universe check requires resolution")
    elif component in {"read_fragment_assignment_method", "ambiguous_multimapping_handling"}:
        if ctx.get("counting_trigger") in {"need_fact", "need_decision"}:
            trigger_route = str(ctx["counting_trigger"])
            trigger_reason = str(ctx.get("counting_reason") or f"{component}: plausible material counting difference requires resolution")
        elif ctx.get("n03_step3") or (component == "ambiguous_multimapping_handling" and ctx.get("paralog_scope")):
            trigger_route = "need_fact"
            trigger_reason = f"{component} triggered by N-03 Step 3 or paralog-sensitive scope"
    elif component == "strandedness":
        if ctx.get("strandedness_trigger") in {"need_fact", "need_decision"}:
            trigger_route = str(ctx["strandedness_trigger"])
            trigger_reason = str(ctx.get("strandedness_reason") or "strandedness conflict or strand-sensitive scope requires resolution")
    elif component == "library_preparation":
        if ctx.get("library_prep_trigger") in {"need_fact", "need_decision", "blocked"}:
            trigger_route = str(ctx["library_prep_trigger"])
            trigger_reason = str(ctx.get("library_prep_reason") or "library preparation heterogeneity requires purpose adjudication")
    elif component in {"library_layout", "read_length"}:
        trig = ctx.get("layout_length_trigger")
        if trig in {"need_fact", "need_decision"}:
            trigger_route = str(trig)
            trigger_reason = str(ctx.get("layout_length_reason") or f"{component} disparity may materially affect stated integration purpose")
        elif trig == "exploratory_limitation":
            base_ev["limitation_kind"] = "exploratory_layout_read_length_disparity"
            base_ev["plausible_quantitative_impact"] = True
            base_ev["assessed_purpose"] = "exploratory_analysis_and_pattern_discovery"
            msg = str(
                ctx.get("layout_length_reason")
                or f"{component} disparity evaluated under default Exploratory Analysis & Pattern Discovery purpose (non-blocking limitation)"
            )
            return Outcome.LIMITATION, msg, base_ev, (msg,)
    elif component == "quantifier_software_identity_version" and ctx.get("strict_repro_audit"):
        trigger_route, trigger_reason = "need_fact", "strict pipeline reproduction audit requires exact software version"
    elif component == "relevant_software_settings" and ctx.get("conflicting_software_settings"):
        trigger_route, trigger_reason = "need_decision", "conflicting non-standard software settings require adjudication"

    if trigger_route is not None:
        out = _route_to_outcome(trigger_route)
        if out is Outcome.NEED_FACT:
            base_ev["missing_fact_keys"] = [
                f"{purpose}:{s}:{component}:source_value_or_evidence" for s in missing_sides
            ]
        return out, trigger_reason, base_ev, ()

    if (
        component == "quantification_approach"
        and ctx.get("spt_t02_harmonized_mixed_scales")
        and not ctx.get("scale_contradicted")
    ):
        base_ev["limitation_kind"] = "spt_t02_unknown_quantification_approach"
        base_ev["plausible_quantitative_impact"] = True
        base_ev["assessed_purpose"] = "exploratory_analysis_and_pattern_discovery"
        qa_msg = (
            f"quantification_approach evidence {ev_status}; T-02 harmonized FPKM/RPKM to TPM over each "
            "study's uploaded gene universe without proving effective-length or pipeline equivalence, "
            "so this uncertainty is documented as a quantitative limitation under Exploratory Analysis & "
            "Pattern Discovery scope."
        )
        return Outcome.LIMITATION, qa_msg, base_ev, (qa_msg,)

    # Non-triggered missing Supporting / Scenario-Dependent component -> LIMITATION (never PASS).
    base_ev["limitation_kind"] = "documentation_gap"
    base_ev["plausible_quantitative_impact"] = False
    gap_msg = (
        f"{component} evidence {ev_status}; no material conflict observed or scenario trigger fired "
        "(J-02 v0.3 provenance gap recorded)"
    )
    return Outcome.LIMITATION, gap_msg, base_ev, (gap_msg,)
