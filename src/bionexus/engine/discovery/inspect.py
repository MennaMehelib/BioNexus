"""Matrix, metadata, namespace, accession, and 4-layer representation inspection.

Following AMEND-V1-J02-0.3:
- Layer 1: Observed numeric properties (min, max, integer-like, decimals, negatives, col sums).
- Layer 2: Inferred representation hint (non-binding advisory signal only; integer != counts,
           decimals != TPM, TPM col sum < 1e6 can be valid filtered TPM, negatives can be log).
- Layer 3: Source-verified provenance (e.g. NCBI GEO rnaseq_counts file/record provenance).
- Layer 4: User-confirmed representation (explicit confirmation or override).
"""

from __future__ import annotations

import csv
import gzip
import io
import math
import re
import statistics
from pathlib import Path
from typing import Any

from ..parse import NA_TOKENS

_ENSEMBL_RE = re.compile(r"^ENS[A-Z]*G\d{6,}(\.\d+)?$", re.IGNORECASE)
_ENTREZ_RE = re.compile(r"^\d{1,9}$")
_GSE_RE = re.compile(r"\bGSE\d{2,}\b", re.IGNORECASE)
_GSM_RE = re.compile(r"\bGSM\d{4,}\b", re.IGNORECASE)
_PRJNA_RE = re.compile(r"\bPRJNA\d{3,}\b", re.IGNORECASE)
_SRX_RE = re.compile(r"\bSRX\d{4,}\b", re.IGNORECASE)
_SRR_RE = re.compile(r"\bSRR\d{4,}\b", re.IGNORECASE)
_NCBI_COUNTS_NAME_RE = re.compile(
    r"^(GSE\d+)_(raw_counts|norm_counts_TPM|norm_counts_FPKM)_(GRCh\d+[^_]*)_NCBI\.(?:tsv|txt)(?:\.gz)?$",
    re.IGNORECASE,
)

_CELL_LINE_PATTERNS = (
    re.compile(r"\b(H1975|NCI-H1975|H2009|NCI-H2009|A549|HeLa|HEK293T?|MCF-?7|Jurkat|THP-?1|K562|U2OS|HepG2|PC-?3)\b", re.IGNORECASE),
)


def _open_text_lines(path: Path, max_lines: int | None = None) -> list[str]:
    if path.name.lower().endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8-sig", errors="replace") as handle:
            if max_lines is None:
                return handle.read().splitlines()
            lines = []
            for idx, ln in enumerate(handle):
                lines.append(ln.rstrip("\r\n"))
                if idx + 1 >= max_lines:
                    break
            return lines
    if max_lines is None:
        return path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    lines = []
    with path.open("r", encoding="utf-8-sig", errors="replace") as handle:
        for idx, ln in enumerate(handle):
            lines.append(ln.rstrip("\r\n"))
            if idx + 1 >= max_lines:
                break
    return lines


def _guess_delimiter(filename: str, sample_line: str) -> str:
    low = filename.lower()
    if low.endswith(".gz"):
        low = low[:-3]
    if low.endswith(".csv"):
        return ","
    if "\t" in sample_line:
        return "\t"
    if "," in sample_line:
        return ","
    return "\t"


def detect_namespace(gene_ids: list[str]) -> dict[str, Any]:
    """Detect gene ID namespace cleanly without silent coercion."""
    non_empty = [g.strip() for g in gene_ids if g and g.strip()]
    if not non_empty:
        return {"suggested": "unknown", "confidence": 0.0, "n_checked": 0, "examples": []}
    ensembl_hits = sum(1 for g in non_empty if _ENSEMBL_RE.match(g))
    entrez_hits = sum(1 for g in non_empty if _ENTREZ_RE.match(g))
    n = len(non_empty)
    e_frac = ensembl_hits / n
    z_frac = entrez_hits / n
    if e_frac >= 0.7:
        return {
            "suggested": "ensembl_gene",
            "confidence": round(e_frac, 4),
            "n_checked": n,
            "examples": non_empty[:5],
        }
    if z_frac >= 0.7:
        return {
            "suggested": "entrez_gene",
            "confidence": round(z_frac, 4),
            "n_checked": n,
            "examples": non_empty[:5],
        }
    return {
        "suggested": "symbol",
        "confidence": round(max(0.5, 1.0 - max(e_frac, z_frac)), 4),
        "n_checked": n,
        "examples": non_empty[:5],
    }


