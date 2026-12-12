# BioNexus V1 — Public Human Bulk RNA-Seq Real-Data Validation Report

**Validation Date:** 2026-12-07  
**Status:** Verified end-to-end across public NCBI GEO datasets (`raw_immutability_verified: true`)  
**Script:** [`scripts/run_real_data_validation.py`](scripts/run_real_data_validation.py)  
**Local Raw Storage:** `data/real_validation/` (gitignored via `/data/`; zero restricted or raw data committed)

---

## 1. Strict Exclusion & Provenance Guarantees

- **Zero Restricted Datasets Accessed:** Enforced a pre-download denylist excluding all `A1–A6` (`GSE13355`, `GSE30999`, `GSE54456`, `GSE41663`, `GSE63979`, `GSE67785`) and locked `U1–U3` (`GSE52471`, `GSE121212`, `GSE205748`) accessions as well as Set `B`.
- **Source Traceability & Immutability:** Every file was retrieved unmodified from NCBI's unauthenticated public GEO FTP mirror (`https://ftp.ncbi.nlm.nih.gov/geo/`) and verified bit-for-bit identical (`raw_immutability_verified: true`) before and after every BioNexus run.

### Public Datasets Retrieved

| Accession | Role | Filename | Dimensions | Bytes | SHA-256 | Source URL |
|---|---|---|---|---:|---|---|
| `GRCh38.p13_annot` | Pinned Human Annotation | `Human.GRCh38.p13.annot.tsv.gz` | `39,376 rows × 17 cols` | `4,417,321` | `a0b6ff49b0851334c709edbd52ae9c80ae998d66d9a30185de364ffb4a59efea` | `https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/annot/Human.GRCh38.p13.annot.tsv.gz` |
| `GSE207202` | Raw Counts (`R1`) | `GSE207202_raw_counts_GRCh38.p13_NCBI.tsv.gz` | `39,376 rows × 12 cols` | `641,430` | `eeae4eb7fbb9ea4e4289f2ea56712f1b244442f41f36c564e38d0b655ab1784b` | `https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/GSE207nnn/GSE207202_raw_counts_GRCh38.p13_NCBI.tsv.gz` |
| `GSE207202` | Normalized TPM (`R4`) | `GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz` | `39,376 rows × 12 cols` | `975,993` | `ab34adbfff338d4873d416a6c85bcfc29da0fc8b8b31e2e9276b5a6cfb1431ce` | `https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/GSE207nnn/GSE207202_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz` |
| `GSE207202` | GEO Series Matrix | `GSE207202_series_matrix.txt.gz` | 12 H1975 NSCLC samples | `3,348` | `61c1b782c466f8e75d557fe7a70d639000bdefdb9e5b86a35b084725eb0dc20b` | `https://ftp.ncbi.nlm.nih.gov/geo/series/GSE207nnn/GSE207202/matrix/GSE207202_series_matrix.txt.gz` |
| `GSE259344` | Raw Counts (`R1`) | `GSE259344_raw_counts_GRCh38.p13_NCBI.tsv.gz` | `39,376 rows × 9 cols` | `486,754` | `6fb028073cdd341640d37841c91964be080de5d4a7f1221dbb5965501dc6d858` | `https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/GSE259nnn/GSE259344_raw_counts_GRCh38.p13_NCBI.tsv.gz` |
| `GSE259344` | Normalized TPM (`R4`) | `GSE259344_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz` | `39,376 rows × 9 cols` | `745,521` | `3cf0b41f1c441b1b5283aefcee276058aec55d74509c1ef3470440ba8933747b` | `https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/GSE259nnn/GSE259344_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz` |
| `GSE259344` | GEO Series Matrix | `GSE259344_series_matrix.txt.gz` | 9 H2009 NSCLC samples | `3,118` | `23380abc36809fe8fd99478ac6a14cb2819af15930949b7c9a7a99682bbdb2d4` | `https://ftp.ncbi.nlm.nih.gov/geo/series/GSE259nnn/GSE259344/matrix/GSE259344_series_matrix.txt.gz` |
| `GSE243175` | Normalized TPM (`R4`) | `GSE243175_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz` | `39,376 rows × 7 cols` | `646,582` | `a676825271742bddc71402f271bef95d22e91825f2b9f2c8613e80796e6495fd` | `https://ftp.ncbi.nlm.nih.gov/geo/rnaseq_counts/GSE243nnn/GSE243175_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz` |
| `GSE243175` | GEO Series Matrix | `GSE243175_series_matrix.txt.gz` | Healthy donor blood macrophages | `3,466` | `80c4ebea5ae84d7f0bf92d5c4819705e6396198b74c7626e8a7be7bec6486e89` | `https://ftp.ncbi.nlm.nih.gov/geo/series/GSE243nnn/GSE243175/matrix/GSE243175_series_matrix.txt.gz` |

