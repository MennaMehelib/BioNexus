# BioNexus V1

**Evidence-driven compatibility and integration engine for human bulk RNA-seq gene-level expression matrices.**

BioNexus V1 evaluates whether heterogeneous bulk RNA-seq gene-level datasets and their sample metadata can be scientifically integrated, explains every admissibility gate and compatibility block with ranked unlock questions, performs permitted integration only for compatible cliques, validates integrated outputs back against immutable source inputs (**V-01**), renders verified HTML5 reports, and packages tamper-evident ZIP bundles.

---

## Scientific Scope & Core Guarantees

### Supported Scope (V1)
- **Organism:** Human (`Homo sapiens`)
- **Modality:** Bulk RNA-seq gene-level expression matrices (`.tsv`, `.csv`, `.tsv.gz`) + sample metadata tables
- **Integration Spaces:**
  - `SP-T` (`log2(TPM + c_T)`): admits `TPM` (R4) and length-normalized `RPKM` / `FPKM` (R5; `FPKM-UQ` gated by rule register `T-02 >= 0.2`)
  - `SP-P` (`log2(CPM + c_P)`): admits raw integer `counts` (R1), `estimated_counts` (R2), and single-scalar-per-sample linear count normalizations `CPM` / `TMM` / `DESeq2` / `UQ` (R3)
  - `SP-C` (`uncorrected raw integer counts`): admits exact non-negative `int64` `counts` (`R1`) parsed directly from original text tokens without float64 coercion, scaling, library-size closure, log offset, or batch correction (ComBat-seq / `B-03` / `B-04` remain disabled)
- **Out of Scope (refused fail-closed):** FASTQ / raw reads, single-cell RNA-seq, miRNA/non-coding specialized assays, cross-species integration, clinical prediction, AI-generated scientific decisions, transcript/isoform-level integration, differential expression / enrichment analysis, and disabled batch-correction algorithms (`B-01`–`B-04` / ComBat-seq).

### Four Explicit Compatibility Outcomes (J-04)
1. **`compatible`** — All required study, representation, namespace, annotation, J-02 methodological, and common-tissue checks pass (`passes_integration_gate = true`).
2. **`compatible_with_warnings`** — Compatible within documented limitations (e.g., Owner-approved tissue-evidence differences) that remain explicitly preserved in manifests and reports (`passes_integration_gate = true`).
3. **`requires_manual_review`** — Missing methodological evidence (`need_fact`), unapproved adjudication (`need_decision`), or cross-annotation/space mismatch (`not_assessable`); integration gate closes (`passes_integration_gate = false`) and ranked unlock questions are emitted.
4. **`incompatible`** — Hard scientific blocker (`blocked`), such as disjoint tissues across admitted studies, unsupported representation in the target space, or out-of-scope organism/technology; integration gate closes permanently for that pair/study. Rejection is a valid scientific outcome.

### Non-Negotiable Safety & Provenance Rules
- **Input Immutability:** Original matrices, metadata, annotations, and decision artifacts are hashed with SHA-256 and never overwritten or modified.
- **No Silent Value Distortion:** BioNexus never silently zero-fills missing genes, imputes `NA`s, rounds floating-point values, or reconstructs counts from TPM/FPKM/RPKM.
- **Real-Data Owner Authorization Guard & Trust Boundaries:** Integrating a project with `data_class: "real"` in `integrate` mode fails closed (`EXIT_UNAUTHORIZED = 4` / HTTP `403`) unless explicit `--owner-authorization` text is provided and recorded in `run_manifest.json`. Compatibility-only `assess` runs remain permitted without producing any matrix.
  - **Web UI (`bionexus ui`):** The local server enforces **server-side dataset origin classification**. Only datasets created server-side via `load-demo` may run as `synthetic`. Any session containing user-uploaded files is locked to `data_class = "real"` server-side (even if a request attempts to submit `data_class: "synthetic"` or omit `data_class`), blocking un-authorized integration with HTTP `403`.
  - **Local CLI (`bionexus integrate`):** `project.json` treats `data_class` as an explicit local-operator project declaration, assuming trusted local execution of project manifests.
- **Fail-Closed Export & Windows NTFS Junction Protection:** `export_bundle` verifies `run_dir` integrity (`verify_run`), refuses overwrites, rejects paths inside `run_dir`, and rejects symlinks as well as Windows NTFS directory junctions (`FILE_ATTRIBUTE_REPARSE_POINT` / reparse tags) on `run_dir`, `out_path`, `out_path.parent`, and any descendant directory/file. Repeated `POST /api/.../export` and `GET /.../bundle.zip` Web UI calls re-verify both `run_dir` (`verify_run`) and the cached archive's SHA-256 + internal manifest (`verify_bundle`), failing closed with HTTP `409` if either was modified.
- **Gated Rules Remain Governed:** Disabled or conditional rules (`T-03`, `G-01`–`G-04` conditional hooks, `N-05`, etc.) stay controlled by `src/bionexus/rules_register.json` and fail closed unless authorized.

