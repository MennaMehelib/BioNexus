# BioNexus V1

**Evidence-driven compatibility and integration engine for human bulk RNA-seq gene-level expression matrices.**

BioNexus V1 lets an ordinary user upload one expression matrix and one metadata file per study, automatically retrieves and SHA-256-verifies the default human reference annotation, discovers available GEO/NCBI/SRA provenance, assesses compatibility under the default **Exploratory Analysis & Pattern Discovery** purpose, integrates every scientifically eligible subset cleanly, validates integrated matrices back against immutable inputs (**V-01**), and exports verified TSV, Excel (`.xlsx`), HTML5, and tamper-evident ZIP outputs.

---

## Product Purpose, Scope, & Scientific Boundaries

### Default User Purpose (V1)
- **Active Automatically (No Selection Required):** **`Exploratory Analysis & Pattern Discovery`** — explore gene-expression patterns, discover shared patterns and differences across studies, and produce a scientifically assessed integrated gene-expression matrix.
- **Explicit Downstream Non-Claims:** Technical integration does **not** expand V1 into Differential Expression, Machine-Learning Prediction, or Meta-analysis, and does **not** imply automatic validity for pooled statistical inference without appropriate study/batch modeling.

### Supported Inputs & Integration Spaces
- **Organism & Modality:** Human (`Homo sapiens`) bulk RNA-seq gene-level matrices (`.tsv`, `.csv`, `.tsv.gz`) + sample metadata tables (1 matrix + 1 metadata per study).
- **Default Reference Annotation:** Automatically resolves or retrieves and SHA-256-verifies NCBI `Human.GRCh38.p13.annot.tsv.gz` (`GRCh38.p13`, supporting Ensembl gene IDs, HGNC symbols, and Entrez GeneIDs) without manual reference selection. Advanced custom annotation upload remains available under Advanced controls.
- **Integration Spaces:**
  - `SP-T` (`log2(TPM + c_T)`): admits `TPM` (`R4`), length-normalized `RPKM` / `FPKM` / `FPKM-UQ` (`R5`, `T-02 >= 0.2`), and unverified `unknown` (`R_UNK`) matrices preserved verbatim without scale assumptions for exploratory analysis.
  - `SP-P` (`log2(CPM + c_P)`): admits raw integer `counts` (`R1`), `estimated_counts` (`R2`), and single-scalar-per-sample linear count normalizations `CPM` / `TMM` / `DESeq2` / `UQ` (`R3`). Unverified `unknown` matrices are cleanly refused (`NOT_ASSESSABLE`).
  - `SP-C` (`uncorrected raw integer counts`): admits exact non-negative `int64` `counts` (`R1`) parsed directly from original text tokens without float64 coercion, scaling, library-size closure, log offset, or batch correction. Unverified `unknown` matrices are cleanly refused (`NOT_ASSESSABLE`).
- **Out of Scope (refused fail-closed):** FASTQ / raw reads, single-cell RNA-seq, miRNA/non-coding specialized assays, cross-species integration, transcript/isoform-level integration, clinical prediction, AI-made scientific decisions, and disabled batch-correction algorithms (`B-01`–`B-04` / ComBat-seq).

### Missing Evidence vs. Contradictions & Compatibility Outcomes (`J-04`)
- **Zero Heuristic Guessing:** BioNexus searches authoritative GEO/NCBI/SRA records (including cryptographic SHA-256 matching against NCBI `rnaseq_counts`) first, never guesses scale from numbers or filenames, and records unverified scale as `unknown/unavailable`.
- **Missing Evidence Policy:** Unavailable optional/supporting technical evidence does **not** automatically block integration or force ordinary users to answer technical questions they cannot verify; safe paths continue with explicit limitations and provenance (`J-03` `L1`–`L6`). Genuine unsupported assumptions or material contradictions block the affected study or pair while preserving eligible subsets (`partial integration`).
- **Four Explicit Outcomes (`J-04`):**
  1. **`compatible`** — All checks pass (`passes_integration_gate = true`).
  2. **`compatible_with_warnings`** — Eligible within documented provenance/methodological limitations (`passes_integration_gate = true`).
  3. **`requires_manual_review`** — Unresolved triggered/material decision (`need_fact` / `need_decision` / `not_assessable`); gate closes (`passes_integration_gate = false`) with ranked questions.
  4. **`incompatible`** — Hard scientific blocker (`blocked`, e.g., disjoint tissues, out-of-scope data, negative values in `SP-T`, or contradicted declared scale); gate closes permanently for that pair/study without blocking separate compatible cliques.