*(Note: GEO reports `n=8` total records in `GSE243175`, with `7` samples quantified in `GSE243175_norm_counts_TPM_GRCh38.p13_NCBI.tsv.gz`. Metadata derived from `series_matrix.txt.gz` preserves the 7 quantified GSM columns without inventing samples.)*

---

## 2. Observed Real-Data Validation Outcomes (Historical Pre-`AMEND-V1-J02-0.3` Run — Superseded)

> **Withdrawal / Revision Notice (`AMEND-V1-J02-0.3`):** This historical section used manual helper `_ncbi_j02_claims()`, which fabricated uniform `"NCBI-GRCh38.p13-rnaseq_counts"` `complete=True` claims across all J-02 components. That prior conclusion is **withdrawn** under Owner-approved `AMEND-V1-J02-0.3`. Historical run directories (`sc1_*`, `sc2_*`, `sc3_*`) remain preserved verbatim for auditability; authoritative Package 2 validation results appear in Section 5 below.

### Scenario 1A — Compatible Cross-Study Integration with Documented Caveat (`SP-T` TPM)
- **Studies:** `GSE207202` (human NSCLC H1975, 12 samples) + `GSE259344` (human NSCLC H2009, 9 samples, paired with Decision Artifact `REAL-VAL-DEC-259344` mapping `"Non Small Cell Lung Cancer"` → `"lung"` and documenting the H2009 vs H1975 cell-line nuance).
- **Compatibility State:** **`compatible_with_warnings`** (`J-01`: `T = conditional` [N-03 many-to-one], `Q = conditional` [tissue-evidence nuance], `J = suitable`).
- **Execution & Validation (`mode="integrate"`, `space="SP-T"`, `offset_c_T=1.0`):**
  - Integrated Group `G1`: **26,896 shared canonical Ensembl genes × 21 samples** (with `24,739` unmapped/ambiguous/Step-4 Entrez IDs cleanly excluded and logged, zero silent zero-fill).
  - Integrated matrix SHA-256: `e327b09be94711c0cdf590be781fb4a7f92948a9d3d1169b427d1265b769766a`.
  - **V-01 Validation:** `validation_passed: true` (`recompute_from_sources` exact bit match against original `.tsv.gz` files).
  - **`verify_run`:** `passed: true`.
  - **Excel Export (`export_xlsx` + `verify_xlsx`):** `passed: true`, **8 sheets** (`Summary`, `Integrated_Matrix`, `Sample_Metadata`, `Dataset_Manifest`, `Compatibility`, `Warnings`, `Transformations`, `Validation`), `6,153,291` bytes, SHA-256 `8ffe7ec1a845c0d7288a8859cbd3c52f673d6b6ab25ec1d27d35c4ce2b9025f3`.
  - **ZIP Bundle (`export_bundle` + `verify_bundle`):** `passed: true`, SHA-256 `1e38b24078aaf4ec16ea0ff7e6c19babb87453936d1fdeed47c3af74d9555b26`.

### Scenario 1B — Compatible Cross-Study Integration on Raw Counts (`SP-C` Exact `int64`)
- **Studies:** `GSE207202` + `GSE259344` (`raw_counts_GRCh38.p13_NCBI.tsv.gz`, declared `counts`, `R1`).
- **Compatibility State:** **`compatible_with_warnings`** (`SP-C`, zero scaling, zero rounding, zero log transformation, zero batch correction).
- **Integrated Group `G1`:** **26,896 shared genes × 21 samples**, matrix SHA-256 `5945b8094d941d356f64af1f15dfc6e020f561700e8ff053ec85dce6e4071437`, **`V-01` `validation_passed: true`**, **`verify_run` `passed: true`**, **`verify_xlsx` `passed: true`** (8 sheets, SHA-256 `fe78e7d5f4cbfbee6e46151cbb25bb26b15aa5ae911a58d45b4660cb013d78ca`).

