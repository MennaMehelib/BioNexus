"""Data model for the general engine: uploads, exclusions and prepared study runs."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from ..j02 import ComponentClaim
from ..records import AssessmentRecord

# Declared representation -> representation class admissible to SP-T (design §4).
# "unknown" (R_UNK) is permitted strictly for non-blocking exploratory SP-T preservation when scale
# is unavailable after authoritative search; SP-C continues to require verified R1 raw counts.
SPT_REPRESENTATIONS = {"TPM": "R4", "RPKM": "R5", "FPKM": "R5", "FPKM-UQ": "R5", "unknown": "R_UNK"}
# FPKM-UQ is admitted by T-02 v0.2 only (Owner-approved amendment, effective when the
# rule register records T-02 >= 0.2). Below that version it is refused, never run.
T02_V02_REPRESENTATIONS = {"FPKM-UQ"}
# Declared representation -> class admissible to SP-P (T-01; R3 admission per D6).
# R3 only for one scalar per sample times counts; anything else is refused (D6, T-07).
SPP_REPRESENTATIONS = {"counts": "R1", "estimated_counts": "R2",
                       "CPM": "R3", "TMM": "R3", "DESeq2": "R3", "UQ": "R3"}
# Declared representation -> class admissible to SP-C (uncorrected raw integer counts).
SPC_REPRESENTATIONS = {"counts": "R1"}
# Normalized-count methods that are NOT one scalar per sample (D6): refused with a request.
SPP_REFUSED_METHODS = {"quantile", "gene_specific", "RUV", "ComBat", "ComBat-seq",
                       "VST", "rlog"}
READ_ASSIGNMENT = {"exclusive", "fractional", "overlap", "unknown"}
NAMESPACES = {"ensembl_gene", "symbol", "entrez_gene"}


@dataclass(frozen=True)
class PinnedAnnotation:
    """Gene reference pinned by release and SHA-256 (G0)."""

    path: Path
    release: str
    sha256: str
    gene_id_column: str = "gene_id"
    symbol_column: str = "gene_name"
    entrez_column: str | None = None          # Entrez cross-reference (N-02, entrez_gene)

    def to_dict(self) -> dict:
        d = {"path": str(self.path), "release": self.release, "sha256": self.sha256}
        if self.entrez_column:
            d["entrez_column"] = self.entrez_column
        return d


@dataclass(frozen=True)
class StudyUpload:
    """One user upload: matrix + metadata + declarations (+ optional J-02 claims).

    ``j02_claims`` maps a J-02 component name to a ComponentClaim; the same claim
    is used for P1 and P2. The mapping-evidence component is supplied by the
    engine from its own pinned-annotation mapping record.
    """

    study_id: str
    matrix_path: Path
    declared_representation: str
    representation_citation: str | None
    id_namespace: str
    metadata_path: Path | None = None
    quantifier_family: str | None = None
    universe_citation: str | None = None
    read_assignment: str = "unknown"
    read_assignment_citation: str | None = None
    sample_column: str = "sample_id"
    tissue_column: str = "tissue"
    condition_column: str = "condition"
    donor_column: str | None = None
    j02_claims: Mapping[str, ComponentClaim] = field(default_factory=dict)
    # Owner-approved evidence limitations carried by a metadata decision (e.g. body site,
    # biopsy type, preservative); reported, never used to change values or samples.
    metadata_limitations: tuple[str, ...] = ()
    # Package 1 (AMEND-V1-J02-0.3): optional provenance, estimand, model & TPM universe declarations
    filtered_tpm_universe: bool = False
    biological_model_type: str | None = None
    cell_line_or_model: str | None = None
    estimand_class: str | None = None
    counting_semantics: Mapping[str, Any] = field(default_factory=dict)
    representation_verification_layer: str | None = None
    matrix_provenance_status: str | None = None
    effective_length_class: str | None = None
    r5_diagnostics_override: Mapping[str, Any] = field(default_factory=dict)
    policy_triggers: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Exclusion:
    """One excluded unit with its reason and the evidence that would unlock it."""

    level: str          # gene | sample | study | group
    study: str
    item: str
    rule_id: str
    outcome: str
    reason: str
    unlock: str

    def to_dict(self) -> dict:
        return {"level": self.level, "study": self.study, "item": self.item,
                "rule_id": self.rule_id, "outcome": self.outcome,
                "reason": self.reason, "unlock": self.unlock}


@dataclass
class StudyRun:
    """Prepared study for SP-T: linear TPM on canonical genes, plus all records."""

    study_id: str
    status: str                                   # admitted | excluded
    matrix_sha256: str | None
    metadata_sha256: str | None
    representation: str | None
    representation_class: str | None
    annotation: PinnedAnnotation
    linear_tpm: pd.DataFrame | None = None        # canonical genes x retained samples
    sample_info: pd.DataFrame | None = None       # retained samples: tissue, condition
    records: list[AssessmentRecord] = field(default_factory=list)
    exclusions: list[Exclusion] = field(default_factory=list)
    sample_ledger: list[dict] = field(default_factory=list)
    closure: list[dict] = field(default_factory=list)
    n03_decisions: list[dict] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    questions: list[dict] = field(default_factory=list)
    upload: StudyUpload | None = None
    source_row_count: int = 0
    mapped_row_count: int = 0
    na_row_positions: list[int] = field(default_factory=list)
    space: str = "SP-T"                            # SP-T (linear TPM) | SP-P (linear CPM)

    @property
    def samples(self) -> list[str]:
        return [] if self.linear_tpm is None else [str(c) for c in self.linear_tpm.columns]

    @property
    def genes(self) -> set[str]:
        return set() if self.linear_tpm is None else {str(g) for g in self.linear_tpm.index}

    def tissues(self) -> set[str]:
        if self.sample_info is None:
            return set()
        return set(self.sample_info["tissue"])

    def summary(self) -> dict:
        return {
            "study_id": self.study_id,
            "status": self.status,
            "matrix_sha256": self.matrix_sha256,
            "metadata_sha256": self.metadata_sha256,
            "representation": self.representation,
            "representation_class": self.representation_class,
            "space": self.space,
            "annotation": self.annotation.to_dict(),
            "source_rows": self.source_row_count,
            "mapped_rows": self.mapped_row_count,
            "canonical_genes": len(self.genes),
            "retained_samples": self.samples,
            "closure": self.closure,
            "n03_decisions": self.n03_decisions,
            "limitations": self.limitations,
            "questions": self.questions,
            "records": [r.to_dict() for r in self.records],
            "sample_ledger": self.sample_ledger,
            "exclusion_count": len(self.exclusions),
        }