---

## Fresh-Machine Quick Start & Installation

- **Python:** `>= 3.10`
- **Core Runtime Dependencies:** `pandas`, `numpy` (Web UI, export, bundle verification, and HTML reporting use only Python standard library modules)
- **Test Dependency:** `pytest`

### Launch on a Fresh Machine (Windows PowerShell)
```powershell
git clone https://github.com/MennaMehelib/BioNexus.git
cd BioNexus
git checkout implementation/m1-intake
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install .
bionexus ui
```

### Launch on a Fresh Machine (Linux / macOS bash)
```bash
git clone https://github.com/MennaMehelib/BioNexus.git
cd BioNexus
git checkout implementation/m1-intake
python3 -m venv .venv
source .venv/bin/activate
pip install .
bionexus ui
```

*(Note: in offline environments where `pandas` and `numpy` are already present in the base environment, create the venv with `--system-site-packages` and install with `pip install --no-build-isolation --no-deps .`. For development with `pytest`, install with `pip install -e .[test]`.)*

Or run directly from source without installation by adding `src` to `PYTHONPATH`:

```bash
# PowerShell (Windows)
$env:PYTHONPATH = "D:\BioNexus\src"
python -m bionexus.cli --help

# bash / zsh (Linux / macOS)
PYTHONPATH=src python -m bionexus.cli --help
```

---

## CLI Reference

When installed (`pip install -e .`), all commands are available under `bionexus` (or `python -m bionexus.cli`):

```text
bionexus {intake,integrate,assess,verify-run,report-html,export,verify-bundle,ui}
```

### 1. Study Intake & Representation Verification (`intake`)
```bash
bionexus intake \
  --matrix study_matrix.tsv \
  --metadata study_metadata.tsv \
  --metadata-id-column sample_id \
  --declared organism="Homo sapiens" technology="bulk RNA-seq" level=gene representation=TPM id_type=ensembl_gene \
  --out ./out/intake_study1
```

### 2. Compatibility Assessment Only (`assess` — builds no matrix)
```bash
bionexus assess project.json --out ./out/run_assess
```

### 3. Permitted Integration (`integrate` — builds only verified compatible groups)
```bash
# Synthetic project
bionexus integrate project.json --out ./out/run_integrate

# Real-data project (requires explicit Owner authorization)
bionexus integrate real_project.json --out ./out/run_real --owner-authorization "Owner approval ref ..."
```

### 4. Verify Run Integrity (`verify-run`)
Re-checks all output hashes in `run_manifest.json`, group manifests, unexpected files, and input SHA-256 pins:
```bash
bionexus verify-run ./out/run_integrate
```

### 5. Verified Read-Only HTML5 Report (`report-html`)
Fails closed if `verify-run` does not pass; must write outside `run_dir`:
```bash
bionexus report-html ./out/run_integrate --out ./out/report.html
```

### 6. Hash-Manifested Export Bundle & Verification (`export`, `verify-bundle`)
Verifies `run_dir`, embeds `report.html` + `bundle_manifest.json` (`bionexus.export_bundle.v1`), writes `.zip` atomically outside `run_dir`, and verifies every member hash:
```bash
bionexus export ./out/run_integrate --out ./out/bionexus_bundle.zip
bionexus verify-bundle ./out/bionexus_bundle.zip
```

### 7. Local Interactive Web UI (`ui`)
```bash
bionexus ui --host 127.0.0.1 --port 8765
```
Pass `--no-open` to avoid opening a browser automatically, or `--workspace <dir>` to persist session workspaces at a chosen path.

---

## Web UI Workflow (`src/bionexus/web.py`)