### Scenario 2 — Missing / Unverified Methodological Evidence (`requires_manual_review`)
- **Studies:** `GSE207202` vs `GSE259344_UNVERIFIED` (omitted `quantification_approach` verification claim).
- **Compatibility State:** **`requires_manual_review`** (`exit_code: 0` in `assess` mode, `planned_groups: []`, emitted **3 ranked unlock questions** explaining what fact is needed before automatic integration).

### Scenario 3 — Genuine Disjoint Tissue Incompatibility (`incompatible`)
- **Studies:** `GSE207202` (`lung`) vs `GSE243175` (`blood` healthy donor PBMC/macrophage).
- **Compatibility State:** **`incompatible`** (`exit_code: 3` [`EXIT_NO_GROUP`] in `integrate` mode, `M-03.common_tissue` `BLOCKED`, `groups: []`, `primary_group: null`, zero integrated matrix produced).

---

## 3. Real-World Engineering & Scientific Findings Observed

1. **Performance bottleneck exposed by 39k-gene matrices & resolved:** Running `26,906` mapped genes in `build_group` exposed an $O(G^2)$ Python allocation hotspot where `runs[s].genes` (`@property`) rebuilt a 26,906-element `set` on every gene while constructing `presence_table.tsv` (`>4 min` timeout). Caching `study_genes = {s: runs[s].genes for s in studies}` in [`src/bionexus/engine/integrate.py`](src/bionexus/engine/integrate.py) reduced the entire multi-scenario 39k-gene run (including `V-01` and two full 8-sheet `.xlsx` exports) to **28 seconds** with identical scientific output.
2. **Entrez-to-Ensembl cross-reference realities (`N-02`/`N-03`):** Real NCBI `Human.GRCh38.p13.annot.tsv.gz` rows contain pseudogenes/LOC records without `EnsemblGeneID` or with multi-mapped GeneIDs; BioNexus deterministically excluded `24,739` non-unique/unmapped source rows across `GSE207202` + `GSE259344` and integrated the `26,896` uniquely resolved Ensembl genes without silent guessing.
3. **Real-world batch & model nuance boundaries:** While `GSE207202` and `GSE259344` integrated cleanly as compatible NSCLC datasets with an explicit `J-01` tissue-evidence limitation (`H1975` vs `H2009`), automatic batch correction (`B-01`–`B-04`) remained disabled as required by V1 governance (`OD-1` / `OD-4`), and uncorrected primary matrices were returned with transparent `J-03` limitations.

---

## 4. Independent Final QA Audit (`GSE207202 + GSE259344`)

- **Raw Source Integrity & Sample Mapping:** Verified exact SHA-256 digests across all 9 downloaded GEO FTP files under `data/real_validation/raw/` and verified all `21` sample ledger entries (`12` `GSE207202`: 3 `WT` + 9 `knockdown`; `9` `GSE259344`: 3 `WT` + 6 `knockdown`; balanced design -> `M-07 = none`).
- **Quantification & Matrix Content Checks:** Verified `SP-T` `26,896 × 21` integrated matrix (`[0.0, 13.20212382383046]`) and `SP-C` `26,896 × 21` raw-count matrix (`max = 368,706`), plus `7` structured `J-03` limitations (`2 × L1` `N-02`, `L3` `M-05 not_assessed`, `L4` `T-02` Zhao et al. TPM scale-only warning, `L5` `M-03` H1975 vs H2009 cell-line nuance, `L6` `B-03/B-04` uncorrected batch, `L6` `J-03` pending validation).
- **Computational Correctness vs. Biological Interpretation:** Computationally, deterministic mapping, balanced-design `M-07=none` detection, `V-01` source verification, `SP-T`/`SP-C` matrix generation, and clean-directory bit-for-bit reproduction (`e327b09be94711c0cdf590be781fb4a7f92948a9d3d1169b427d1265b769766a`) passed cleanly; biologically, `T=conditional` (`N-03` many-to-one), `Q=conditional` (`GSE259344` cell-line/tissue nuance), and `J=suitable` (validates gate & balanced study-condition orthogonality while keeping `B-03/B-04` disabled) explicitly warn downstream analysts not to over-interpret uncorrected cross-cell-line differences without downstream batch modeling.
- **Excel Workbook Verification:** Independently audited `sc1_spt_workbook.xlsx` (`8` sheets), `sc1_spc_workbook.xlsx` (`8` sheets), and freshly exported `assess`-mode `sc2_review_assess` (`7` sheets, omitting `Integrated_Matrix`, `B-03` marked `DISABLED / NOT PERFORMED`, frozen panes on every sheet) via `verify_xlsx` and `openpyxl`, alongside the `exclusions.tsv` `item` column bug fix in [`src/bionexus/engine/xlsx_export.py`](src/bionexus/engine/xlsx_export.py).