### Safety, Authorization, & Integrity Guarantees
- **Input Immutability:** Original matrices, metadata, annotations, and decision files are SHA-256 hashed on intake/upload and never modified, rounded, zero-filled, or imputed.
- **Ordinary User vs. Reserved Dataset Guard:**
  - **Ordinary User Uploads (`data_class = "user"`):** Sessions uploading user matrices/metadata run both compatibility assessment (`assess`) and permitted integration (`integrate`) directly without unnecessary HTTP `403` blocks, while server-side classification prevents masquerading user uploads as `synthetic` (HTTP `403 DATA_CLASS_MISCLASSIFICATION`).
  - **Reserved / Governed Real Datasets (`data_class = "real"`):** Reserved project accessions (`A1`–`A6`, `U1`–`U3`, `data/raw/`) continue enforcing explicit Owner authorization (`EXIT_UNAUTHORIZED = 4` / HTTP `403 UNAUTHORIZED_REAL_DATA`).
- **Fail-Closed Exports & Tamper Protection:** `export_xlsx` and `export_bundle` verify `run_dir` (`verify_run`), enforce symlink and Windows NTFS directory junction guards, self-verify every worksheet and ZIP member (`verify_xlsx`, `verify_bundle`), and re-verify cached downloads before serving (failing closed with HTTP `409` on any modification).

---

## Fresh-Machine Installation & Launch

- **Python:** `>= 3.10`
- **Core Runtime Dependencies:** `pandas`, `numpy` (Web UI HTTP server, XLSX OOXML writer, ZIP bundler, and HTML5 report use Python stdlib)
- **Test Dependency:** `pytest`

### Install & Launch (Windows PowerShell)
```powershell
git clone https://github.com/MennaMehelib/BioNexus.git
cd BioNexus
git checkout implementation/m1-intake
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install .
bionexus ui
```

### Install & Launch (Linux / macOS bash)
```bash
git clone https://github.com/MennaMehelib/BioNexus.git
cd BioNexus
git checkout implementation/m1-intake
python3 -m venv .venv
source .venv/bin/activate
pip install .
bionexus ui
```

*(In offline environments where `pandas` and `numpy` are pre-installed in the base Python, create the venv with `--system-site-packages` and run `pip install --no-build-isolation --no-deps .`. For source-tree execution without installation, add `src` to `PYTHONPATH` and run `python -m bionexus.cli ui`.)*

---

## 8-Page Interactive Web UI Workflow (`bionexus ui`)

Launch with:
```bash
bionexus ui --host 127.0.0.1 --port 8765 --workspace ./bionexus_ws
```
*(Pass `--no-open` in headless/automated environments.)*

1. **Page 1 — Welcome & Project Overview:** Shows active default `Exploratory Analysis & Pattern Discovery` purpose, V1 boundaries, and session/demo entrypoints.
2. **Page 2 — Gene Expression Matrix Intake:** Auto-pins the SHA-256-verified default GRCh38.p13 reference, accepts study matrix uploads (1 per study), inspects numeric/orientation/namespace facts without heuristic scale guessing, and runs **Auto-Discover GEO/SRA Evidence** (`GSM -> SRX -> SRR`, `READ_SPEC`, NCBI `rnaseq_counts` SHA-256 check, author-pipeline quarantine).
3. **Page 3 — Metadata Intake:** Uploads 1 metadata table per study, auto-detects `sample_id`/`tissue`/`condition` columns, verifies exact sample matching, and surfaces Additional Dataset Information cards only when a contradiction or optional refinement arises.
4. **Page 4 — Compatibility Assessment (`assess`):** Evaluates pairwise compatibility under the default exploratory purpose, displays plain-language outcomes, expandable rule findings (`J-01` T/Q/J grades, `J-02` v0.3 tiers), and ranked unlock items without altering inputs.
5. **Page 5 — Transformation & Preparation:** Clearly separates active `SP-T`/`SP-P`/`SP-C` steps from disabled batch correction (`B-01`–`B-04`) and deferred V1 rules (`R-03`, `T-04`, `T-05`).
6. **Page 6 — Integration Workspace (`integrate`):** Confirms every eligible compatible clique (`passes_integration_gate = true`) and executes `V-01`-validated integration (preserving eligible subsets when another study is incompatible).
7. **Page 7 — Results & Interpretation:** Displays KPIs (`mode/space`, samples × shared genes, `V-01 PASS`), **What Was Performed** vs. **What Was NOT Performed**, interactive integrated matrix preview, **Documented Material Limitations (`J-03` L1–L6)**, exclusions, and sample metadata ledger.
8. **Page 8 — Export & Downloads:** Generates, self-verifies, and downloads multi-sheet Excel workbooks (`.xlsx`), tamper-evident ZIP bundles (`.zip`), standalone HTML5 reports (`report.html`), and direct TSV/JSON artifacts, plus offline **Reopen & Verify Exported Bundle (.zip)** with `localStorage` session persistence across reloads.

