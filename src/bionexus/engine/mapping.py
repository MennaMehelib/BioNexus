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
_SHA256 = re.compile(r"^[0-9a-f]{64}$", re.ASCII)


@dataclass(frozen=True)
class EntrezMappingResult:
    mapping: dict[str, str]
    unresolved: dict[str, str]
    annotation_pairs: int
    annotation_rows_skipped: int
    one_to_many: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class TableMappingResult:
    """Result for ensembl_gene / symbol mapping on a pinned TSV annotation."""
    mapping: dict[str, str]
    unresolved: dict[str, str]
    annotation_rows_skipped: int
    namespace: str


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


def _map_tsv_ensembl_or_symbol(
    labels: Iterable[str], annotation: PinnedAnnotation, namespace: str
) -> TableMappingResult:
    """Map exact Ensembl gene IDs or gene symbols using a pinned TSV/TSV.gz table.

    Skips annotation rows whose Ensembl cross-reference cell is empty (e.g.
    Entrez-only rows in NCBI's Human.GRCh38.p13.annot.tsv.gz), while strictly
    rejecting any non-empty malformed or non-human Ensembl identifier.
    """
    if namespace not in {"ensembl_gene", "symbol"}:
        raise ValueError("namespace must be 'ensembl_gene' or 'symbol'")
    if not isinstance(annotation.release, str) or not annotation.release.strip():
        raise ValueError("annotation_release must identify a pinned release")
    if not isinstance(annotation.sha256, str) or not _SHA256.fullmatch(annotation.sha256):
        raise ValueError("expected_sha256 must be a lowercase SHA-256 digest")
    path = Path(annotation.path)
    if _sha256(path) != annotation.sha256:
        raise ValueError("annotation resource SHA-256 does not match the pinned digest")
    ids: dict[str, str] = {}
    symbols: dict[str, set[str]] = {}
    skipped = 0
    with _open_text(path) as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        cols = reader.fieldnames or []
        if annotation.gene_id_column not in cols or annotation.symbol_column not in cols:
            raise ValueError("annotation resource lacks required gene ID or symbol columns")
        for row in reader:
            raw_id = (row.get(annotation.gene_id_column) or "").strip()
            if not raw_id:
                skipped += 1
                continue
            found = _ENSG.fullmatch(raw_id)
            if not found:
                raise ValueError("annotation resource contains a non-human Ensembl gene identifier")
            canonical = found.group(1)
            prior = ids.get(canonical)
            if prior is not None and prior != raw_id:
                raise ValueError("annotation resource has duplicate canonical gene IDs")
            ids[canonical] = raw_id
            raw_symbol = (row.get(annotation.symbol_column) or "").strip()
            if raw_symbol:
                symbols.setdefault(raw_symbol, set()).add(canonical)
            raw_alias = (row.get("gene_alias") or "").strip()
            if raw_alias:
                symbols.setdefault(raw_alias, set()).add(canonical)

    mapped: dict[str, str] = {}
    unresolved: dict[str, str] = {}
    seen: set[str] = set()
    for value in labels:
        if not isinstance(value, str) or not value:
            unresolved[str(value)] = "missing_or_non_string_feature_id"
            continue
        if value in seen:
            mapped.pop(value, None)
            unresolved[value] = "duplicate_source_feature_id"
            continue
        seen.add(value)
        if namespace == "ensembl_gene":
            match = _ENSG.fullmatch(value)
            if match and match.group(1) in ids:
                mapped[value] = match.group(1)
            else:
                unresolved[value] = "not_in_pinned_annotation"
        else:
            if value.endswith("_PAR_Y"):
                unresolved[value] = "PAR_Y_suffix_requires_explicit_annotation_mapping"
                continue
            targets = symbols.get(value, set())
            if len(targets) == 1:
                mapped[value] = next(iter(targets))
            elif not targets:
                unresolved[value] = "symbol_not_in_pinned_annotation"
            else:
                unresolved[value] = "ambiguous_symbol_in_pinned_annotation"
    return TableMappingResult(mapped, unresolved, skipped, namespace)


def map_ids(labels: list[str], annotation: PinnedAnnotation, namespace: str):
    """Return an object with `.mapping` and `.unresolved` for any supported namespace."""
    if namespace == "entrez_gene":
        return map_entrez_ids(labels, annotation)
    if Path(annotation.path).name.lower().endswith((".gtf", ".gtf.gz")):
        return map_feature_ids(labels, annotation.path, annotation_release=annotation.release,
                               expected_sha256=annotation.sha256, namespace=namespace,
                               gene_id_column=annotation.gene_id_column,
                               symbol_column=annotation.symbol_column)
    return _map_tsv_ensembl_or_symbol(labels, annotation, namespace)
