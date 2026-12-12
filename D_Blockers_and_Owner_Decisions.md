# Deliverable D — OD closure and Owner decisions

Nothing here reopens D-01..D-06, Q1 or Q2's direction. Nothing here authorizes implementation.

## D-A. Final OD closure table

| OD | Final status | Final Owner decision | Reflected in | External Owner input still required |
|---|---|---|---|---|
| OD-01 | **NOT APPROVED** | Explicit implementation authorization and final CR-M15-01/02 implementation approval are still required separately. | A §0, B "Start condition" (prompt refuses to start without it), this table | **Yes** — explicit approval |
| OD-02 | **PROVISIONAL** | Branch `m15/intake-hardening` from `63df4c0` is proposed only. Work happens in an isolated clone, never the Owner's working directory. | A §8, B §1 (P0) and §8 | **Yes** — confirm branch name and push policy |
| OD-03 | Resolved by OD-04 §2.6 instruction | New manifest `tests/integration/expected_outcomes_m15.json`; sidecar `tests/integration/expected_outcomes_m15.sha256`; frozen manifest and sidecar stay in `tests/integration/fixtures/` unchanged. Q3/AC4/AC9 untouched. | A §2 (X-03), B D-06, `DOCFIX_M15-D06_manifest_sidecar.diff` | No (Owner applies the Architecture diff) |
| OD-04 | **APPROVED** | P0: `BIONEXUS_RECORD.md` only. M1.5-7: `BIONEXUS_RECORD.md`, new `docs/M1.5_FINAL_REPORT.md`, report files under `docs/m15_test_reports/`. No edits to plan, roadmap, rule cards, existing prompts or other docs; Architecture only as `.diff` files for the Owner. | A §4 and §8, B §3, §4 (P0, M1.5-7), §8 | No |
| OD-05 | **APPROVED** | Human-only pattern `^ENSG\d{11}(\.\d+)?$`; whole axis must match; CLI passes it only then; no symbols, no other species. | A §5 (M1.5-6), B OD-05 bullet and M1.5-6 flow, C R-C4 | No |
| OD-06 | **APPROVED** | Decision Artifact is the only mechanism for mapping, projection and override; no inline flags; fail closed. | A §5, B OD-06 bullet, M1.5-2/3/4/5/6, C R-C5 | No |
| OD-07 | **APPROVED** | Per-milestone gates: implement → test → commit → independent review by Claude → wait → resolve blocking findings → present to Owner → wait for explicit Owner acceptance. M1.5-7 is closure only. | B §0 (exact sequence) | No (the Owner relays reviews and gives `OWNER ACCEPTS M1.5-n`) |
| OD-08 | **APPROVED** | Square stays NEED_FACT even if content signals agree; only a validated Decision Artifact override resolves it; frozen F10/F12/F24/F31 unchanged. | A §5 (M1.5-4), B M1.5-4 table row 2, C R-O5 | No |
| OD-09 | **APPROVED WITH CONTRACT** | Schema 1.0; declared study passed explicitly to `verify_decisions`; hash bound to original compressed bytes; timestamp RFC 3339 UTC `Z`; root/nested ID namespace; fail closed; Stage-0 distinguishes scientific outputs (never) from diagnostics (allowed). | A §5 (M1.5-2, M1.5-6), B M1.5-2, C R-D1…R-D6, R-C1, R-C2 | No. The timestamp and ID formats are my concrete choices inside the contract, listed in D-C for visibility |
| OD-10 | **APPROVED WITH TRACEABILITY** | F32–F48 may be retained, merged or reduced; every requirement needs an explicit test; mapping table required. | C Part 3 | No |

## D-B. Classification

**Owner-approved decisions:** D-01..D-06, Q1, Q2 (direction), CR-M15-01/02 (in principle), OD-04..OD-10 (above).