---

## CLI Reference

```text
bionexus {intake,assess,integrate,verify-run,report-html,export,export-xlsx,verify-bundle,ui}
```

- `bionexus intake --matrix m.tsv --metadata md.tsv --declared ... --out ./out/intake`
- `bionexus assess project.json --out ./out/run_assess`
- `bionexus integrate project.json --out ./out/run_integrate [--owner-authorization "..."]`
- `bionexus verify-run ./out/run_integrate`
- `bionexus report-html ./out/run_integrate --out ./out/report.html`
- `bionexus export-xlsx ./out/run_integrate --out ./out/bionexus_workbook.xlsx`
- `bionexus export ./out/run_integrate --out ./out/bionexus_bundle.zip`
- `bionexus verify-bundle ./out/bionexus_bundle.zip`
- `bionexus ui [--host 127.0.0.1] [--port 8765] [--workspace DIR] [--no-open]`

---

## Exit Codes (`bionexus.engine.project`)

| Exit Code | Constant | Meaning |
|---:|---|---|
| `0` | `EXIT_OK` | Valid completed run (or verified report/workbook/bundle) |
| `1` | `EXIT_INTERNAL` | Internal failure, including `V-01` validation failure |
| `2` | `EXIT_INVALID` | Invalid project schema, missing file, input hash mismatch, or bad CLI args |
| `3` | `EXIT_NO_GROUP` | Valid run, but compatibility gates left no group eligible for integration |
| `4` | `EXIT_UNAUTHORIZED` | Governed `data_class: "real"` integration refused without Owner authorization |
| `5` | `EXIT_VERIFY_FAILED` | `verify-run`, `verify-bundle`, `export-xlsx`, or `export`/`report-html` verification failed |

---

## Testing, Coverage, & Governance Checks

- **Full test suite:** `pytest -q -rs` (expects 5 platform skips on unprivileged Windows: 2 POSIX `chmod 000` + 3 Windows symlink privilege checks)
- **Offline synthetic demo:** `python scripts/run_demo.py --output-dir ./demo_output`
- **Rule coverage gates (`AC8` + `25 ACCEPT_M1`):** `python scripts/coverage_report.py --json`
- **Read-only governance & pre-freeze integrity check:** `python -B scripts/verify_v1_prefreeze.py --json`

### V1 Governance Posture
- **Active Owner-Approved Policy:** Default `Exploratory Analysis & Pattern Discovery` purpose (`OWNER-V1-DEFAULT-PURPOSE-AND-MISSING-EVIDENCE`), `J-02` v0.3 (`AMEND-V1-J02-0.3`), and V1 governance alignment retiring legacy `OD-4`/`OD-3` delivery blockers without fabricating external approvals (`OWNER-V1-GOVERNANCE-ALIGNMENT-2026-12-08`; historical `OD-3`/`OD-4` `approved_by: null` preserved cleanly in `V1_GOVERNANCE_DECISIONS.json`).
- **Intentionally Disabled / Deferred in V1:** Automatic batch correction (`B-01`–`B-04` / ComBat-seq per `OD-1`), `R-03` (constant-sum), `T-04`/`R-04` (log inversion), `T-05` (cross-space length bridge), and post-V1 empirical validation (`Set B`, `E-OFFSET`, `E-BATCH`).