def extract_accessions(*texts: str | None) -> dict[str, list[str]]:
    """Extract sorted unique GEO/SRA accessions from free text, filenames, and headers."""
    joined = "\n".join(str(t) for t in texts if t)
    return {
        "gse": sorted({m.upper() for m in _GSE_RE.findall(joined)}),
        "gsm": sorted({m.upper() for m in _GSM_RE.findall(joined)}),
        "prjna": sorted({m.upper() for m in _PRJNA_RE.findall(joined)}),
        "srx": sorted({m.upper() for m in _SRX_RE.findall(joined)}),
        "srr": sorted({m.upper() for m in _SRR_RE.findall(joined)}),
    }


def inspect_matrix_file(matrix_path: Path) -> dict[str, Any]:
    """Inspect uploaded matrix for namespace, sample IDs, and 4-layer representation diagnostics."""
    matrix_path = Path(matrix_path)
    lines = _open_text_lines(matrix_path)
    non_empty = [ln for ln in lines if ln.strip()]
    if not non_empty:
        return {
            "error": "empty matrix file",
            "n_genes": 0,
            "n_samples": 0,
            "sample_ids": [],
            "namespace": {"suggested": "unknown", "confidence": 0.0, "n_checked": 0, "examples": []},
            "observed_numeric_properties": {},
            "inferred_representation_hint": {"suggested": "unknown", "confidence": "none", "rationale": "empty file"},
            "matrix_provenance_status": "user_uploaded_matrix",
        }
    delim = _guess_delimiter(matrix_path.name, non_empty[0])
    reader = csv.reader(io.StringIO("\n".join(non_empty)), delimiter=delim)
    rows = list(reader)
    header = [c.strip() for c in rows[0]]
    sample_ids = header[1:]
    n_samples = len(sample_ids)
    col_sums = [0.0] * n_samples
    gene_ids: list[str] = []
    all_int_like = True
    has_decimals = False
    has_negatives = False
    has_na = False
    min_val: float | None = None
    max_val: float | None = None
    n_numeric = 0

    for row in rows[1:]:
        if not row:
            continue
        gene_ids.append(row[0].strip())
        for j in range(min(n_samples, len(row) - 1)):
            tok = row[j + 1].strip()
            if tok in NA_TOKENS:
                has_na = True
                continue
            try:
                val = float(tok)
            except ValueError:
                continue
            if not math.isfinite(val):
                continue
            n_numeric += 1
            col_sums[j] += val
            if min_val is None or val < min_val:
                min_val = val
            if max_val is None or val > max_val:
                max_val = val
            if val < 0:
                has_negatives = True
            if abs(val - round(val)) > 1e-9 or ("." in tok and not tok.endswith(".0")):
                all_int_like = False
                if "." in tok or "e-" in tok.lower():
                    has_decimals = True

    ns = detect_namespace(gene_ids)
    nonzero_sums = [s for s in col_sums] if n_samples > 0 else []
    csum_min = min(nonzero_sums) if nonzero_sums else 0.0
    csum_max = max(nonzero_sums) if nonzero_sums else 0.0
    csum_med = statistics.median(nonzero_sums) if nonzero_sums else 0.0

    observed = {
        "n_genes": len(gene_ids),
        "n_samples": n_samples,
        "n_numeric_cells": n_numeric,
        "all_integer_like": bool(n_numeric > 0 and all_int_like),
        "has_decimals": has_decimals,
        "has_negatives": has_negatives,
        "has_na": has_na,
        "min_value": min_val,
        "max_value": max_val,
        "column_sum_min": round(csum_min, 6),
        "column_sum_median": round(csum_med, 6),
        "column_sum_max": round(csum_max, 6),
    }

    # Layer 3 provenance hint from filename/structure
    m_ncbi = _NCBI_COUNTS_NAME_RE.match(matrix_path.name)
    provenance_status = "user_uploaded_matrix"
    filename_rep_hint: str | None = None
    if m_ncbi:
        provenance_status = "ncbi_geo_rnaseq_counts_reprocessed"
        kind = m_ncbi.group(2).lower()
        if "raw_counts" in kind:
            filename_rep_hint = "counts"
        elif "tpm" in kind:
            filename_rep_hint = "TPM"
        elif "fpkm" in kind:
            filename_rep_hint = "FPKM"

    # Layer 2 non-binding hint (NEVER treated as definitive proof!)
    filtered_tpm_possible = False
    if has_negatives:
        inferred_rep = "log_scale_suspected"
        rationale = (
            "Observed negative values suggest possible log-transformed scale or centered values; "
            "requires user confirmation (R-04 is gated in V1)."
        )
        conf = "low"
    elif observed["all_integer_like"]:
        inferred_rep = filename_rep_hint or "counts"
        rationale = (
            "Observed integer-like non-negative values (heuristic hint only: integers alone do not prove "
            "raw unnormalized counts without provenance or user confirmation)."
        )
        conf = "medium" if filename_rep_hint else "low"
    elif n_samples > 0 and 950_000.0 <= csum_med <= 1_050_000.0 and not has_negatives:
        inferred_rep = filename_rep_hint or "TPM"
        rationale = (
            f"Column sums cluster near 1e6 (median={csum_med:.1f}), consistent with TPM heuristic hint; "
            "requires source provenance or user confirmation."
        )
        conf = "medium"
    elif n_samples > 0 and 100_000.0 <= csum_med < 950_000.0 and not has_negatives and filename_rep_hint == "TPM":
        inferred_rep = "TPM"
        filtered_tpm_possible = True
        rationale = (
            f"NCBI TPM file has column sum median={csum_med:.1f} (< 1e6), consistent with valid filtered-universe TPM."
        )
        conf = "medium"
    elif has_decimals and not has_negatives:
        inferred_rep = filename_rep_hint or "TPM"
        if csum_med < 950_000.0:
            filtered_tpm_possible = True
        rationale = (
            f"Decimal non-negative values (column sum median={csum_med:.1f}); decimals alone do not distinguish "
            "TPM vs filtered TPM vs FPKM/RPKM without provenance or user confirmation."
        )
        conf = "low"
    else:
        inferred_rep = filename_rep_hint or "unknown"
        rationale = "Unable to form a reliable heuristic representation hint from numeric summary alone."
        conf = "none"

    return {
        "sample_ids": sample_ids,
        "namespace": ns,
        "observed_numeric_properties": observed,
        "inferred_representation_hint": {
            "suggested": inferred_rep,
            "confidence": conf,
            "filtered_tpm_possible": filtered_tpm_possible,
            "rationale": rationale,
            "is_definitive_proof": False,
        },
        "matrix_provenance_status": provenance_status,
        "ncbi_filename_match": {
            "gse": m_ncbi.group(1).upper(),
            "matrix_kind": m_ncbi.group(2),
            "genome_build": m_ncbi.group(3),
        } if m_ncbi else None,
    }