**Technical corrections completed in this closure (documents and package only):**
- B rewritten to the OD-07 gate sequence; M1.5-7 closure only; OD-04/05/06/08/09/10 incorporated; isolated-clone P0.
- `test_rule_versions.py` rewritten: per-fixture required/forbidden record identity checks, duplicate-record check, provenance-step coverage derived from output files, manifest option forwarding with unknown-key rejection, M1.5 manifest listed when present (flag `M15_MANIFEST_REQUIRED` flips to True in M1.5-6), aliased import/constructor/`add_step` detection, bare-reference and `getattr` detection, `dataclasses.replace` handled as its own mechanism and pinned to the single approved G-04 re-stamp, positional and `**` guards, 19 parametrized negative scanner tests plus positive controls at that time (extended later, see D-F), and no dependence on a literal `decision_basis` string (the single-column path is identified by a passing G-02.parse record scoped to the single-column file).
- Architecture diffs: `CR-M15-02_architecture_v3.diff` updated for the new test contract; `DOCFIX_M15-3_wiring.diff` regenerated because the earlier version did not apply to the CRLF Architecture file; new `DOCFIX_M15-D06_manifest_sidecar.diff`. They are a chain and must be applied in this order: `CR-M15-02_architecture_v3.diff`, `DOCFIX_M15-3_wiring.diff`, `DOCFIX_M15-D06_manifest_sidecar.diff`.
- F10 evidence-count conflict resolved (see D-D).
- Unchanged by decision of this closure: `cli_CR-M15-02.diff`, `fileio_CR-M15-02.diff`, `CR-M15-01_test_rules.diff`, `rule_versions.py`.

**Facts verified from supplied evidence (static reading only):** the F10 fixture files and manifest entry; `orientation.py` and `cli.py` evidence path; all 72 required records in the frozen manifest carry `check_id`; the frozen manifest keys; every `AssessmentRecord(` construction in `src/` uses `rule_id=` and `rule_version=` keywords; the scratch-copy application of the three Architecture diffs in order reproduces the intended document byte for byte (using `patch` on a scratch copy; the reference file is unchanged); `test_rule_versions.py` parses (syntax only).

**Facts that remain unverified:** that `test_rule_versions.py` passes (superseded: executed later in a scratch copy only, see D-F); that the duplicate-record check never fires on a legitimate baseline run (superseded: zero duplicates over F01–F31 under the v2.1 identity rule, measured in a scratch copy, see D-F); that the repo diffs still apply (`git apply --check` passed in the earlier step on the clean baseline; no Git operation was run in this closure); owner-reported baseline counts (636/3, 96/3); A5/A6 matrix-side headers; Windows/Linux hash equality.

**Deferred:** Q3 (AC4/AC9 definitions and AC9 scan scope), the three tracked scripts with unseen-set strings, T1.9 (NO-GO until the Owner supplies A5/A6 profiles, A3/A5/A6 declarations and `.u_denylist`), C1–C4, M-05/M-06 semantics.

## D-C. Items for Owner visibility (my concrete choices inside approved contracts)
1. Timestamp `approved_at`: `YYYY-MM-DDTHH:MM:SSZ` only; no clock comparison.
2. Nested decision IDs are `<root id>.<local>`; root ID charset `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`.
3. Invalid decisions give BLOCKED `G-04.decision_artifact` (state incompatible, as other Stage-0 failures do); an alternative (NEED_FACT) was not chosen because OD-09 requires fail-closed Stage-0 behavior.
4. Library functions take typed verified objects (`VerifiedOrientationOverride`, `VerifiedProjection`) so ad hoc values cannot bypass the artifact; `match_samples(mapping=)` keeps its existing signature (it has existing tests) and is fed only from a verified mapping by `run_intake`.
5. `forbidden_records` is a new optional manifest key (the frozen manifest has `forbidden_rule_ids` only); required-record identity is (`rule_id`, `check_id`, `outcome`).
6. The old DOCFIX diff failed on CRLF; the corrected chain is in the package.

## D-D. F10 evidence count (resolved from evidence, outcome unchanged)
Inspected: `F10_transposed_autofix/matrix.tsv` (header `sample G1 G2 G3 G4`, rows S1 and S2: 2×4), `metadata.tsv` (IDs S1, S2; id column `sample_id`), the frozen manifest entry (`expected_state: compatible`; required `G-03.orientation` = `resolved`; `expect_transposed: true`), `orientation.py`, `cli.py`.
- Independent content signals available: **one** — metadata sample-ID overlap (rows match, columns do not → votes transpose). The gene-label signal is **unavailable**: `cli.py` passes no patterns at baseline, and under OD-05 the labels `G1…G4` do not match `^ENSG\d{11}(\.\d+)?$`.
- Shape (2 rows < 4 columns) votes transpose. Shape is not a content signal.
- Agreement: metadata overlap and shape agree; no conflict.
- Outcome: RESOLVED (transposed), no limitation, state compatible — by Q1 (one content signal agreeing with shape). The earlier phrases "two-signal" (Architecture M1.5-4) and my earlier "two content-style agreement" referred to metadata + shape; they did not mean two content signals. The corrected statement is in A and B. The frozen expectation is unchanged.