---

## 5. Package 2 Versioned Real-Data Re-Evaluation (`AMEND-V1-J02-0.3`)

**Command:** `python scripts/run_real_data_validation.py --v2`  
**Artifact:** `data/real_validation/validation_results_v2_j02v03.json`  
**Discovery Engine:** `src/bionexus/engine/discovery/` (`discover_study_evidence`, `detect_cross_study_triggers`, `build_additional_info_requests`, `resolve_pinned_reference`; zero `_ncbi_j02_claims()`)  
**Existing Raw File Immutability:** `raw_existing_files_preserved: true`  
**CAPTCHA-Gated URL Policy:** `https://www.ncbi.nlm.nih.gov/geo/info/rnaseq_counts.html` recorded as `unavailable_source_blocked` (`reCAPTCHA gate (never bypassed)`); general NCBI methodology referenced strictly at non-CAPTCHA `https://github.com/ncbi/rnaseq_gene_counts` (`documentation_gap` provenance preserved, never elevated to `source_verified`).

### 5.1 Newly Retrieved Official NCBI SRA Evidence (Cached Immutably Under `data/real_validation/raw/`)

| Accession | File | Bytes | SHA-256 | Verified Empirical Finding |
|---|---|---:|---|---|
| `PRJNA854150` (`GSE207202`) | `PRJNA854150_sra_efetch.xml` | `114,161` | `74fd300f141ea0d299c4d6cc881f27bc5d1a0bdd2d717207be773a163e482fd2` | `<RUN><Statistics nreads="1"><Read average="50"/>` -> **`1 x 50 bp (SINGLE; SRA Run Statistics)`**; `BGISEQ-500` \| `cDNA`; `12/12` GSM→SRX→SRR (`12/12` matrix) |
| `PRJNA1081290` (`GSE259344`) | `PRJNA1081290_sra_efetch.xml` | `90,293` | `4ce2742137ad832716f78d736c372c37a404c5e7394271d1d5a5d361c56476da` | `<RUN><Statistics nreads="2"><Read average="150"/> × 2` -> **`2 x 150 bp (PAIRED; SRA Run Statistics)`**; `Illumina NovaSeq 6000` \| `cDNA`; `9/9` GSM→SRX→SRR (`9/9` matrix) |
| `PRJNA1016482` (`GSE243175`) | `GSE243175_PRJNA1016482_sra_runinfo.csv` | `4,704` | `b727c4ca5af82f070286564bb3e58203ffcf82a35bb163924fa7e482e2e4b99a` | `8/8` GSM→SRX→SRR runs (`PAIRED`) vs. **`7/8` quantified matrix coverage** (`GSM7780247` / `SRX21773771` / `SRR26057549` = `unverified_upstream_exclusion`) |
| `PRJNA1016482` (`GSE243175`) | `PRJNA1016482_sra_efetch.xml` | `79,202` | `e1eea9432014ee8e0c88a108d731288ff35f2a390f122e48e4f8eb941a726f23` | `25 + 50 bp (PAIRED; SRA Run Statistics)` |

**Author-Pipeline Quarantine:** All three NCBI `*_GRCh38.p13_NCBI.tsv.gz` matrices retain `matrix_provenance_status: "ncbi_geo_rnaseq_counts_reprocessed"` and `author_pipeline_quarantined: true` — author `!Sample_data_processing` text (`Bowtie2/HISAT`, `Cutadapt`, `STAR v2.7.10b`) is never attributed to the NCBI-reprocessed matrices.

