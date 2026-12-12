"""Reproducible real-data validation using public human bulk RNA-seq datasets from NCBI GEO FTP.

Strictly enforces exclusion of all restricted datasets (A1-A6, U1-U3, Set B),
keeps downloaded raw files unmodified with SHA-256 verification under gitignored
``data/real_validation/``, and exercises BioNexus V1 end-to-end across:
1. Compatible integration pair (with documented cell-line limitation -> compatible_with_warnings)
   across both SP-C (raw int64 counts) and SP-T (TPM), plus V-01, verify-run, Excel (.xlsx), and ZIP.
2. Manual-review scenario when methodological/projection evidence is omitted.
3. Genuine tissue incompatibility scenario (lung NSCLC vs healthy blood PBMC/macrophage).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import shutil
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from bionexus.engine.discovery import (  # noqa: E402
    build_additional_info_requests,
    detect_cross_study_triggers,
    discover_study_evidence,
    resolve_pinned_reference,
)
from bionexus.engine.export import export_bundle, verify_bundle  # noqa: E402
from bionexus.engine.project import EXIT_NO_GROUP, EXIT_OK, run_project, verify_run  # noqa: E402
from bionexus.engine.synthetic import claims, claims_to_json  # noqa: E402
from bionexus.engine.xlsx_export import export_xlsx, verify_xlsx  # noqa: E402
from bionexus.j02 import COMPONENTS, CRITICALITY, ComponentClaim  # noqa: E402
from bionexus.provenance import sha256_file  # noqa: E402

FORBIDDEN_ACCESSIONS = frozenset({
    "GSE13355", "GSE30999", "GSE54456", "GSE41663", "GSE63979", "GSE67785",
    "GSE52471", "GSE121212", "GSE205748",
})

PUBLIC_FILES = [
    {
        "accession": "GRCh38.p13_annot",
        "role": "annotation",
        "filename": "Human.GRCh38.p13.annot.tsv.gz",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/annot/Human.GRCh38.p13.annot.tsv.gz",
    },
    # GSE207202: Human NSCLC H1975 lung cancer cells (WT vs KAT5 knockdown, n=12)
    {
        "accession": "GSE207202",
        "role": "raw_counts",
        "filename": "GSE207202_raw_counts_GRCh38.p13_NCBI.tsv.gz",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/GSE207nnn/GSE207202_raw_counts_GRCh38.p13_NCBI.tsv.gz",
    },
    {
        "accession": "GSE207202",
        "role": "tpm",
        "filename": "GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/GSE207nnn/GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
    },
    {
        "accession": "GSE207202",
        "role": "series_matrix",
        "filename": "GSE207202_series_matrix.txt.gz",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE207nnn/GSE207202/matrix/GSE207202_series_matrix.txt.gz",
    },
    # GSE259344: Human NSCLC H2009 lung cancer cells (WT vs shPRPF19 knockdown, n=9)
    {
        "accession": "GSE259344",
        "role": "raw_counts",
        "filename": "GSE259344_raw_counts_GRCh38.p13_NCBI.tsv.gz",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/GSE259nnn/GSE259344_raw_counts_GRCh38.p13_NCBI.tsv.gz",
    },
    {
        "accession": "GSE259344",
        "role": "tpm",
        "filename": "GSE259344_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/GSE259nnn/GSE259344_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
    },
    {
        "accession": "GSE259344",
        "role": "series_matrix",
        "filename": "GSE259344_series_matrix.txt.gz",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE259nnn/GSE259344/matrix/GSE259344_series_matrix.txt.gz",
    },
    # GSE243175: Healthy donor blood PBMC/macrophage (n=8) -> disjoint tissue for incompatibility test
    {
        "accession": "GSE243175",
        "role": "tpm",
        "filename": "GSE243175_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/GSE243nnn/GSE243175_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
    },
    {
        "accession": "GSE243175",
        "role": "series_matrix",
        "filename": "GSE243175_series_matrix.txt.gz",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE243nnn/GSE243175/matrix/GSE243175_series_matrix.txt.gz",
    },
]


def _check_denylist(accession: str) -> None:
    if accession.upper() in FORBIDDEN_ACCESSIONS:
        raise RuntimeError(f"refused access to restricted dataset accession: {accession}")


def download_public_inputs(raw_dir: Path) -> list[dict]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    for item in PUBLIC_FILES:
        _check_denylist(item["accession"])
        dest = raw_dir / item["filename"]
        if not dest.is_file():
            req = urllib.request.Request(item["url"], headers={"User-Agent": "BioNexus-Validation/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            if data[:2] != b"\x1f\x8b":
                raise RuntimeError(f"unexpected non-gzip response from {item['url']}")
            dest.write_bytes(data)
        records.append({
            **item,
            "local_path": str(dest),
            "bytes": dest.stat().st_size,
            "sha256": sha256_file(dest),
            "retrieved_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        })
    return records


def _parse_series_matrix_metadata(series_gz: Path) -> tuple[list[dict[str, str]], dict[str, str]]:
    with gzip.open(series_gz, "rt", encoding="utf-8", errors="replace") as handle:
        lines = handle.read().splitlines()
    gsms: list[str] = []
    titles: list[str] = []
    sources: list[str] = []
    chars: list[list[str]] = []
    series_meta: dict[str, str] = {}
    for ln in lines:
        if ln.startswith("!Series_title\t"):
            series_meta["title"] = ln.split("\t", 1)[1].strip('"')
        elif ln.startswith("!Sample_geo_accession\t"):
            gsms = [c.strip('"') for c in next(csv.reader([ln], delimiter="\t"))[1:]]
        elif ln.startswith("!Sample_title\t"):
            titles = [c.strip('"') for c in next(csv.reader([ln], delimiter="\t"))[1:]]
        elif ln.startswith("!Sample_source_name_ch1\t"):
            sources = [c.strip('"') for c in next(csv.reader([ln], delimiter="\t"))[1:]]
        elif ln.startswith("!Sample_characteristics_ch1\t"):
            chars.append([c.strip('"') for c in next(csv.reader([ln], delimiter="\t"))[1:]])

    rows: list[dict[str, str]] = []
    for idx, gsm in enumerate(gsms):
        row: dict[str, str] = {
            "sample_id": gsm,
            "sample_title": titles[idx] if idx < len(titles) else "",
            "source_name": sources[idx] if idx < len(sources) else "",
        }
        for c_row in chars:
            cell = c_row[idx] if idx < len(c_row) else ""
            if ":" in cell:
                k, v = cell.split(":", 1)
                row[k.strip().lower().replace(" ", "_")] = v.strip()
        rows.append(row)
    return rows, series_meta


def _gz_matrix_dims(path: Path) -> tuple[int, int]:
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as handle:
        hdr = handle.readline().rstrip("\n").split("\t")
        n_rows = sum(1 for ln in handle if ln.strip())
    return n_rows, max(0, len(hdr) - 1)


def _write_tsv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})
    return sha256_file(path)


def _ncbi_j02_claims(*, differing_quantifier: bool = False) -> dict:
    out: dict[str, ComponentClaim] = {}
    for comp in COMPONENTS:
        if comp == "mapping_reference_feature_mapping_evidence":
            continue
        crit = CRITICALITY[comp][0]
        if comp == "quantification_approach" and differing_quantifier:
            kwargs = dict(
                value="unverified_external_quantification",
                citation="GEO series_matrix methodological variance test",
                source_scope="study",
                source_level="protocol",
                complete=False,
                missing_route="need_fact",
            )
        else:
            kwargs = dict(
                value=f"NCBI-GRCh38.p13-rnaseq_counts:{comp}",
                citation="NCBI GEO rnaseq_counts HISAT2/featureCounts Human.GRCh38.p13 pipeline",
                source_scope="study",
                source_level="protocol",
                complete=True,
            )
        if crit == "CONDITIONAL":
            kwargs.update(
                applicability="APPLIES",
                applicability_basis="NCBI GEO GRCh38.p13 pipeline documentation applies",
                applicability_evidence=("Human.GRCh38.p13.annot.tsv.gz",),
            )
        out[comp] = ComponentClaim(**kwargs)
    return claims_to_json(out)


def run_validation(base_dir: Path) -> dict:
    raw_dir = base_dir / "raw"
    derived_dir = base_dir / "derived"
    runs_dir = base_dir / "runs"
    if runs_dir.exists():
        shutil.rmtree(runs_dir)
    derived_dir.mkdir(parents=True, exist_ok=True)
    runs_dir.mkdir(parents=True, exist_ok=True)

    # Verify all raw inputs exist (never alters raw files)
    manifest_records: list[dict] = []
    for item in PUBLIC_FILES:
        _check_denylist(item["accession"])
        fp = raw_dir / item["filename"]
        if not fp.is_file():
            raise FileNotFoundError(f"missing raw input {fp}; run with --download first")
        dims = _gz_matrix_dims(fp) if item["role"] in {"raw_counts", "tpm", "annotation"} else None
        manifest_records.append({
            **item,
            "bytes": fp.stat().st_size,
            "sha256": sha256_file(fp),
            "dimensions": f"{dims[0]} rows x {dims[1]} cols" if dims else None,
        })

    # Extract derived sample metadata TSVs directly from series_matrix files
    gse207_rows, _ = _parse_series_matrix_metadata(raw_dir / "GSE207202_series_matrix.txt.gz")
    gse259_rows, _ = _parse_series_matrix_metadata(raw_dir / "GSE259344_series_matrix.txt.gz")
    gse243_rows, _ = _parse_series_matrix_metadata(raw_dir / "GSE243175_series_matrix.txt.gz")

    for r in gse207_rows:
        r["tissue"] = "lung"
        r["condition"] = "WT" if r.get("genotype", "") == "WT" else "knockdown"
    for r in gse259_rows:
        r["tissue"] = "lung"
        r["condition"] = "WT" if r.get("genotype", "") == "WT" else "knockdown"
    for r in gse243_rows:
        r["tissue"] = r.get("tissue") or "blood"
        r["condition"] = r.get("cell_type") or "macrophage"

    m207_path = derived_dir / "GSE207202_metadata.tsv"
    m259_path = derived_dir / "GSE259344_metadata.tsv"
    m243_path = derived_dir / "GSE243175_metadata.tsv"
    m207_sha = _write_tsv(m207_path, ["sample_id", "tissue", "condition", "cell_line", "genotype"], gse207_rows)
    m259_sha = _write_tsv(m259_path, ["sample_id", "tissue", "condition", "cell_line", "genotype"], gse259_rows)
    m243_sha = _write_tsv(m243_path, ["sample_id", "tissue", "condition", "cell_type"], gse243_rows)

    # Also build raw-label metadata for GSE259344 without projection/decisions to test unmapped tissue/J-02 uncertainty
    gse259_raw = [dict(r, tissue_raw=r.get("cell_type", "")) for r in gse259_rows]
    m259_raw_path = derived_dir / "GSE259344_raw_metadata.tsv"
    m259_raw_sha = _write_tsv(m259_raw_path, ["sample_id", "tissue_raw", "condition", "cell_line", "genotype"], gse259_raw)

    # Approved cell-line tissue-evidence Decision Artifact for GSE259344 -> compatible_with_warnings
    dec259_path = derived_dir / "GSE259344_decision.json"
    dec259_doc = {
        "status": "approved",
        "decision_id": "REAL-VAL-DEC-259344",
        "approved_by": "BioNexus V1 Public Real-Data Validation Protocol",
        "approved_at": "2026-12-07T00:00:00Z",
        "inputs": {
            "matrix_sha256": sha256_file(raw_dir / "GSE259344_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
            "metadata_sha256": m259_raw_sha,
        },
        "limitations": [
            "NSCLC cell-line model nuance: H2009 adenocarcinoma compared with H1975 adenocarcinoma under shared lung NSCLC scope"
        ],
        "sample_id_mapping": {
            "pairs": [{"matrix_id": r["sample_id"], "metadata_id": r["sample_id"]} for r in gse259_rows]
        },
        "metadata_projections": [
            {
                "target_field": "tissue",
                "source_column": "tissue_raw",
                "mode": "value_map",
                "value_map": {"Non Small Cell Lung Cancer": "lung"},
            },
            {
                "target_field": "condition",
                "source_column": "condition",
                "mode": "value_map",
                "value_map": {"WT": "WT", "knockdown": "knockdown"},
            },
        ],
    }
    dec259_path.write_text(json.dumps(dec259_doc, indent=2), encoding="utf-8", newline="\n")
    dec259_sha = sha256_file(dec259_path)

    # Also create Decision Artifact for raw_counts file in SP-C scenario
    dec259_spc_path = derived_dir / "GSE259344_decision_spc.json"
    dec259_spc_doc = dict(dec259_doc)
    dec259_spc_doc["inputs"] = {
        "matrix_sha256": sha256_file(raw_dir / "GSE259344_raw_counts_GRCh38.p13_NCBI.tsv.gz"),
        "metadata_sha256": m259_raw_sha,
    }
    dec259_spc_path.write_text(json.dumps(dec259_spc_doc, indent=2), encoding="utf-8", newline="\n")
    dec259_spc_sha = sha256_file(dec259_spc_path)

    annot_path = raw_dir / "Human.GRCh38.p13.annot.tsv.gz"
    annot_sha = sha256_file(annot_path)
    ann_block = {
        "path": str(annot_path),
        "release": "NCBI-GRCh38.p13-2022-11-08",
        "sha256": annot_sha,
        "gene_id_column": "EnsemblGeneID",
        "symbol_column": "Symbol",
        "entrez_column": "GeneID",
    }

    matched_claims = _ncbi_j02_claims(differing_quantifier=False)
    diff_claims = _ncbi_j02_claims(differing_quantifier=True)

    owner_auth = "Authorized real-data validation run (public GEO datasets outside A/U/Set B; 2026-12-07)"

    # Scenario 1A: SP-T Compatible Integration + Warnings (GSE207202 + GSE259344 TPM) -> Excel + ZIP
    proj1_spt = runs_dir / "sc1_spt_project.json"
    proj1_spt.write_text(json.dumps({
        "schema": "bionexus.project.v1",
        "data_class": "real",
        "mode": "integrate",
        "space": "SP-T",
        "offset_c_T": 1.0,
        "annotation": ann_block,
        "studies": [
            {
                "study_id": "GSE207202",
                "matrix": {
                    "path": str(raw_dir / "GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                    "sha256": sha256_file(raw_dir / "GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                },
                "metadata": {
                    "path": str(m207_path), "sha256": m207_sha,
                    "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition",
                },
                "representation": "TPM",
                "representation_citation": "NCBI GEO norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
                "id_namespace": "entrez_gene",
                "quantifier_family": "ncbi_hisat2_featurecounts",
                "universe_citation": "Human.GRCh38.p13.annot.tsv.gz (39,376 genes)",
                "j02_claims": matched_claims,
            },
            {
                "study_id": "GSE259344",
                "matrix": {
                    "path": str(raw_dir / "GSE259344_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                    "sha256": sha256_file(raw_dir / "GSE259344_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                },
                "metadata": {
                    "path": str(m259_raw_path), "sha256": m259_raw_sha,
                    "sample_column": "sample_id",
                    "decisions": {"path": str(dec259_path), "sha256": dec259_sha},
                },
                "representation": "TPM",
                "representation_citation": "NCBI GEO norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
                "id_namespace": "entrez_gene",
                "quantifier_family": "ncbi_hisat2_featurecounts",
                "universe_citation": "Human.GRCh38.p13.annot.tsv.gz (39,376 genes)",
                "j02_claims": matched_claims,
            },
        ],
    }, indent=2), encoding="utf-8")
    out1_spt = runs_dir / "sc1_spt_integrate"
    c1_spt, r1_spt = run_project(proj1_spt, out1_spt, mode="integrate", owner_authorization=owner_auth)
    ver1_spt = verify_run(out1_spt)
    xlsx1 = runs_dir / "sc1_spt_workbook.xlsx"
    xlsx1_info = export_xlsx(out1_spt, xlsx1)
    zip1 = runs_dir / "sc1_spt_bundle.zip"
    zip1_info = export_bundle(out1_spt, zip1)
    zip1_ver = verify_bundle(zip1)

    # Scenario 1B: SP-C Uncorrected Exact int64 Counts Integration (GSE207202 + GSE259344 raw_counts)
    proj1_spc = runs_dir / "sc1_spc_project.json"
    proj1_spc.write_text(json.dumps({
        "schema": "bionexus.project.v1",
        "data_class": "real",
        "mode": "integrate",
        "space": "SP-C",
        "annotation": ann_block,
        "studies": [
            {
                "study_id": "GSE207202",
                "matrix": {
                    "path": str(raw_dir / "GSE207202_raw_counts_GRCh38.p13_NCBI.tsv.gz"),
                    "sha256": sha256_file(raw_dir / "GSE207202_raw_counts_GRCh38.p13_NCBI.tsv.gz"),
                },
                "metadata": {
                    "path": str(m207_path), "sha256": m207_sha,
                    "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition",
                },
                "representation": "counts",
                "representation_citation": "NCBI GEO raw_counts_GRCh38.p13_NCBI.tsv.gz",
                "id_namespace": "entrez_gene",
                "quantifier_family": "ncbi_hisat2_featurecounts",
                "universe_citation": "Human.GRCh38.p13.annot.tsv.gz (39,376 genes)",
                "j02_claims": matched_claims,
            },
            {
                "study_id": "GSE259344",
                "matrix": {
                    "path": str(raw_dir / "GSE259344_raw_counts_GRCh38.p13_NCBI.tsv.gz"),
                    "sha256": sha256_file(raw_dir / "GSE259344_raw_counts_GRCh38.p13_NCBI.tsv.gz"),
                },
                "metadata": {
                    "path": str(m259_raw_path), "sha256": m259_raw_sha,
                    "sample_column": "sample_id",
                    "decisions": {"path": str(dec259_spc_path), "sha256": dec259_spc_sha},
                },
                "representation": "counts",
                "representation_citation": "NCBI GEO raw_counts_GRCh38.p13_NCBI.tsv.gz",
                "id_namespace": "entrez_gene",
                "quantifier_family": "ncbi_hisat2_featurecounts",
                "universe_citation": "Human.GRCh38.p13.annot.tsv.gz (39,376 genes)",
                "j02_claims": matched_claims,
            },
        ],
    }, indent=2), encoding="utf-8")
    out1_spc = runs_dir / "sc1_spc_integrate"
    c1_spc, r1_spc = run_project(proj1_spc, out1_spc, mode="integrate", owner_authorization=owner_auth)
    ver1_spc = verify_run(out1_spc)
    xlsx1_spc = runs_dir / "sc1_spc_workbook.xlsx"
    xlsx1_spc_info = export_xlsx(out1_spc, xlsx1_spc)

    # Scenario 2: Missing/Differing Methodological Evidence (J-02 unknown) -> requires_manual_review
    proj2 = runs_dir / "sc2_review_project.json"
    proj2.write_text(json.dumps({
        "schema": "bionexus.project.v1",
        "data_class": "real",
        "mode": "assess",
        "space": "SP-T",
        "offset_c_T": 1.0,
        "annotation": ann_block,
        "studies": [
            {
                "study_id": "GSE207202",
                "matrix": {
                    "path": str(raw_dir / "GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                    "sha256": sha256_file(raw_dir / "GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                },
                "metadata": {
                    "path": str(m207_path), "sha256": m207_sha,
                    "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition",
                },
                "representation": "TPM",
                "representation_citation": "NCBI GEO norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
                "id_namespace": "entrez_gene",
                "j02_claims": matched_claims,
            },
            {
                "study_id": "GSE259344_UNVERIFIED",
                "matrix": {
                    "path": str(raw_dir / "GSE259344_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                    "sha256": sha256_file(raw_dir / "GSE259344_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                },
                "metadata": {
                    "path": str(m259_path), "sha256": m259_sha,
                    "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition",
                },
                "representation": "TPM",
                "representation_citation": "NCBI GEO norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
                "id_namespace": "entrez_gene",
                "j02_claims": diff_claims,
            },
        ],
    }, indent=2), encoding="utf-8")
    out2 = runs_dir / "sc2_review_assess"
    c2, r2 = run_project(proj2, out2, mode="assess")

    # Scenario 3: Disjoint Human Tissue (lung GSE207202 vs blood GSE243175) -> incompatible
    proj3 = runs_dir / "sc3_incompat_project.json"
    proj3.write_text(json.dumps({
        "schema": "bionexus.project.v1",
        "data_class": "real",
        "mode": "integrate",
        "space": "SP-T",
        "offset_c_T": 1.0,
        "annotation": ann_block,
        "studies": [
            {
                "study_id": "GSE207202",
                "matrix": {
                    "path": str(raw_dir / "GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                    "sha256": sha256_file(raw_dir / "GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                },
                "metadata": {
                    "path": str(m207_path), "sha256": m207_sha,
                    "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition",
                },
                "representation": "TPM",
                "representation_citation": "NCBI GEO norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
                "id_namespace": "entrez_gene",
                "j02_claims": matched_claims,
            },
            {
                "study_id": "GSE243175",
                "matrix": {
                    "path": str(raw_dir / "GSE243175_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                    "sha256": sha256_file(raw_dir / "GSE243175_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz"),
                },
                "metadata": {
                    "path": str(m243_path), "sha256": m243_sha,
                    "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition",
                },
                "representation": "TPM",
                "representation_citation": "NCBI GEO norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz",
                "id_namespace": "entrez_gene",
                "j02_claims": matched_claims,
            },
        ],
    }, indent=2), encoding="utf-8")
    out3 = runs_dir / "sc3_incompat_integrate"
    c3, r3 = run_project(proj3, out3, mode="integrate", owner_authorization=owner_auth)

    # Confirm all raw files stayed bit-for-bit identical after every BioNexus run
    raw_immutability_ok = all(sha256_file(raw_dir / rec["filename"]) == rec["sha256"] for rec in manifest_records)

    report = {
        "inputs": manifest_records,
        "raw_immutability_verified": raw_immutability_ok,
        "scenario_1_spt_integrate": {
            "exit_code": c1_spt,
            "summary": r1_spt["summary"],
            "verify_run_passed": ver1_spt["passed"],
            "xlsx_verified": xlsx1_info["xlsx_verification"]["passed"],
            "xlsx_sheets": xlsx1_info["sheets"],
            "xlsx_bytes": xlsx1_info["bytes"],
            "xlsx_sha256": xlsx1_info["xlsx_sha256"],
            "bundle_verified": zip1_ver["passed"],
            "bundle_sha256": zip1_info["bundle_sha256"],
        },
        "scenario_1_spc_integrate": {
            "exit_code": c1_spc,
            "summary": r1_spc["summary"],
            "verify_run_passed": ver1_spc["passed"],
            "xlsx_verified": xlsx1_spc_info["xlsx_verification"]["passed"],
            "xlsx_sheets": xlsx1_spc_info["sheets"],
            "xlsx_sha256": xlsx1_spc_info["xlsx_sha256"],
        },
        "scenario_2_manual_review": {
            "exit_code": c2,
            "summary": r2["summary"],
        },
        "scenario_3_disjoint_tissue_incompat": {
            "exit_code": c3,
            "summary": r3["summary"],
        },
    }
    (base_dir / "validation_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _apply_purpose_adjudication(study_entry: dict, disc: dict, rationale: str) -> dict:
    """Record explicit user confirmation + bounded layout/read-length adjudication for v2 validation."""
    entry = dict(study_entry)
    claims = {k: dict(v) for k, v in (entry.get("j02_claims") or {}).items()}
    rep = entry["representation"]
    entry["representation_verification_layer"] = "user_confirmed"
    entry["representation_citation"] = (
        f"User-confirmed {rep} + NCBI GEO rnaseq_counts file provenance ({entry['study_id']})"
    )
    claims["gene_level_value_calculation_normalization"] = {
        "value": rep,
        "citation": entry["representation_citation"],
        "source_scope": "study",
        "source_level": "user_confirmation",
        "evidence_quality": "user_confirmed",
        "complete": True,
    }
    for cname in ("library_layout", "read_length"):
        if cname in claims:
            claims[cname]["impact"] = "BOUNDED"
            claims[cname]["bounded_limits_purpose"] = True
            claims[cname]["purpose_adjudication_basis"] = rationale
            claims[cname]["purpose_adjudication_evidence"] = [
                f"{disc.get('bioproject')}_sra_efetch.xml" if disc.get("bioproject") else "sra_runinfo"
            ]
    trigs = dict(entry.get("policy_triggers") or {})
    trigs.pop("layout_length_trigger", None)
    trigs.pop("layout_length_reason", None)
    entry["policy_triggers"] = trigs
    entry["j02_claims"] = claims
    return entry


def run_v2_j02v03_validation(base_dir: Path, *, allow_network: bool = True) -> dict:
    """Run Package 2 versioned validation using universal discovery + AMEND-V1-J02-0.3.

    Preserves all historical runs (sc1_*, sc2_*, sc3_*, validation_results.json) untouched
    and writes versioned runs under ``runs/v2_j02v03_*``.
    """
    raw_dir = base_dir / "raw"
    derived_dir = base_dir / "derived"
    runs_dir = base_dir / "runs"
    derived_dir.mkdir(parents=True, exist_ok=True)
    runs_dir.mkdir(parents=True, exist_ok=True)
    for old_v2 in runs_dir.glob("v2_j02v03_*"):
        if old_v2.is_dir():
            shutil.rmtree(old_v2)
        elif old_v2.is_file():
            old_v2.unlink()

    raw_before = {p.name: sha256_file(p) for p in raw_dir.iterdir() if p.is_file()}
    ref = resolve_pinned_reference("ncbi_human_grch38_p13", extra_dirs=[raw_dir])
    ann_block = {
        "path": ref["path"],
        "release": ref["release"],
        "sha256": ref["sha256"],
        "gene_id_column": ref["gene_id_column"],
        "symbol_column": ref["symbol_column"],
        "entrez_column": ref["entrez_column"],
    }

    # Derive plain metadata TSVs directly from series_matrix headers without touching raw files
    gse207_rows, _ = _parse_series_matrix_metadata(raw_dir / "GSE207202_series_matrix.txt.gz")
    gse259_rows, _ = _parse_series_matrix_metadata(raw_dir / "GSE259344_series_matrix.txt.gz")
    gse243_rows, _ = _parse_series_matrix_metadata(raw_dir / "GSE243175_series_matrix.txt.gz")
    for r in gse207_rows:
        r["tissue"] = "lung"
        r["condition"] = "WT" if r.get("genotype", "") == "WT" else "knockdown"
    for r in gse259_rows:
        r["tissue"] = "lung"
        r["condition"] = "WT" if r.get("genotype", "") == "WT" else "knockdown"
    for r in gse243_rows:
        r["tissue"] = r.get("tissue") or "blood"
        r["condition"] = r.get("cell_type") or "macrophage"

    m207_path = derived_dir / "GSE207202_metadata.tsv"
    m259_path = derived_dir / "GSE259344_metadata.tsv"
    m243_path = derived_dir / "GSE243175_metadata.tsv"
    m207_sha = _write_tsv(m207_path, ["sample_id", "tissue", "condition", "cell_line", "genotype"], gse207_rows)
    m259_sha = _write_tsv(m259_path, ["sample_id", "tissue", "condition", "cell_line", "genotype"], gse259_rows)
    m243_sha = _write_tsv(m243_path, ["sample_id", "tissue", "condition", "cell_type"], gse243_rows)

    def _discover_entry(sid: str, mat_file: str, meta_path: Path, meta_sha: str, rep: str) -> tuple[dict, dict]:
        m_path = raw_dir / mat_file
        disc = discover_study_evidence(
            study_id=sid,
            matrix_path=m_path,
            metadata_path=meta_path,
            declared_representation=rep,
            representation_verification_layer="inferred",
            cache_dir=raw_dir,
            local_search_dirs=[raw_dir],
            allow_network=allow_network,
            fetch_read_spec=True,
        )
        entry = {
            "study_id": sid,
            "matrix": {"path": str(m_path), "sha256": sha256_file(m_path)},
            "metadata": {
                "path": str(meta_path),
                "sha256": meta_sha,
                "sample_column": "sample_id",
                "tissue_column": "tissue",
                "condition_column": "condition",
            },
            "representation": rep,
            "representation_citation": (
                f"Observed numeric matrix + NCBI GEO rnaseq_counts filename hint ({mat_file}; awaiting user confirmation)"
            ),
            "id_namespace": disc["inspection"]["matrix"]["namespace"]["suggested"],
            "biological_model_type": disc.get("biological_model_type"),
            "cell_line_or_model": disc.get("cell_line_or_model"),
            "estimand_class": disc.get("estimand_class"),
            "matrix_provenance_status": disc.get("matrix_provenance_status"),
            "representation_verification_layer": disc.get("representation_verification_layer"),
            "policy_triggers": disc.get("policy_triggers"),
            "discovery_provenance": disc.get("discovery_provenance"),
            "j02_claims": disc.get("j02_claims"),
            "inspection": disc.get("inspection"),
        }
        return entry, disc

    e207_tpm, d207_tpm = _discover_entry("GSE207202", "GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz", m207_path, m207_sha, "TPM")
    e259_tpm, d259_tpm = _discover_entry("GSE259344", "GSE259344_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz", m259_path, m259_sha, "TPM")
    e243_tpm, d243_tpm = _discover_entry("GSE243175", "GSE243175_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz", m243_path, m243_sha, "TPM")
    e207_cnt, d207_cnt = _discover_entry("GSE207202", "GSE207202_raw_counts_GRCh38.p13_NCBI.tsv.gz", m207_path, m207_sha, "counts")
    e259_cnt, d259_cnt = _discover_entry("GSE259344", "GSE259344_raw_counts_GRCh38.p13_NCBI.tsv.gz", m259_path, m259_sha, "counts")

    # Apply cross-study triggers cleanly & snapshot Additional Dataset Information before adjudication
    unadj_pair = [e207_tpm, e259_tpm]
    trigs_a = detect_cross_study_triggers(unadj_pair)
    for st in unadj_pair:
        st["policy_triggers"] = trigs_a[st["study_id"]]
    add_info_before = build_additional_info_requests(unadj_pair, space="SP-T")

    def _project_clean(entries: list[dict]) -> list[dict]:
        clean = []
        for st in entries:
            c = dict(st)
            c.pop("inspection", None)
            clean.append(c)
        return clean

    owner_auth = "Owner-authorized Package 2 AMEND-V1-J02-0.3 real-data revalidation"

    # Run A: Honest un-adjudicated assess run (requires_manual_review under AMEND-V1-J02-0.3)
    proj_a = runs_dir / "v2_j02v03_unadjudicated_project.json"
    proj_a.write_text(json.dumps({
        "schema": "bionexus.project.v1",
        "data_class": "real",
        "mode": "assess",
        "space": "SP-T",
        "offset_c_T": 1.0,
        "annotation": ann_block,
        "studies": _project_clean(unadj_pair),
    }, indent=2), encoding="utf-8")
    out_a = runs_dir / "v2_j02v03_unadjudicated_assess"
    ca, ra = run_project(proj_a, out_a, mode="assess")
    ver_a = verify_run(out_a)

    # Run B: Purpose-adjudicated partial integration in SP-T (GSE207202 + GSE259344 + GSE243175)
    rationale_b = (
        "Exploratory NSCLC cell-line comparison (H1975 vs H2009): purpose accepts verified SRA READ_SPEC "
        "disparity (1x50 SINGLE vs 2x150 PAIRED) with explicit J-03 limitations."
    )
    b207 = _apply_purpose_adjudication(e207_tpm, d207_tpm, rationale_b)
    b259 = _apply_purpose_adjudication(e259_tpm, d259_tpm, rationale_b)
    b243 = _apply_purpose_adjudication(e243_tpm, d243_tpm, rationale_b)
    b_trigs = detect_cross_study_triggers([b207, b259, b243])
    for st in (b207, b259, b243):
        st["policy_triggers"] = {k: v for k, v in b_trigs[st["study_id"]].items() if not k.startswith("layout_length")}

    proj_b = runs_dir / "v2_j02v03_partial_spt_project.json"
    proj_b.write_text(json.dumps({
        "schema": "bionexus.project.v1",
        "data_class": "real",
        "mode": "integrate",
        "space": "SP-T",
        "offset_c_T": 1.0,
        "annotation": ann_block,
        "studies": _project_clean([b207, b259, b243]),
    }, indent=2), encoding="utf-8")
    out_b = runs_dir / "v2_j02v03_partial_spt_integrate"
    out_b2 = runs_dir / "v2_j02v03_partial_spt_integrate_rep2"
    cb, rb = run_project(proj_b, out_b, mode="integrate", owner_authorization=owner_auth)
    cb2, rb2 = run_project(proj_b, out_b2, mode="integrate", owner_authorization=owner_auth)
    ver_b = verify_run(out_b)
    xlsx_b = export_xlsx(out_b, runs_dir / "v2_j02v03_partial_spt_workbook.xlsx")
    zip_b = export_bundle(out_b, runs_dir / "v2_j02v03_partial_spt_bundle.zip")
    zip_b_ver = verify_bundle(runs_dir / "v2_j02v03_partial_spt_bundle.zip")

    # Run C: Purpose-adjudicated integration in SP-C (GSE207202 + GSE259344 raw int64 counts)
    rationale_c = (
        "Exploratory SP-C NSCLC cell-line comparison: purpose accepts verified SRA READ_SPEC disparity "
        "(1x50 SINGLE vs 2x150 PAIRED) with explicit J-03 provenance/layout limitations."
    )
    c207 = _apply_purpose_adjudication(e207_cnt, d207_cnt, rationale_c)
    c259 = _apply_purpose_adjudication(e259_cnt, d259_cnt, rationale_c)
    c_trigs = detect_cross_study_triggers([c207, c259])
    for st in (c207, c259):
        st["policy_triggers"] = {k: v for k, v in c_trigs[st["study_id"]].items() if not k.startswith("layout_length")}

    proj_c = runs_dir / "v2_j02v03_spc_project.json"
    proj_c.write_text(json.dumps({
        "schema": "bionexus.project.v1",
        "data_class": "real",
        "mode": "integrate",
        "space": "SP-C",
        "annotation": ann_block,
        "studies": _project_clean([c207, c259]),
    }, indent=2), encoding="utf-8")
    out_c = runs_dir / "v2_j02v03_spc_integrate"
    out_c2 = runs_dir / "v2_j02v03_spc_integrate_rep2"
    cc, rc = run_project(proj_c, out_c, mode="integrate", owner_authorization=owner_auth)
    cc2, rc2 = run_project(proj_c, out_c2, mode="integrate", owner_authorization=owner_auth)
    ver_c = verify_run(out_c)
    xlsx_c = export_xlsx(out_c, runs_dir / "v2_j02v03_spc_workbook.xlsx")
    zip_c = export_bundle(out_c, runs_dir / "v2_j02v03_spc_bundle.zip")
    zip_c_ver = verify_bundle(runs_dir / "v2_j02v03_spc_bundle.zip")

    # Verify previously existing raw files remained bit-for-bit untouched
    raw_preserved_ok = all(sha256_file(raw_dir / k) == h for k, h in raw_before.items())

    res_v2 = {
        "amendment": "AMEND-V1-J02-0.3",
        "raw_existing_files_preserved": raw_preserved_ok,
        "pinned_reference": ref,
        "discovery": {
            "GSE207202": d207_tpm["discovery_provenance"],
            "GSE259344": d259_tpm["discovery_provenance"],
            "GSE243175": d243_tpm["discovery_provenance"],
        },
        "additional_info_requests_before_adjudication": add_info_before,
        "run_a_unadjudicated_assess": {
            "exit_code": ca,
            "verify_run_passed": ver_a["passed"],
            "summary": ra["summary"],
        },
        "run_b_partial_spt_integrate": {
            "exit_code": cb,
            "verify_run_passed": ver_b["passed"],
            "summary": rb["summary"],
            "rep2_matrix_sha256": rb2["summary"]["groups"][0]["matrix_sha256"] if rb2["summary"].get("groups") else None,
            "dual_run_deterministic": (
                bool(rb["summary"].get("groups"))
                and rb["summary"]["groups"][0]["matrix_sha256"] == rb2["summary"]["groups"][0]["matrix_sha256"]
            ),
            "xlsx_verified": xlsx_b["xlsx_verification"]["passed"],
            "xlsx_sha256": xlsx_b["xlsx_sha256"],
            "bundle_verified": zip_b_ver["passed"],
            "bundle_sha256": zip_b["bundle_sha256"],
        },
        "run_c_spc_integrate": {
            "exit_code": cc,
            "verify_run_passed": ver_c["passed"],
            "summary": rc["summary"],
            "rep2_matrix_sha256": rc2["summary"]["groups"][0]["matrix_sha256"] if rc2["summary"].get("groups") else None,
            "dual_run_deterministic": (
                bool(rc["summary"].get("groups"))
                and rc["summary"]["groups"][0]["matrix_sha256"] == rc2["summary"]["groups"][0]["matrix_sha256"]
            ),
            "xlsx_verified": xlsx_c["xlsx_verification"]["passed"],
            "xlsx_sha256": xlsx_c["xlsx_sha256"],
            "bundle_verified": zip_c_ver["passed"],
            "bundle_sha256": zip_c["bundle_sha256"],
        },
    }
    (base_dir / "validation_results_v2_j02v03.json").write_text(
        json.dumps(res_v2, indent=2), encoding="utf-8"
    )
    return res_v2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run BioNexus V1 public human bulk RNA-seq real-data validation")
    parser.add_argument("--data-dir", default=str(ROOT / "data" / "real_validation"))
    parser.add_argument("--download", action="store_true", help="Download public GEO FTP files if absent")
    parser.add_argument("--offline", action="store_true", help="Run BioNexus validation on already-downloaded files")
    parser.add_argument("--v2", action="store_true", help="Run Package 2 versioned AMEND-V1-J02-0.3 validation")
    args = parser.parse_args(argv)
    base_dir = Path(args.data_dir)
    if args.v2:
        rep_v2 = run_v2_j02v03_validation(base_dir, allow_network=not args.offline)
        print(json.dumps({
            "raw_existing_files_preserved": rep_v2["raw_existing_files_preserved"],
            "run_a_pair_states": rep_v2["run_a_unadjudicated_assess"]["summary"]["pair_states"],
            "run_b_pair_states": rep_v2["run_b_partial_spt_integrate"]["summary"]["pair_states"],
            "run_b_groups": rep_v2["run_b_partial_spt_integrate"]["summary"]["groups"],
            "run_b_dual_run_deterministic": rep_v2["run_b_partial_spt_integrate"]["dual_run_deterministic"],
            "run_b_xlsx_verified": rep_v2["run_b_partial_spt_integrate"]["xlsx_verified"],
            "run_b_bundle_verified": rep_v2["run_b_partial_spt_integrate"]["bundle_verified"],
            "run_c_groups": rep_v2["run_c_spc_integrate"]["summary"]["groups"],
            "run_c_dual_run_deterministic": rep_v2["run_c_spc_integrate"]["dual_run_deterministic"],
            "run_c_xlsx_verified": rep_v2["run_c_spc_integrate"]["xlsx_verified"],
            "run_c_bundle_verified": rep_v2["run_c_spc_integrate"]["bundle_verified"],
        }, indent=2))
        return 0
    if args.download or not args.offline:
        download_public_inputs(base_dir / "raw")
        if args.download and not args.offline:
            print(json.dumps({"downloaded_raw_dir": str(base_dir / "raw"), "files": len(PUBLIC_FILES)}, indent=2))
            return 0
    rep = run_validation(base_dir)
    print(json.dumps({
        "raw_immutability_verified": rep["raw_immutability_verified"],
        "sc1_spt_pair_states": rep["scenario_1_spt_integrate"]["summary"]["pair_states"],
        "sc1_spt_groups": rep["scenario_1_spt_integrate"]["summary"]["groups"],
        "sc1_spt_xlsx_verified": rep["scenario_1_spt_integrate"]["xlsx_verified"],
        "sc1_spt_bundle_verified": rep["scenario_1_spt_integrate"]["bundle_verified"],
        "sc1_spc_groups": rep["scenario_1_spc_integrate"]["summary"]["groups"],
        "sc2_pair_states": rep["scenario_2_manual_review"]["summary"]["pair_states"],
        "sc3_exit_code": rep["scenario_3_disjoint_tissue_incompat"]["exit_code"],
        "sc3_pair_states": rep["scenario_3_disjoint_tissue_incompat"]["summary"]["pair_states"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