## D-E. Remaining Owner input only
1. **OD-01** explicit implementation authorization and final CR approval (still NOT APPROVED).
2. **OD-02** confirm or change the work-branch name, the isolated-clone location and the push policy.
3. Apply the three Architecture diffs in order to the external Architecture document (or decline).
4. Be the relay for the OD-07 gates (Claude's independent reviews and your `OWNER ACCEPTS M1.5-n` messages).
5. Decide whether and when the B1–B6 v2.1 diff is applied to the package's `test_rule_versions.py` and how the execution prompt (B) refers to it (see D-F item 7).

## D-F. Finalization update (2026-11-29): B1–B6 proposal v2.1

Documentation only. No Owner decision is changed and no scope is added.

1. **Adopted:** `test_rule_versions_B1-B6.proposed.v2.1.diff` replaces `v2` (v2.1 differs only in the sidecar rule: exactly 64 lowercase hex characters, optionally one LF or one CRLF; no other whitespace or extra line). The package contains v2.1 and `PROPOSAL_B1_B6_contract_wording.v2.md` (unchanged); v1 and v2 are not in it.
2. **Owner decisions reflected:** B1 duplicate identity = all fields except `rule_version`, optional scope-based uniqueness excluded; B2 malformed-sidecar and invalid-JSON-manifest tests, frozen manifest and sidecar unchanged and not re-tested; B6 exactly one `G-04` step with operation `decision_artifact_verification` when a Decision Artifact is supplied (also on Stage-0 failure), `decisions_applied` in `evidence`, diagnostics only, no scientific output files, no step without a decision file.
3. **Reported results (scratch copy only):** 155 passed (`test_rule_versions.py` + `test_rules.py`); full suite 780 passed, 2 skipped, 1 failed. The one failure, `tests/unit/test_provenance.py::test_make_read_only_keeps_content_and_blocks_write`, also fails on the clean baseline (root user in the scratch environment). Baseline and modified results were obtained separately; the Owner's repository was not used.
4. **Not applied to the repository.** The package `test_rule_versions.py` is unchanged (`ddef4e30…8fb66`).
5. **OD-01 NOT APPROVED. M1.5 not started.**
6. **Package checksums** (`SHA256SUMS.txt`, verified after extraction of the ZIP into a clean temporary directory, 12 of 12 OK; ZIP SHA-256 `aa1f9608fe8721cf9a3561d98ccd544e240fbdbd7cb9f091884ffdab5a85ff44`):

| File | SHA-256 |
|---|---|
| `BIONEXUS_RECORD_architect_draft_S10-17.md` | `82b50727aba37afb7c2d91b4d056b6bf0b0917a6a4878d7f78e65d8b62720cef` |
| `CR-M15-01_test_rules.diff` | `d22c87d805599fc014308f7262800348be33bc29fed55195c9e3545c2a923fbd` |
| `CR-M15-02_architecture_v3.diff` | `474d7cecc7bf7148e6dffcc4a6478adcaac1b8d13d429343ad836e41e3af1421` |
| `DOCFIX_M15-3_wiring.diff` | `de49c4a8bd6db5835017cbddad136e38d2fd9d88be790fe1d3373e846b8890a8` |
| `DOCFIX_M15-D06_manifest_sidecar.diff` | `352f92e3a41c0705f8467fd1d634e1e9dfa58b466a39dd341fff6758da98e582` |
| `M1.5_Architecture_reference.md` | `be77ea3ca8120987b1c6155e8c4972a3ebfb89655f4aae86c21cf3a0a6a719ac` |
| `PROPOSAL_B1_B6_contract_wording.v2.md` | `a3388c359095188b59504f99667fc3d86f719b916465baf5da594c1a5fec4b22` |
| `cli_CR-M15-02.diff` | `82cdc5ed07b9378744bd18fbb040c4ed13aa8b5f8c3767f103e33c277134dd09` |
| `fileio_CR-M15-02.diff` | `8de040b2290a4e705db2840ff52f54d6761faa88e200c18e303d028f4e27f1e7` |
| `rule_versions.py` | `26a0d26054953c198b451d11ecc79b3e9b7c09d1726c8a88b4cced4dd437e996` |
| `test_rule_versions.py` | `ddef4e3061693f2f5bcba85bbcc5cefddb77e498d72e03629c52791d22a8fb66` |
| `test_rule_versions_B1-B6.proposed.v2.1.diff` | `fc7e5c296520d3ba3290d861c93bb1123b1c61c2dc3903ac14150c35f3946c5f` |

7. **Open for the Owner (listed in D-E):** whether and when the v2.1 diff is applied to the package's `test_rule_versions.py`, and how the execution prompt (B) should refer to the proposal; see the discrepancies reported with this update (B and C were not edited).