def _pick_column(columns: list[str], candidates: tuple[str, ...]) -> str | None:
    lower_map = {c.casefold(): c for c in columns}
    for cand in candidates:
        if cand.casefold() in lower_map:
            return lower_map[cand.casefold()]
    for c in columns:
        cl = c.casefold()
        for cand in candidates:
            if cand.casefold() in cl:
                return c
    return None


def inspect_metadata_file(metadata_path: Path, matrix_sample_ids: list[str] | None = None) -> dict[str, Any]:
    """Inspect metadata columns, suggest schema mappings, and extract biological-model hints."""
    metadata_path = Path(metadata_path)
    lines = _open_text_lines(metadata_path)
    non_empty = [ln for ln in lines if ln.strip()]
    if not non_empty:
        return {"columns": [], "row_count": 0, "error": "empty metadata file"}
    delim = _guess_delimiter(metadata_path.name, non_empty[0])
    reader = csv.DictReader(io.StringIO("\n".join(non_empty)), delimiter=delim)
    columns = list(reader.fieldnames or [])
    rows = [dict(r) for r in reader]

    sample_col = _pick_column(columns, ("sample_id", "sample", "gsm", "geo_accession", "run", "id")) or (
        columns[0] if columns else None
    )
    if matrix_sample_ids and columns:
        mset = set(matrix_sample_ids)
        best_col, best_hits = sample_col, -1
        for col in columns:
            hits = sum(1 for r in rows if str(r.get(col, "")).strip() in mset)
            if hits > best_hits:
                best_hits = hits
                best_col = col
        if best_hits > 0:
            sample_col = best_col

    tissue_col = _pick_column(columns, ("tissue", "organ", "anatomical_site", "source_name", "cell_type", "tissue_original"))
    condition_col = _pick_column(columns, ("condition", "phenotype", "disease", "treatment", "genotype", "group", "status"))

    # Biological model hints from metadata text
    all_text_parts = []
    for r in rows[:200]:
        for k, v in r.items():
            all_text_parts.append(f"{k}: {v}")
    blob = "\n".join(all_text_parts)
    low_blob = blob.casefold()

    cell_line_name: str | None = None
    for pat in _CELL_LINE_PATTERNS:
        m = pat.search(blob)
        if m:
            cell_line_name = m.group(1)
            break

    bio_model_hint: str | None = None
    if cell_line_name or "cell line" in low_blob or "cell_line" in low_blob or "immortalized" in low_blob:
        bio_model_hint = "cell_line"
    elif "organoid" in low_blob or "spheroid" in low_blob:
        bio_model_hint = "organoid"
    elif "primary" in low_blob or "biopsy" in low_blob or "patient" in low_blob or "pbmc" in low_blob or "healthy donor" in low_blob:
        bio_model_hint = "primary_tissue"

    meta_ids = [str(r.get(sample_col, "")).strip() for r in rows if sample_col]
    overlap = None
    if matrix_sample_ids is not None:
        mset = set(matrix_sample_ids)
        meta_set = set(meta_ids)
        overlap = {
            "matched_count": len(mset & meta_set),
            "matrix_count": len(matrix_sample_ids),
            "metadata_count": len(meta_ids),
            "in_matrix_not_metadata": sorted(mset - meta_set),
            "in_metadata_not_matrix": sorted(meta_set - mset),
        }

    return {
        "columns": columns,
        "row_count": len(rows),
        "suggested_sample_column": sample_col,
        "suggested_tissue_column": tissue_col,
        "suggested_condition_column": condition_col,
        "biological_model_hint": bio_model_hint,
        "cell_line_hint": cell_line_name,
        "sample_overlap_with_matrix": overlap,
        "accessions": extract_accessions(metadata_path.name, blob, *meta_ids),
    }


def inspect_uploaded_study(
    matrix_path: Path | None = None,
    metadata_path: Path | None = None,
    study_id: str | None = None,
) -> dict[str, Any]:
    """Combined non-destructive inspection of a study's uploaded files."""
    mat_info = inspect_matrix_file(matrix_path) if matrix_path and Path(matrix_path).is_file() else {}
    sample_ids = mat_info.get("sample_ids")
    meta_info = (
        inspect_metadata_file(metadata_path, matrix_sample_ids=sample_ids)
        if metadata_path and Path(metadata_path).is_file()
        else {}
    )
    acc = extract_accessions(
        study_id,
        matrix_path.name if matrix_path else None,
        metadata_path.name if metadata_path else None,
        " ".join(sample_ids or []),
    )
    for k, vals in (meta_info.get("accessions") or {}).items():
        acc[k] = sorted(set(acc.get(k, [])) | set(vals))
    return {
        "study_id": study_id,
        "matrix": mat_info,
        "metadata": meta_info,
        "accessions": acc,
    }
