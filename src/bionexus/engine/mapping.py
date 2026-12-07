"""Gene identity on the pinned annotation: one entry point for the engine and V-01.

- ensembl_gene / symbol: the existing `bionexus.genes.map_feature_ids` (N-01 / N-02).
- entrez_gene: N-02 "Symbol/Entrez → Ensembl. One-to-one only; one-to-many excluded and
  listed; never merged automatically". The pinned annotation must name an Entrez
  cross-reference column (`entrez_column`). Each annotation row contributes one
  (Ensembl, Entrez) pair when both cells are single identifiers. Nothing is guessed:
  - a source label that is not a bare decimal GeneID → unresolved;
  - a GeneID absent from the pinned table → unresolved;
  - a GeneID listed without an Ensembl cross-reference → unresolved (no_ensembl_cross_reference);
  - a GeneID linked to more than one Ensembl gene → unresolved (one-to-many);
  - several GeneIDs reaching one Ensembl gene → mapped, then decided by N-03 v0.2.
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from ..genes import map_feature_ids
from .model import PinnedAnnotation

_ENTREZ = re.compile(r"^[1-9][0-9]*$", re.ASCII)
_ENSG = re.compile(r"^(ENSG[0-9]{11})(?:\.[0-9]+)?$", re.ASCII)


@dataclass(frozen=True)
class EntrezMappingResult:
    mapping: dict[str, str]
    unresolved: dict[str, str]
    annotation_pairs: int
    annotation_rows_skipped: int
    one_to_many: dict[str, tuple[str, ...]] = field(default_factory=dict)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _open_text(path: Path):
    if path.suffix == ".gz":
        import gzip
        return gzip.open(path, "rt", encoding="utf-8", newline="")
    return open(path, encoding="utf-8", newline="")


def map_entrez_ids(labels: Iterable[str], annotation: PinnedAnnotation) -> EntrezMappingResult:
    if not annotation.entrez_column:
        raise ValueError("entrez_gene requires a pinned annotation with an entrez_column "
                         "(Entrez → Ensembl cross-reference, N-02)")
    path = Path(annotation.path)
    if _sha256(path) != annotation.sha256:
        raise ValueError("annotation resource SHA-256 does not match the pinned digest")
    links: dict[str, set[str]] = {}
    known_without_xref: set[str] = set()
    pairs = skipped = 0
    with _open_text(path) as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        cols = reader.fieldnames or []
        for needed in (annotation.gene_id_column, annotation.entrez_column):
            if needed not in cols:
                raise ValueError(f"annotation resource lacks column '{needed}'")
        for row in reader:
            ens = (row.get(annotation.gene_id_column) or "").strip()
            ent = (row.get(annotation.entrez_column) or "").strip()
            if not ens and not ent:
                continue
            m = _ENSG.fullmatch(ens)
            if not ens and _ENTREZ.fullmatch(ent):
                known_without_xref.add(ent)   # GeneID listed, no Ensembl cross-reference
                skipped += 1
                continue
            if not m or not _ENTREZ.fullmatch(ent):
                skipped += 1          # empty or multi-valued cell: never split or guessed
                continue
            links.setdefault(ent, set()).add(m.group(1))
            pairs += 1
    mapping: dict[str, str] = {}
    unresolved: dict[str, str] = {}
    one_to_many: dict[str, tuple[str, ...]] = {}
    for label in labels:
        if not _ENTREZ.fullmatch(label):
            unresolved[label] = "not_a_bare_entrez_gene_id"
            continue
        targets = links.get(label)
        if not targets:
            unresolved[label] = ("no_ensembl_cross_reference" if label in known_without_xref
                                 else "absent_in_pinned_annotation")
        elif len(targets) > 1:
            unresolved[label] = "one_to_many_not_merged"
            one_to_many[label] = tuple(sorted(targets))
        else:
            mapping[label] = next(iter(targets))
    return EntrezMappingResult(mapping, unresolved, pairs, skipped, one_to_many)


def map_ids(labels: list[str], annotation: PinnedAnnotation, namespace: str):
    """Return an object with `.mapping` and `.unresolved` for any supported namespace."""
    if namespace == "entrez_gene":
        return map_entrez_ids(labels, annotation)
    return map_feature_ids(labels, annotation.path, annotation_release=annotation.release,
                           expected_sha256=annotation.sha256, namespace=namespace,
                           gene_id_column=annotation.gene_id_column,
                           symbol_column=annotation.symbol_column)