### 5.2 Versioned Execution Runs (`data/real_validation/runs/v2_j02v03_*`)

1. **Run A — Un-adjudicated Automated Discovery (`v2_j02v03_unadjudicated_assess`, `SP-T`, `assess`):**
   - **Pair State:** `GSE207202|GSE259344` = **`requires_manual_review`** (`exit_code: 0`, `verify_run_passed: true`, `planned_groups: []`, `questions: 3`).
   - **Additional Dataset Information Surfacing:** Surfaces only 3 focused items (`GSE207202:representation_confirm`, `GSE259344:representation_confirm`, `pair:layout_length_adjudication` citing verified `1 x 50 bp SINGLE` vs `2 x 150 bp PAIRED`).
   - Undocumented NCBI reprocessing components (`quantification_approach`, `source_annotation`, `read_fragment_assignment_method`, `ambiguous_multimapping_handling`, `strandedness`, `quantifier_software_identity_version`, `relevant_software_settings`) emit `LIMITATION` (`documentation_gap`, never `PASS`).
2. **Run B — Purpose-Adjudicated Partial Integration (`v2_j02v03_partial_spt_integrate`, `SP-T`, `integrate`):**
   - **Studies Submitted:** `GSE207202` (lung `H1975`) + `GSE259344` (lung `H2009`) + `GSE243175` (blood macrophage/PBMC), with user-confirmed `TPM` scale and explicit bounded purpose adjudication for `1 x 50 SINGLE` vs `2 x 150 PAIRED`.
   - **Pair States (Real Partial Integration):**
     - `GSE207202|GSE259344`: **`compatible_with_warnings`**
     - `GSE207202|GSE243175`: **`incompatible`**
     - `GSE243175|GSE259344`: **`incompatible`**
   - **Integrated Group `G1` (`GSE207202 + GSE259344`, `GSE243175` cleanly excluded):** **`26,896 shared genes × 21 samples`**, `V-01` `validation_passed: true`, `verify_run_passed: true`, matrix SHA-256 `e327b09be94711c0cdf590be781fb4a7f92948a9d3d1169b427d1265b769766a`, **dual-run deterministic: `true`**.
   - **J-01 / J-03 Separation:** `T=conditional` (`N-03`), `Q=conditional` (`evidence_completeness: "partial"`, `j02_limitation_count: 1` strictly from the verified `1 x 50 bp SINGLE` vs `2 x 150 bp PAIRED` bounded purpose-limiting adjudication; `BGISEQ-500 | cDNA` vs `Illumina NovaSeq 6000 | cDNA` retained as non-blocking `J-03 L4` with `plausible_quantitative_impact: false`, alongside `7` unavailable provenance components; `M-03.biological_model` `L5` H1975 vs H2009 & `J-01/J-03 L6` non-biological-equivalence warnings preserved), `J=suitable`.
   - **Verified Exports:** `xlsx_verified: true` (SHA-256 `ee0a961cb0185c98d02397d73544749c1252fe2ca1bcba3b9884e23c76d92f34`), `bundle_verified: true` (SHA-256 `52783c4068ee05c84c8519dba948492667a4715a0656d2d29885a02728d226c2`).
3. **Run C — Purpose-Adjudicated Exact Raw Counts (`v2_j02v03_spc_integrate`, `SP-C`, `integrate`):**
   - **Integrated Group `G1` (`GSE207202 + GSE259344`):** **`26,896 shared genes × 21 samples`** (uncorrected `int64`), `V-01` `validation_passed: true`, `verify_run_passed: true`, matrix SHA-256 `5945b8094d941d356f64af1f15dfc6e020f561700e8ff053ec85dce6e4071437`, **dual-run deterministic: `true`**, `xlsx_verified: true` (SHA-256 `1d2b55452faba9f34bf69d27553283433a4e93d6f294acb7df8b9c8b4c9c239e`), `bundle_verified: true` (SHA-256 `8e157eb8d520336befa06d4653e2d370a22dc847f4ce323f522489793cdf497e`).
