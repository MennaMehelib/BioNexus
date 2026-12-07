"""Deterministic proposals from saved GEO series-matrix sample metadata."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from ..j02 import ComponentClaim

_FIELD = re.compile(r"!Sample_(?:data_processing|extract_protocol)(?:_ch\d+)?(?:\.\d+)?")
# A statement must identify the operation, rather than simply mention a tool or scale.
_PATTERNS = (
    (r"normalized to .*\(RPKM\)", "gene_level_value_calculation_normalization", "RPKM", "RPKM"),
    (r"used to calculate .*\(FPKM\)", "gene_level_value_calculation_normalization", "FPKM", "FPKM"),
    (r"Cufflinks \(version ([^)]+)\).*calculate .*\(FPKM\)", "quantification_approach", "FPKM", "Cufflinks {} FPKM"),
    (r"tabulated using the htseq-count function .*\(version ([^)]+)\)", "quantification_approach", "counts", "HTSeq {} counts"),
    (r"expression of a gene is the sum of read counts of all exons in a gene", "quantification_approach", None, "Sum of exon read counts per gene"),
    (r"prepared using the (Illumina mRNA-Seq kit)", "library_preparation", None, "{}"),
)


@dataclass(frozen=True)
class GeoProposal:
    study: str
    matrix_sha256: str
    metadata_sha256: str
    source_sha256: str
    source_name: str
    purpose: str
    component: str
    value_space: str | None
    sample_ids: tuple[str, ...]
    observations: tuple[tuple[str, int, str, str], ...]
    claim: ComponentClaim
    status: str = "unreviewed"

    def binding(self) -> dict:
        payload = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False).encode("utf-8")
        return {"proposal_sha256": hashlib.sha256(payload).hexdigest(),
                "study": self.study, "matrix_sha256": self.matrix_sha256,
                "metadata_sha256": self.metadata_sha256, "source_sha256": self.source_sha256,
                "source_name": self.source_name,
                "purpose": self.purpose, "component": self.component,
                "sample_ids": list(self.sample_ids), "value_space": self.value_space}


@dataclass(frozen=True)
class GeoExtraction:
    observations: tuple[tuple[str, int, str, str], ...]
    proposals: tuple[GeoProposal, ...]


def extract_geo_proposals(
    path: Path, *, study: str, matrix_sha256: str, metadata_sha256: str, source_sha256: str,
) -> GeoExtraction:
    """Read pinned derived GEO TSV fields, retaining every source cell and column position."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != source_sha256:
        raise ValueError("GEO evidence source hash mismatch")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter="\t", strict=True)
    header = next(reader, [])
    if header.count("!Sample_geo_accession") != 1:
        raise ValueError("GEO evidence requires one !Sample_geo_accession column")
    sample_column = header.index("!Sample_geo_accession")
    fields = [(i, name) for i, name in enumerate(header) if _FIELD.fullmatch(name)]
    observations = []
    sample_ids = []
    for row in reader:
        if len(row) != len(header) or not re.fullmatch(r"GSM\d+", row[sample_column]):
            raise ValueError("GEO evidence row has invalid width or sample scope")
        sample = row[sample_column]
        sample_ids.append(sample)
        observations.extend((name, i, sample, row[i]) for i, name in fields)
    if not sample_ids or len(set(sample_ids)) != len(sample_ids):
        raise ValueError("GEO evidence sample scope must be nonempty and unique")

    proposals = []
    grouped = {}
    for pattern, component, space, template in _PATTERNS:
        selected = [(cell, match) for cell in observations
                    if (match := re.search(pattern, cell[3], re.IGNORECASE))]
        if selected:
            grouped.setdefault((component, space), []).extend(
                (cell, template.format(*match.groups())) for cell, match in selected)
    for (component, space), selected in grouped.items():
        values = tuple(sorted({value for _, value in selected}))
        scope = tuple(sorted({cell[2] for cell, _ in selected}))
        citations = sorted({cell[0] for cell, _ in selected})
        complete = len(values) == 1 and len(scope) == len(sample_ids)
        claim = ComponentClaim(
            value=values[0] if len(values) == 1 else list(values),
            citation="GEO series-matrix sample metadata: " + ", ".join(citations),
            source_scope=f"{study} GEO samples; exact scope in proposal",
            source_level="sample metadata", evidence_sha256=(source_sha256,),
            known_uncertainty=("Source description does not verify the production execution.",),
            complete=complete, missing_route="need_fact",
            missing_fact_key=f"{study}: verify {component}",
            conflicting_evidence=values if len(values) > 1 else (),
        )
        supporting_cells = tuple(dict.fromkeys(cell for cell, _ in selected))
        proposals.append(GeoProposal(study, matrix_sha256, metadata_sha256, source_sha256,
                                     path.name, "J02-P1", component, space, scope,
                                     supporting_cells, claim))
    return GeoExtraction(tuple(observations), tuple(proposals))