The local Web UI uses Python's `ThreadingHTTPServer` and invokes the real BioNexus backend directly:
1. **Load Reproducible Synthetic Demo** or **Upload Files** (expression matrix, sample metadata, pinned gene annotation, approved metadata decisions JSON) with immutable per-upload storage and SHA-256 pinning. When uploading an annotation, Study ID / Representation / Namespace inputs are automatically disabled; for study matrices/metadata/decisions, a non-empty Study ID is required.
2. **Run Intake (M1)** per study to inspect a per-check validation table (`Check ID`, `Rule`, `Outcome`, `Decision Basis`, `Limitations`).
3. **Assess Compatibility (`assess`)** or **Run Permitted Integration (`integrate`)** in `SP-T`, `SP-P`, or uncorrected `SP-C` raw integer counts, displaying KPIs, study admission/exclusion tables, color-coded pairwise compatibility states (`compatible`, `compatible_with_warnings`, `requires_manual_review`, `incompatible`) with expandable scientific findings, `V-01 PASS`/`FAIL` validation status, ranked unlock questions, and exclusions.
4. **Verify Run**, open the standalone **HTML Report**, and **Export & Download Verified ZIP Bundle**.
5. **Reopen & Verify Exported Bundle (.zip)** in Section 6 of the Web UI (or run `bionexus verify-bundle <bundle.zip>` from the CLI) to re-verify all member SHA-256 hashes against `bundle_manifest.json` and view the reopened run summary.

---

## Reproducible End-to-End Demo

Run the self-contained offline synthetic demo:

```bash
python scripts/run_demo.py --output-dir ./demo_output
```

(If `--output-dir` is omitted, a fresh temporary directory is created.)

The demo executes `intake`, `assess`, `integrate`, `verify-run`, `report-html`, `export`, and `verify-bundle` across six synthetic studies plus an out-of-scope mouse dataset:
- `S1 | S2` -> `compatible`
- `S1 | S3_WARN` (approved metadata decision with tissue-evidence limitation) -> `compatible_with_warnings`
- `S1 | S6` (different quantification approach lacking impact evidence) -> `requires_manual_review`
- `S1 | S_BLOOD` (disjoint tissue `skin` vs `blood`) & mouse intake -> `incompatible`
- `X1` (raw integer counts in `SP-T`) -> excluded at study admission (`R-05` / `T-01`)
- Integrates group `G1` (`S1, S2, S3_WARN`, 9 samples × 35 shared genes) with **V-01 PASS**, writes `report.html` and `bionexus_demo_bundle.zip`, passes `verify-bundle`, and proves all 27 input files remain SHA-256 identical.

---

## Exit Codes (`bionexus.engine.project`)

| Exit Code | Constant | Meaning |
|---:|---|---|
| `0` | `EXIT_OK` | Valid completed run (or verified report/bundle) |
| `1` | `EXIT_INTERNAL` | Internal failure, including V-01 validation failure |
| `2` | `EXIT_INVALID` | Invalid project schema, missing file, input hash mismatch, or bad CLI args |
| `3` | `EXIT_NO_GROUP` | Valid run, but compatibility gates left no group eligible for integration |
| `4` | `EXIT_UNAUTHORIZED` | `data_class: "real"` integration refused without Owner authorization |
| `5` | `EXIT_VERIFY_FAILED` | `verify-run`, `verify-bundle`, or `export`/`report-html` verification failed |

---

## Testing & Coverage

Run the full test suite (with `PYTHONPATH=src` if not editable-installed):

```bash
pytest -q -rs
```

Run the M1 rule coverage report (AC8 gate):

```bash
python scripts/coverage_report.py
```

### Known V1 Limitations
- **Disabled batch correction (`B-03` / `B-04` / ComBat-seq):** While uncorrected `SP-C` raw `int64` count integration is supported, batch-correction execution (`B-01`–`B-04` / ComBat-seq) remains disabled in V1 until `E-BATCH` and Set B validation pass.
- **Local CLI `data_class` trust boundary:** While the Web UI prevents caller-supplied `data_class="synthetic"` misclassification via server-side origin tracking, local CLI `project.json` files rely on the operator's local `data_class` declaration.
- **Windows platform test skips (4 expected skips):** POSIX `chmod 000` permissions tests (2) and Windows symlink privilege `WinError 1314` tests (2) skip cleanly on unprivileged Windows hosts.
- **Branch & Governance History:** Full V1 CLI wiring (`integrate`, `assess`, `verify-run`, `report-html`, `export`, `verify-bundle`, `ui`) and V1 release modules were completed on `implementation/m1-intake` (superseding the earlier Stage S2 `assess`/`verify-run`-only product CLI scope), while preserving `main`, protected T1.7 metadata/duplicate modules (`metadata.py`, `duplicates.py`, `test_metadata.py`, `test_duplicates.py`), and frozen `F01`–`F31` fixtures untouched.
- **Real-study governance:** Real public datasets (e.g., `A3`/`A6`) carry strict historical provenance boundaries recorded in [BIONEXUS_RECORD.md](BIONEXUS_RECORD.md); integration requires explicit Owner authorization and satisfied S3/J-02/metadata decision bindings.
