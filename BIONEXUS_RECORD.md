# BioNexus V1 — Working Record (decisions, issues, changes, validation)

Maintained by the lead architect. Every entry cites its source. Status words: Decided / Open / Proposed-gated / Done.

**T1.8 status: ACCEPTED AS-IS.** Claude's final independent review disposition is ACCEPT AS-IS. The owner subsequently verified the fixture manifest, integration tests, coverage report and full test suite locally on Windows. T1.8 implementation and integration-test artifacts were committed locally as `f7d43e5` on 2026-11-26. The commit has not yet been pushed.

## 1. Accepted decisions

| ID | Decision | Source | Date |
|---|---|---|---|
| AD-01 | Consolidated plan and rule cards are the approved working baseline for V1 | Owner message 2026-11-21 02:12 | 2026-11-21 |
| AD-02 | Plan section 8 decisions accepted as written (DR-01..DR-09 decided by architect; DR-10 spec amendments, DR-11 register v1.0 approved in principle by the baseline approval) | Same message ("I agree with the proposed direction and decisions") | 2026-11-21 |
| AD-03 | GATED and CONDITIONAL rules stay proposed and disabled until their validation passes | Same message | 2026-11-21 |
| AD-04 | `PREPROCESSING_DECISION_MAP.md` exists; not relied on, including for Nemotron tasks | Owner clarification | 2026-11-21 |
| AD-05 | Changes only from a documented finding, test result or verified requirement | Owner message | 2026-11-21 |

Note on AD-02: the owner approved "the plan" and "the proposed direction and decisions". I read this as OD-1 and OD-2 answered. The spec text itself (`AGENT_INSTRUCTIONS.md`) is not edited yet; OD-1 amendments are recorded as approved wording and will be applied to the spec only when the owner explicitly confirms the file edit. This remains tracked as I-03.

## 2. Open issues

| ID | Issue | Blocks | Owner/next step |
|---|---|---|---|
| I-01 | Accession in both the Stage 1 plan and the locked U list (OD-3) | M5 | Owner |
| I-02 | Supervisor review of T-* and B-* (OD-4) | M4 freeze | Owner |
| I-03 | Apply OD-1 wording to `AGENT_INSTRUCTIONS.md`; the approved wording has not yet been applied to the file because explicit authorization for that file edit is still required | M1 spec parity only | Obtain explicit owner authorization before editing the file |
| I-04 | Authorize Skills Pack and test-wording revision (OD-5) | M2 | Owner |
| I-05 | Nemotron N2 and N1 have not yet been run (briefs ready: `NEMOTRON_N2_PASTE.md`, `NEMOTRON_N1_PASTE.md`) | M1 exit | Owner pastes; architect reviews |
| I-06 | Set B definition: pre-registered criteria not yet written | M5 | Architect, before any candidate is opened |
| I-07 | A3 read layout conflict (C-12 in master knowledge) | none for M1 | Note only |
| I-09 | Status: Open. Specification gap, not shown to be a conflict: the exact disposition of identical duplicate sample columns in derived outputs, and the stage at which it is handled, are not sufficiently specified. The sources use different wording that may or may not describe the same behavior: "record and keep one with note" (`BIONEXUS_V1_RULE_CARDS.md` L24, M-04); "R (flagged, original kept)" (`BIONEXUS_V1_SCIENTIFIC_TECHNICAL_DESIGN_V4.md` §4.1, L113); "Identical dup collapsed" with output "Duplicate record" (`BIONEXUS_V1_IMPLEMENTATION_ROADMAP.md` L57); "identical duplicates recorded with a note" (`ANTIGRAVITY_M1_PROMPTS.md` T1.7, L121). `BIONEXUS_V1_CONSOLIDATED_PLAN.md` L152 says only "Exact duplicate samples and genes detected" and L338 says M1 has "No transformation, no gene mapping, no compatibility state, no batch." `AGENT_INSTRUCTIONS.md` §20: "Do not silently delete duplicates." Not stated: whether derived outputs keep all identical copies or one, and in which stage. Raw inputs stay unchanged either way (`BIONEXUS_V1_CONSOLIDATED_PLAN.md` L349, AC2: "Originals byte-identical before and after every run"). | Owner to set | Owner clarification |
| I-10 | Status: Open. Specification gap: handling of duplicate gene rows. `BIONEXUS_V1_RULE_CARDS.md` L24 (M-04) names sample IDs/columns only. `BIONEXUS_V1_SCIENTIFIC_TECHNICAL_DESIGN_V4.md` §4.1, L113 covers "Exact duplicate rows or samples". `BIONEXUS_V1_CONSOLIDATED_PLAN.md` L109 (P-13, output "Derived matrix") says "Exact duplicates collapsed with record; many-to-one aggregation by space (N-03)", and L164 lists N-03 as "ACCEPT-GATED (revised)"; L338 says M1 has "No transformation". `BIONEXUS_V1_IMPLEMENTATION_ROADMAP.md` L57 says "Exact duplicate samples/genes". Not stated: whether and when exact duplicate gene rows are removed from a derived matrix, and whether that step belongs to M1 or to the later gated preprocessing stage. | Owner to set | Owner clarification |

## 3. Resolved issues

| ID | Resolution | Evidence | Date |
|---|---|---|---|
| I-08 | Resolved. The roadmap, workflow chart and Antigravity prompts were delivered, and the owner repo handoff took place. M1 implementation subsequently started; the earlier status "awaiting owner repo handoff / M1 start" is no longer current. | Delivered M0 artifacts; owner-provided repository at `D:\BioNexus`; subsequent M1 implementation activity | 2026-11-24 |
| I-11 | Resolved for T1.7. The duplicate comparison policy is implemented against parsed cell values rather than source-file byte identity. The accepted implementation defines the comparison behavior in `src/bionexus/duplicates.py`; source-file integrity remains a separate concern under AC2. | T1.7 duplicate implementation, commit `41d1ca3`; owner-approved I-11 correction and focused tests | 2026-11-24 |
| I-12 | Resolved and implemented under M-01. Metadata duplicate detection is handled by the dedicated `find_metadata_duplicates(metadata, id_column, scope="matrix")` helper, not by extending M-04 `find_duplicates()`. All metadata rows are retained. Repeated metadata IDs produce NEED_FACT records whether the corresponding rows are identical or conflicting; evidence distinguishes the two cases and identifies differing fields and values. The ID-column validation and blank-ID findings are reported separately under `M-01.metadata_id_column`. | Owner-approved I-12 decisions; implementation commit `45dedd8`; 107 focused metadata tests passed locally | 2026-11-24 |

## 4. Changes

| Date | File | Change | Reason |
|---|---|---|---|
| 2026-11-21 | BIONEXUS_V1_IMPLEMENTATION_ROADMAP.md, ANTIGRAVITY_M1_PROMPTS.md, BIONEXUS_V1_WORKFLOW.png, NEMOTRON_N1_PASTE.md, NEMOTRON_N2_PASTE.md | New files per owner request; no existing file modified | Owner message 2026-11-21 04:21 |
| 2026-11-21 | BIONEXUS_V1_CONSOLIDATED_PLAN.md | Source-check statement corrected; status line set to approved baseline | Owner correction, approval |
| 2026-11-22 | src/bionexus/fileio.py, tests/unit/test_fileio.py | T1.3b (commit 2417c68, branch fix/t1-3b-t1-5b): a delimiter candidate that fails on quoting while another candidate is plausible only by reading a quote as literal text now gives not_assessable instead of a silent guess (D-T1.3-1); added `first_column_as_index` (first column as row labels; exact strings, duplicates preserved, input not mutated). +11 tests | Resolves D-T1.3-1. Adds the `first_column_as_index` helper; its integration into the parse-to-orientation data flow remains for T1.8. Owner authorization 2026-11-22 |
| 2026-11-22 | src/bionexus/representation.py, tests/unit/test_representation.py | T1.5b (commit 9e64cad, branch fix/t1-3b-t1-5b): cells (strings and Python ints) whose exact expansion exceeds 4000 digits are not_assessable (resource-safety bound, not a scientific threshold), closing a hang and a serialization failure on extreme exponents or huge integers (D-T1.5-1); R-05 annotation coverage is now reported on the non-numeric and no-values early-return paths (D-T1.5-2). +32 tests | Resolves D-T1.5-1 and D-T1.5-2. Owner authorization 2026-11-22 |
| 2026-11-24 | src/bionexus/duplicates.py, tests/unit/test_duplicates.py | T1.7 duplicate detection implementation and tests committed as `41d1ca3` | T1.7 duplicate detection implementation |
| 2026-11-24 | src/bionexus/metadata.py, tests/unit/test_metadata.py | T1.7 metadata checks (M-01, M-02, M-03), including the F1 positional-matching collision correction, committed as `033feba` | Implement approved metadata checks and prevent positional matching when normalized IDs collide |
| 2026-11-24 | src/bionexus/metadata.py, tests/unit/test_metadata.py | I-12 metadata duplicate detection committed separately as `45dedd8`; adds `find_metadata_duplicates()` and its evidence/tests without changing `find_duplicates()` or `match_samples()` | Implement the approved M-01 metadata duplicate-row behavior |
| 2026-11-26 | src/bionexus/cli.py, tests/integration/test_intake.py, tests/integration/fixtures/, scripts/coverage_report.py | T1.8 implementation and integration-test artifacts committed as `f7d43e5`; independently reviewed by Claude and accepted as-is. Owner verified the canonical manifest hash, integration suite, coverage report and full suite locally on Windows. The commit remains local and has not yet been pushed. | T1.8 implementation, approved decisions D1–D6, Claude final disposition and owner validation |

## 5. Validation results

Historical baseline: no tests or experiments had been recorded at the time of the previous record update.

| Date | Scope | Result |
|---|---|---|
| 2026-11-22 | T1.3b (2417c68) | 11 regression tests added; the focused test suite passed after the patch |
| 2026-11-22 | T1.5b (9e64cad) | 32 regression tests added; the focused test suite passed after the patch |
| 2026-11-22 | Full test suite on Windows (owner-reported) | 286 passed after both patches (focused fileio and representation tests: 135 passed) |
| 2026-11-22 | Post-commit remote verification of fix/t1-3b-t1-5b | All checks passed: two commits on top of 51d1bed (M1 T1.6), each with only its two intended files, content identical to the delivered patches, `git diff --check` clean |
| 2026-11-24 | T1.7 duplicate detection | Focused tests passed after I-11 correction (owner-confirmed); `git apply --reverse --check` confirmed the correction was applied |
| 2026-11-24 | T1.7 metadata checks and F1 correction (`033feba`) | Owner-reported local result: 70 tests passed in `tests/unit/test_metadata.py` |
| 2026-11-24 | T1.7 I-12 metadata duplicate detection (`45dedd8`) | Owner-reported local result: 107 tests passed in `tests/unit/test_metadata.py`; `git diff --check` clean |
| 2026-11-24 | T1.8 implementation report (not independently verified) | NEON/Antigravity reported 65 integration tests, 566 full-suite tests and AC8 PASS. These were agent-reported results only and were superseded by later independent review and owner validation. |
| 2026-11-24 | T1.8 independent source review | Read-only review of user-provided `cli.py`, `test_intake.py`, `provenance.py`, `fileio.py`, relevant specification excerpts and `AGENT_INSTRUCTIONS.md` §§31–32. Findings and open questions were recorded in §7. No local repository commands or tests were run by the architect. |
| 2026-11-25/26 | T1.8 Claude final independent review | Claude's final disposition: **ACCEPT AS-IS**. No confirmed T1.8 code defects remain. Approved decisions D1, D3, D6, D6a and D6b were satisfied; D6c remained declined. Provenance separation, S0 G-04 failure recording, current-run output tracking, G-01 independent checks, AC2 input preservation, AC1 frozen outcomes and AC8 coverage were reviewed. |
| 2026-11-26 | T1.8 manifest verification (owner-reported, Windows) | Canonical JSON SHA-256 matched the pinned sidecar: `24c257f3b3395f5435353057f2e74bae3cc8a712a683fbe7aa1a887155fcba0b`. F01–F31 manifest entries and F28–F31 fixtures were present. |
| 2026-11-26 | T1.8 integration suite (owner-reported, Windows) | `96 passed, 3 skipped` in 15.70s. |
| 2026-11-26 | T1.8 coverage report (owner-reported, Windows) | AC8 overall: PASS. All ACCEPT_M1 rules scheduled in M1 passed the P/N/E coverage requirement. Rules scheduled for M2–M4 remained correctly marked not_scheduled_in_M1. |
| 2026-11-26 | T1.8 full test suite (owner-reported, Windows) | `636 passed, 3 skipped` in 21.71s. |
| 2026-11-26 | T1.8 Claude scratch validation | Claude reported 97 integration passes / 2 skips as root, 111 integration-plus-provenance passes / 0 skips as non-root, and 636 full-suite passes / 2 skips / 1 failure as root. The full-suite failure was `test_make_read_only_keeps_content_and_blocks_write`, reported as root-specific. These are separate Linux scratch results, not the owner's Windows results. |

## 6. Milestone state

M0: roadmap, workflow chart and prompts delivered; owner repo handoff completed. M1 implementation is underway. N1/N2 must finish by M1 exit, not before M1 start.

2026-11-22: T1.3b (2417c68) and T1.5b (9e64cad) were committed and pushed to `fix/t1-3b-t1-5b`, then merged into `implementation/m1-intake` through PR #1.

2026-11-24: T1.7 duplicate detection implementation was committed as `41d1ca3`. The metadata checks and F1 correction were committed separately as `033feba`; I-12 metadata duplicate detection was committed separately as `45dedd8`. At that time, the local branch `implementation/m1-intake` was two commits ahead of `origin/implementation/m1-intake`. Those commits were subsequently pushed as part of the update that advanced the remote to `cad8469`. I-08, I-11 and I-12 are resolved. I-09 and I-10 remain open specification issues.

Latest owner-provided Git evidence:

- Branch: `implementation/m1-intake`.
- Latest previously pushed commit: `cad8469 docs: update BioNexus working record through T1.8 review`.
- Owner ran `git push origin implementation/m1-intake`; push output advanced the remote from `f3e4aac` to `cad8469`.
- Subsequent `git status -sb` confirmed the branch was synchronized with origin at that point.
- On 2026-11-26, the owner committed T1.8 locally as `f7d43e5 feat: add T1.8 intake runner and integration tests`.
- The T1.8 commit changed 69 files: 3940 insertions and 13 deletions.
- Subsequent owner-provided `git status -sb` showed `implementation/m1-intake` ahead of `origin/implementation/m1-intake` by 1 commit.
- No tracked modifications or staged changes were reported after the T1.8 commit.
- Untracked review artifacts, diffs, backups and the T1.8 handoff ZIP remain in the working tree. They were not included in the T1.8 commit. Preserve them.
- T1.8 has not yet been pushed.

T1.8: Claude completed the independent review and issued **ACCEPT AS-IS**. The implementation and tests satisfy the applicable approved T1.8 decisions. The owner subsequently verified the canonical fixture-manifest hash, F28–F31 fixture presence, integration suite, AC8 coverage report and full test suite locally on Windows.

The latest owner-reported validation is 96 integration tests passed, 3 skipped; AC8 PASS; and 636 full-suite tests passed, 3 skipped. Claude's Linux scratch validation is recorded separately in §5 and must not be conflated with the owner's Windows results.

T1.8 was committed locally as `f7d43e5` on 2026-11-26 and has not yet been pushed. The latest previously verified remote commit is `cad8469`; the local branch is one commit ahead of origin according to the owner's subsequent Git status. Preserve all remaining untracked review artifacts, diffs, backups and the T1.8 handoff ZIP. The committed T1.8 implementation and fixtures are tracked and must not be described as uncommitted.

## 7. T1.8 review record — preliminary observations and final dispositions

**Review boundary:** The original preliminary observations in §§7.1–7.10 were based on source code and excerpts supplied by the owner in chat. At that stage, the architect did not execute the repository, run tests, inspect unshared files, or independently reproduce runtime behavior. Those observations were submitted for Claude's review and are retained below as an audit trail. They are not the final technical disposition. Claude's final disposition and the subsequent owner validation are recorded in §§5, 6, 8 and 9.

### 7.1 Output directory containment

**Observed code:** `src/bionexus/cli.py`, `_validate_out_dir()`:

- Resolves the output path and each input path.
- Rejects only when `resolved_out == resolved_inp` or `resolved_out == resolved_inp.parent`.
- Otherwise creates the output directory with `mkdir(parents=True, exist_ok=True)`.

**Preliminary finding:** The current checks do not reject an output directory nested beneath an input-containing directory. For example, if an input is `D:\data\input\matrix.tsv`, an output directory `D:\data\input\derived` is not equal to the input file or its immediate parent and can pass the shown checks. This permits derived artifacts to be written inside an input folder, contrary to the separation principle.

**Disposition:** Claude reviewed the existing literal-equality/direct-parent containment policy. This broader nested-path policy remains deferred and is documented as a limitation, not silently broadened during T1.8. See §8.

### 7.2 Stale artifacts and reused output directories

**Observed code:**

- `_validate_out_dir()` allows an existing directory through `exist_ok=True`.
- After `parse_matrix()`, the CLI uses `parsed_matrix_path.exists()` to decide whether to add the G-02 provenance step.
- The shown code does not establish that an existing `parsed_matrix.tsv` was created by the current run.
- The pipeline writes other derived files conditionally, including `oriented_matrix.tsv`, `sample_matches.json` and `representation_evidence.json`.

**Preliminary finding:** Reusing an output directory can leave files from an earlier run. In particular, a stale `parsed_matrix.tsv` can cause a G-02 provenance step to be recorded even when the current parse did not create that file. Other stale conditional outputs may also remain visible after an early return.

**Disposition:** Resolved in the reviewed T1.8 implementation. Non-empty output directories are refused, existing empty directories are accepted, absent directories are created, and provenance tracks outputs written by the current run rather than relying solely on file existence. Regression tests cover stale-output behavior and output/provenance consistency. See §8.

### 7.3 S0 input hashing and provenance hash consistency

**Observed code:**

- S0 calculates `h = sha256_file(inp)` and stores it in `input_hashes`.
- It then calls `prov.add_input(inp)`.
- The supplied `provenance.py` implementation of `add_input()` independently calls `sha256_file(path)` again.
- During finalization, `verify_unchanged()` uses the hash stored in `input_hashes`.

**Preliminary finding:** S0 and provenance independently hash the same input instead of sharing the same captured hash. Under stable input conditions these values should match, but a file change between the two reads can make the provenance input hash differ from the hash used for the final unchanged check. This is a consistency/race concern; no runtime reproduction had been performed during the preliminary review.

**Disposition:** Deferred, non-blocking. Double hashing remains a known limitation. A clean change would require revisiting the protected provenance implementation and is not part of the accepted T1.8 scope.

### 7.4 S0 hash failure path

**Observed code:**

- On `OSError` from `sha256_file()`, the CLI appends `verify_unchanged(inp, "")`.
- The failed input is not added to `input_hashes`.
- If fewer than two input hashes are available, the pipeline finalizes without proceeding to S1.

**Preliminary finding:** The pipeline stops before parsing when either input hash is unavailable, which is consistent with treating S0 as a gate. However, passing an empty expected hash to `verify_unchanged()` is an indirect way to record the failure. Depending on whether the second read succeeds, the resulting decision basis may describe an unreadable input or a hash mismatch rather than preserving the original S0 failure explicitly.

**Disposition:** Resolved in the final T1.8 implementation. S0 hash failures produce an explicit G-04 BLOCKED record scoped to the input path (`scope=str(inp)`), without an empty expected SHA-256 value. The `s0_failed` state prevents downstream processing, including the case where the same input path is supplied twice. Claude reported regression coverage for the relevant failure cases.

### 7.5 Metadata parsing failure and downstream dependencies

**Observed code:**

- If `_parse_metadata()` returns `df=None`, the CLI continues after recording its parse records.
- It can still run orientation detection with `metadata_sample_ids=None`.
- If orientation succeeds, it can proceed to representation evidence and duplicate checks.
- Metadata-dependent M-01/M-03 work is conditionally skipped or limited.

**Preliminary finding:** This is confirmed control flow, but not yet a confirmed specification violation. Independent matrix-only checks may be intentionally allowed after metadata parsing failure. The exact dependency and continuation policy must be reconciled with the accepted T1.8 decisions, especially U3a/U3b.

**Disposition:** Claude reviewed the independent-stage behavior and the integration assertions. Relevant tests are characterization tests where authoritative U1–U6 wording is unavailable; this does not create a new specification decision. See §8 and the D5 limitation.

### 7.6 G-01 NEED_FACT independent checks

**Observed test coverage:** The initially supplied G-01 NEED_FACT integration case checked G-01, R-01 candidate evidence and final state, but did not fully assert all independent checks and their records.

**Preliminary finding:** The implementation report and limited assertions did not by themselves establish complete compliance with U3a-rep.

**Disposition:** Resolved in the reviewed T1.8 tests. The strengthened G-01 NEED_FACT test asserts the required independent checks, generated artifacts and final state, while not treating candidate representation evidence as proof of valid scope or compatibility.

### 7.7 Single-column metadata fallback and provenance

**Observed code:** `_parse_metadata()` delegates to `parse_matrix()` and uses a narrowly gated single-column fallback for the exact approved G-02 NOT_ASSESSABLE condition and decision basis. The fallback constructs a new `ParseResult`.

**Preliminary finding:** The fallback behavior appears intentionally constrained by the approved decision. However, the returned result may not preserve all change-log information from the initial `parse_matrix()` result. This needed confirmation against the expected provenance/change-log contract and the exact current code.

**Disposition:** Claude classified the remaining metadata BOM/change-log provenance limitation as deferred and non-blocking. No protected provenance implementation change was included in T1.8.

### 7.8 G-04 read-only wording

**Evidence reviewed:**

- Rule Card G-04 says: "SHA-256 on input; all outputs separate files; originals read-only."
- `AGENT_INSTRUCTIONS.md` §31 says derived artifacts must be separate and versioned, with examples separating `original/`, `derived/` and `reports/`, and says never to overwrite an original dataset.
- §32 requires provenance for every transformation, including input and output files and checksums, operation, parameters, timestamp and software/annotation versions.

**Preliminary finding:** The reviewed §31–32 text clearly requires preservation and non-overwriting, but does not explicitly require changing filesystem permissions on the original input files. Therefore, the absence of a `make_read_only()` call in the CLI was not classified as a confirmed defect based on the evidence then available.

**Disposition:** No filesystem-permission change was authorized as part of T1.8. Claude's Linux root full-suite run reported one failure in `test_make_read_only_keeps_content_and_blocks_write`; the owner's separate Windows full-suite run passed. The environment-specific results are recorded separately in §5 and do not alter the T1.8 ACCEPT AS-IS disposition.

### 7.9 AC5 and early-return paths

The absence of an oriented derived matrix on G-01 BLOCKED or G-03 NEED_FACT paths is not, by itself, an AC5 violation. AC5 value equality should be tested for derived matrices that the pipeline is expected to produce. No conclusion should be drawn that an intentionally absent output must be created merely to satisfy AC5.

**Disposition:** No additional output requirement was introduced by the T1.8 review.

### 7.10 CLI exception handling

**Observed code:** `main()` catches `ValueError` and `OSError` from `run_intake()`. Other exceptions may produce a traceback and nonzero process termination.

**Preliminary finding:** This does not automatically violate U4, which requires nonzero exit for CLI/output creation or write errors. Whether malformed metadata parsing exceptions need conversion into structured assessment records or cleaner CLI messages is a separate behavior/UX question.

**Disposition:** No confirmed T1.8 acceptance-blocking defect was identified. Arbitrary programming errors should not be converted into RuleGap records without an explicit requirement.

### 7.11 Metadata duplicate helper wording limitation (D6c)

**Decision:** D6c was explicitly declined. The protected T1.7 files `src/bionexus/metadata.py` and `tests/unit/test_metadata.py` must remain unchanged as part of T1.8.

The existing helper wording for repeated blank metadata IDs is retained. The evidence distinguishes repeated blank values through `blank:true` in the `M-01.duplicate_metadata_rows` record, together with the sibling `M-01.metadata_id_column` record identifying `blank_ids`.

Repeated blank values do not establish that the corresponding rows represent duplicate biological samples. All metadata rows remain retained.

**Disposition:** Documentation limitation only; no helper wording or protected-file amendment is authorized. Record the limitation without silently changing the T1.7 implementation.

## 8. Claude final review and disposition

Claude's independent review is complete.

**Final disposition: ACCEPT AS-IS.**

Claude reviewed the T1.8 implementation, integration tests, approved decisions, provenance behavior, output-directory policy, current-run output tracking, test coverage and scope constraints. No confirmed code or test defect remains that requires a T1.8 correction.

The review dispositions include:

1. **D1 — Required metadata ID column:** satisfied. `--metadata-id-column NAME` is required by the CLI. `run_intake()` requires the keyword-only `metadata_id_column: str` argument with no default. Non-string values raise `TypeError`.
2. **D3 — Output directory policy:** satisfied. Non-empty output directories are refused, existing empty directories are accepted, and absent directories are created. The check occurs before input hashing/parsing. No deletion or overwrite of pre-existing output contents is performed.
3. **D6 — Configured metadata ID column:** satisfied. The configured ID column is the sole ID column used for metadata duplicate validation and sample matching. The implementation does not fall back to a hard-coded `sample_id` column. Invalid ID-column structure prevents matching while independent checks continue as approved.
4. **D6a — Repeated blank IDs:** satisfied. The metadata ID-column finding and duplicate-row finding are both recorded; `blank:true` distinguishes repeated blank values. All metadata rows are retained.
5. **D6b — API argument contract:** satisfied. `metadata_id_column` is required and non-string values are rejected.
6. **D6c — Helper wording:** declined. Protected T1.7 helper and test files remain unchanged. The wording limitation is documented in §7.11.
7. **Provenance:** metadata ID validation and sample matching are represented as separate provenance steps. Validation records the metadata input and no output. Matching is recorded only when matching actually runs and its output is written. The S0 G-04 failure record uses the input path as its scope and does not use an empty expected hash.
8. **S0 duplicate input-path failure:** a defect in which the same input path supplied twice could incorrectly allow processing was identified and corrected in the final reviewed implementation. The final implementation uses explicit S0 failure state and includes regression cases.
9. **G-01 NEED_FACT:** the strengthened integration test checks independent checks, generated artifacts and final state.
10. **Current-run outputs:** provenance tracks outputs written by the current run. Regression tests cover stale output behavior and output/provenance consistency.
11. **AC1:** frozen F01–F27 expected states are preserved. The owner subsequently verified the canonical manifest hash and F28–F31 fixtures.
12. **AC2:** input preservation/hash-lock checks passed in Claude's review.
13. **AC8:** PASS.
14. **AC9:** PASS according to Claude's review; no GSE accession pattern was identified in the reviewed `src` and tests scope.
15. **Scope:** the reviewed implementation changes were limited to the authorized T1.8 implementation and test scope; protected T1.7 files were not modified.

### 8.1 Remaining limitations — non-blocking

The following limitations remain documented and are not T1.8 acceptance blockers:

- **D2:** existing literal-equality/direct-parent containment policy remains. Broader nested-path policy is deferred.
- **D4:** interim Tier A field list remains `condition`, `tissue`, `organism`.
- **D5:** authoritative U1–U6 wording remains unavailable; relevant tests are characterization tests.
- **Double hashing:** S0 and provenance continue to hash inputs independently. A clean API-level correction would require revisiting protected provenance code.
- **Metadata BOM/change-log provenance:** the limitation remains deferred; it reflects existing T1.7 behavior.
- **D6c:** helper wording limitation remains documentation-only.

### 8.2 Independent validation environment distinction

Claude's Linux scratch validation was performed using a reconstructed scratch environment and fixtures based on the handoff specification. These results are not the same run as the owner's local Windows validation.

Claude reported:

- Integration tests as root: 97 passed, 2 skipped.
- Integration plus `test_provenance.py` as non-root: 111 passed, 0 skipped.
- Full suite as root: 636 passed, 2 skipped, 1 failed. The failure was `test_make_read_only_keeps_content_and_blocks_write`, reported as root-specific.

The owner separately ran the actual local Windows working tree. The owner's results are recorded in §5. The Linux root-specific failure is retained as environment-specific validation evidence and is not represented as a Windows test failure.

**Final decision:** T1.8 is accepted as-is. No corrective implementation, test change or specification amendment is required for T1.8 closure. Any future change requires a separately documented finding, approved decision or explicit owner authorization.

The accepted T1.8 implementation was committed locally as `f7d43e5` on 2026-11-26; the commit's push remains pending.

## 9. Current acceptance and change-control status

- T1.8: **ACCEPTED AS-IS** — Claude final disposition.
- Owner validation on Windows: integration suite PASS (`96 passed, 3 skipped`); AC8 PASS; full suite PASS (`636 passed, 3 skipped`).
- Canonical fixture-manifest SHA-256: MATCH.
- F01–F31 manifest entries and F28–F31 fixtures: owner-verified present.
- NEON implementation: accepted as-is; no corrective code changes required by the final review.
- D2, D4, D5 and D6c limitations remain documented as described in §§7–8.
- T1.8 implementation commit: `f7d43e5` (2026-11-26), committed locally and not yet pushed.
- Latest previously verified remote commit: `cad8469`. Latest local commit: `f7d43e5`. The owner-reported branch status is one commit ahead of origin; this is based on the post-commit Git check.
- Preserve all remaining untracked review artifacts, diffs, backups and the T1.8 handoff ZIP. They were not included in the T1.8 commit. Do not stage, commit, push, reset, clean, stash or delete them without explicit owner instruction.
- Do not modify protected T1.1–T1.7 files as part of T1.8 closure.
- Any future change must cite its specific accepted decision, confirmed defect, test result or owner-approved requirement.

## S3 narrow Engine-to-CLI integration (2026-12-07)

**Owner-authorized scope.** Add assess and verify-run on implementation/m1-intake at 63df4c0e19865d9c3f1c76c02bb0cfc2e47484f0. Preserve target intake and protected T1.7. Source was read-only at 23f3ef8d8f335a3eb0053d3a2ea8cc5637ad7eaa. This change does not implement the separate S3 extraction or reviewer-transition workflow.

**Implementation.** Verified 171 pins against the transfer manifest and the narrow design plan before editing, and checked the chosen runtime/test import closure. Reused Engine project claim loading, J-02 adjudication, question ranking, assessment and run verification. Added the Engine package to setuptools, kept the target CLI intake implementation, and selected only assess and verify-run at registration and dispatch. Existing integrated-matrix fixture assertions run through a test-only synthetic Engine parser; product CLI tests assert integrate is unavailable. Applied only J-02 and N-03 v0.2 registry deltas and matching target registry test expectations. Authority is the source approved Rule Cards J-02 and N-03 v0.2 and Owner Addendum §§29.1–29.3 and §29.6.14. T-02 remains v0.1. G-04 remains v0.1 and deferred rules and correction gates were not activated.

**Independently verified execution.** PowerShell used the existing isolated Python interpreter below (Python 3.10.20, pandas 2.3.3, NumPy 1.26.4, pytest 9.2.0). Subsequent test runs used fresh temp directories and disabled pytest's cache and Python bytecode writes. Counts below come from this execution, not earlier agent reports.

    $py='C:\Users\ALFORS~1\AppData\Local\Temp\bionexus-t19-pytest-fb314af3b44b46df9a60194c0d33a4ed\Scripts\python.exe'
    $env:PYTHONPATH=(Join-Path (Get-Location) src)
    & $py -B -m bionexus.cli --help
    & $py -B -m bionexus.cli intake --help
    $files=Get-ChildItem tests/unit/test_engine_*.py,tests/unit/test_j02*.py,tests/unit/test_decisions.py,tests/unit/test_rule_activation_decisions.py,tests/unit/test_study_activation.py,tests/unit/test_rules.py,tests/unit/test_metadata.py,tests/unit/test_duplicates.py,tests/unit/test_fileio.py,tests/unit/test_provenance.py,tests/integration/test_intake.py | ForEach-Object FullName
    & $py -B -m pytest -p no:cacheprovider --basetemp "$scratch\focused" -q --tb=short @files
    & $py -B -m pytest -p no:cacheprovider --basetemp $diagnostic -xq --tb=short tests/unit/test_engine_project.py tests/unit/test_engine_spt.py tests/unit/test_engine_spp.py
    & $py -B -m pytest -p no:cacheprovider --basetemp $intake -q --tb=short tests/unit/test_metadata.py tests/unit/test_duplicates.py tests/unit/test_fileio.py tests/unit/test_provenance.py tests/integration/test_intake.py

- Both help checks printed the expected surfaces. Combined focused run exited 1 with 645 passed, 64 failed and 4 skipped (64.32s). Every failure was in the transferred test_decisions.py and asserted G-04 v0.2 where the target registry retains v0.1. No rule version outside scope or imported test expectation was changed to mask this conflict.
- Engine diagnostic selection exited 0 with 84 passed (12.58s). Protected intake selection without an explicit subprocess PYTHONPATH exited 1 with 401 passed and 3 skipped; its sole failure was subprocess import of bionexus. The same selection with the explicit PYTHONPATH shown above exited 0 with 402 passed and 3 skipped (20.77s).
- Packaging validation exited 0. In fresh scratch, copied only the target src tree and pyproject.toml, then ran the commands below. The installed package imported J-02 and Engine project, read the packaged J-02 v0.2 and T-02 v0.1 entries, and displayed only intake, assess and verify-run. No network access.

    & $py -B -m pip --disable-pip-version-check wheel --no-index --no-deps --no-build-isolation --wheel-dir "$scratch\wheels" "$scratch\project"
    & $py -B -m pip --disable-pip-version-check install --no-index --no-deps --target "$scratch\installed" $wheel
    $env:PYTHONPATH="$scratch\installed"
    & $py -B -c "from pathlib import Path; import bionexus, bionexus.j02, bionexus.engine.project; from bionexus import rule_versions; print(bionexus.__file__); assert 'installed' in Path(bionexus.__file__).parts; assert rule_versions.rule_version('J-02')=='0.2'; assert rule_versions.rule_version('T-02')=='0.1'"
    & $py -B -m bionexus.cli --help

**Status: IMPLEMENTED_VALIDATION_INCOMPLETE.** The full regression suite was gated on a passing focused suite and was not run. The outstanding decision is how to validate the imported G-04 v0.2 contract on a target pinned to v0.1 without changing the approved scope. No S3 acceptance is claimed. HEAD remains 63df4c0e19865d9c3f1c76c02bb0cfc2e47484f0. Four tracked implementation/test files and this record are modified; the 35 transferred source/test files are untracked. No file was staged, committed or pushed; pre-existing untracked material was preserved.

### Hash receipts

Protected files before and after validation:

- src/bionexus/metadata.py | 9f6315efa934a32f94171b5446e9ae1c12784bc4ac9ab0b6396a8407f631d7aa
- tests/unit/test_metadata.py | 5a75d557292647ccf01adedfe469993f04c283804b0b25b72dfc809d1694a118
- src/bionexus/duplicates.py | c94e7988ec52e565a7c52e5809dbc8de21335aca750bb4570ca0857a7626fdb2
- tests/unit/test_duplicates.py | 8a3f2fddc3f0e505e8ecd47a5c2ff994bd12af105d0c54b215e3fe4989e59deb

The record SHA-256 immediately before this append was 9feb0ef53739753fca463dba6b109efb2ee0d16e9b4ec1107e4d5dc45150d452. The record is the audit log and does not contain its own final digest. Implementation files below list approved source fingerprint, target before, and final target. A source fingerprint for a scoped edit is a reference, not a wholesale copy.

| File | Source preflight SHA-256 | Target before | Final SHA-256 |
|---|---|---|---|
| pyproject.toml | 7909e421f14efd96b4391851dc03dd9f64871c343ccea97fb9dff7ad14a4911d | def476ba58e5f6e75f90ce04f21e9ae9637b6c593676cf7edb2be09f08ff13fe | 7909e421f14efd96b4391851dc03dd9f64871c343ccea97fb9dff7ad14a4911d |
| src/bionexus/cli.py | d811087150045aa3734fbf4cb013073fb51901c925c4e09a5906946bef4f8d46 | d92672a2cedd55620675f0bde48f1a79acf0dc1e5289514e2b03f935b6862b2e | ab42c1f0eb00507bd0fbca2129288e79456ab78b94fb74bea0913a37a72ef6af |
| src/bionexus/compatibility.py | 35373ff216f17f4e5ec11dae6585bc960e5091cb8d2d83982f2e5157c4c645c4 | absent | 35373ff216f17f4e5ec11dae6585bc960e5091cb8d2d83982f2e5157c4c645c4 |
| src/bionexus/decisions.py | 4dc13cc6757632622510bf4d1301cbc973d40e3ac778bb73a0851c1a3efe4116 | absent | 4dc13cc6757632622510bf4d1301cbc973d40e3ac778bb73a0851c1a3efe4116 |
| src/bionexus/engine/__init__.py | 4a311596cb6fe36e90e3e81e04fcc1f38aa675cf2f36ce5c0ce0b64f6c97a176 | absent | 4a311596cb6fe36e90e3e81e04fcc1f38aa675cf2f36ce5c0ce0b64f6c97a176 |
| src/bionexus/engine/_num.py | bcd5a081abb6fc9b99ef17243aa8af706a1e56319adf68adfc48279785daee0c | absent | bcd5a081abb6fc9b99ef17243aa8af706a1e56319adf68adfc48279785daee0c |
| src/bionexus/engine/cli_commands.py | 98537556a59bb2914a69e4eaf7e4d0878eb2bd91ed729f470dbf6cbd2a960973 | absent | f0a15e117a192055f487ee003743ab6a310e5ccfe1be3648efe270538b7bac5c |
| src/bionexus/engine/compat.py | 96609e99d647eb0034c93e6cc40fbe9adaa53458eeac0d2628e88e44efc0e038 | absent | 96609e99d647eb0034c93e6cc40fbe9adaa53458eeac0d2628e88e44efc0e038 |
| src/bionexus/engine/integrate.py | 744f69f5af06b1dd53bb10ae9cf93573c17cf4de2c3a3747dc5bc18734a519b7 | absent | 744f69f5af06b1dd53bb10ae9cf93573c17cf4de2c3a3747dc5bc18734a519b7 |
| src/bionexus/engine/mapping.py | c5386247da2e92d77573c614420a2295cc53f96d37c68967f8de1ac86565101f | absent | c5386247da2e92d77573c614420a2295cc53f96d37c68967f8de1ac86565101f |
| src/bionexus/engine/model.py | ceff2a4fb0bc567d51878a4ad10398ae8014720abe188e31e285f73f40502dc2 | absent | ceff2a4fb0bc567d51878a4ad10398ae8014720abe188e31e285f73f40502dc2 |
| src/bionexus/engine/parse.py | 2d96983a7ace5f87988480671e1fd58cffd782bcd6e7decd5d1fb3a83c288f17 | absent | 2d96983a7ace5f87988480671e1fd58cffd782bcd6e7decd5d1fb3a83c288f17 |
| src/bionexus/engine/project.py | 46e4cfdc3d429ce302583a94096211b209dd9e6a906671f52e8c4388eac57a88 | absent | 46e4cfdc3d429ce302583a94096211b209dd9e6a906671f52e8c4388eac57a88 |
| src/bionexus/engine/run.py | bc025ec2e2e51cca40dcfee07b4320c67f8c40290a35f55e49d86e7f6b62fc4b | absent | bc025ec2e2e51cca40dcfee07b4320c67f8c40290a35f55e49d86e7f6b62fc4b |
| src/bionexus/engine/spp.py | 41cebe27b35b2391d51f689e7dd3fb056247c474b4cbe27837e20694b57ed7cb | absent | 41cebe27b35b2391d51f689e7dd3fb056247c474b4cbe27837e20694b57ed7cb |
| src/bionexus/engine/spt.py | 2e920752ea18cfa72c3f1eab750c8d0ed60cea86bff99aed49cd3fd521aad15c | absent | 2e920752ea18cfa72c3f1eab750c8d0ed60cea86bff99aed49cd3fd521aad15c |
| src/bionexus/engine/synthetic.py | 1433e3516364e029d1262bbbe37729d4460bb15bd8c08937d553ecdf48db6025 | absent | 1433e3516364e029d1262bbbe37729d4460bb15bd8c08937d553ecdf48db6025 |
| src/bionexus/genes.py | 9503c2219680ca4a125cdf7ecd858e5df50aa5f1c408a5826d8fc1255e42b80a | absent | 9503c2219680ca4a125cdf7ecd858e5df50aa5f1c408a5826d8fc1255e42b80a |
| src/bionexus/integration.py | e989ce45c80dea8f813c8de24bb7190d7f97a81b1928427e3cf351524599883c | absent | e989ce45c80dea8f813c8de24bb7190d7f97a81b1928427e3cf351524599883c |
| src/bionexus/j02.py | ff301c792f6633edce7ba3a6ad802587bede2bfdab1643ebf4f38414fdf9ad73 | absent | ff301c792f6633edce7ba3a6ad802587bede2bfdab1643ebf4f38414fdf9ad73 |
| src/bionexus/metadata_assessment.py | fc45caaaf35e067de6d61eace0675f318d162bc9872e9e98a0377aaf9c7f9fcd | absent | fc45caaaf35e067de6d61eace0675f318d162bc9872e9e98a0377aaf9c7f9fcd |
| src/bionexus/rule_versions.py | 26a0d26054953c198b451d11ecc79b3e9b7c09d1726c8a88b4cced4dd437e996 | absent | 26a0d26054953c198b451d11ecc79b3e9b7c09d1726c8a88b4cced4dd437e996 |
| src/bionexus/rules_register.json | 018056dcc006005baa8bdeb05c5fb9cf3fb2ce9571766c1941e7ffd96c0c8f55 | a9ce1cca0d6911966d7813a0234896ad864126ad6161b4b87ef29c69e372a1e6 | 737dd092e017fb1a86440c4b74442bb4ae48d3543a792d62e34aa57fe91f9c82 |
| src/bionexus/study_activation.py | 374ee11119e71e820a4e2b2fc0363f0df0f7a15df8921cf6d5215595b1eab07c | absent | 374ee11119e71e820a4e2b2fc0363f0df0f7a15df8921cf6d5215595b1eab07c |
| src/bionexus/transforms.py | e2276f539156b5161bf4978a2c0c2690e80301751c5c8cfd82f2b9362cdadc74 | absent | e2276f539156b5161bf4978a2c0c2690e80301751c5c8cfd82f2b9362cdadc74 |
| src/bionexus/workflow.py | 699b4fe51579c8fa8ebe76d283064789da57870bd7aa9e6d2808ebedd6dc124d | absent | 699b4fe51579c8fa8ebe76d283064789da57870bd7aa9e6d2808ebedd6dc124d |
| tests/unit/test_decisions.py | 65cb9c8b3122402b783e838904a84a4ef1f2248b7f92694321fc4fdaab6f1638 | absent | 65cb9c8b3122402b783e838904a84a4ef1f2248b7f92694321fc4fdaab6f1638 |
| tests/unit/test_engine_d3_precision.py | b4eec490d97b8fb9c129e82c5d0ef5760a3be883e0a2746475f8cd668a27e808 | absent | b4eec490d97b8fb9c129e82c5d0ef5760a3be883e0a2746475f8cd668a27e808 |
| tests/unit/test_engine_entrez.py | 9216455a8517f771af446bbee2111db88c14087f87c1dbae7ea5eb07c7e46750 | absent | 9216455a8517f771af446bbee2111db88c14087f87c1dbae7ea5eb07c7e46750 |
| tests/unit/test_engine_fpkm_uq.py | 8f07d75dc1fc08f96000d5f4a311ca0625a504c730c9d93fd935759b59662827 | absent | 8f07d75dc1fc08f96000d5f4a311ca0625a504c730c9d93fd935759b59662827 |
| tests/unit/test_engine_project.py | 9168954e1209c42923789ddcf427b69d83c6808b0d8d6db7111add95d21480d6 | absent | 0ef46c8d0d49267d6fe23db3b7c47efdd4bc00bc97eb20ff7ad12e2fb1b3120e |
| tests/unit/test_engine_spp.py | 1ecbbf5fd829a62f99a2ce70ee9a3d48eedb651944e70fb5924d37a86b1bff1b | absent | 1ecbbf5fd829a62f99a2ce70ee9a3d48eedb651944e70fb5924d37a86b1bff1b |
| tests/unit/test_engine_spt.py | ad0e8c231447524efbe748c4505bcac648da3751f80ba617ba4bbf11cb5221f7 | absent | ad0e8c231447524efbe748c4505bcac648da3751f80ba617ba4bbf11cb5221f7 |
| tests/unit/test_engine_tissue_map.py | 5ede138bdc6b241c585ff975632166271f08feb710afe329deec7816c6237b45 | absent | 5ede138bdc6b241c585ff975632166271f08feb710afe329deec7816c6237b45 |
| tests/unit/test_j02.py | 5108292aaac7367accf1243dcaa0c46a65d9db696cf6eb8c01c0a7e9b9e624fe | absent | 5108292aaac7367accf1243dcaa0c46a65d9db696cf6eb8c01c0a7e9b9e624fe |
| tests/unit/test_j02_e1.py | da1ae081f3744810134413df961299e884fdb09c164d5f039c334fe0360f8286 | absent | da1ae081f3744810134413df961299e884fdb09c164d5f039c334fe0360f8286 |
| tests/unit/test_rule_activation_decisions.py | bf4f368b6665f92d59c1374aeda7db7a4d6f10f694a3367f0ad535c0382fe852 | absent | bf4f368b6665f92d59c1374aeda7db7a4d6f10f694a3367f0ad535c0382fe852 |
| tests/unit/test_rules.py | 72fac066353d210e92b667c7c6f3e74232e738bab51301f48237acb1e3e67ecf | ca08f23001b3313d215237f92088583915bdeb6ec588b4c609cef3e7a1dca14e | 43268eb5151c2d2b8667495354ff3afb41b25eda266c45d822b3be297e93f7ce |
| tests/unit/test_study_activation.py | f6e392a56ed92eab64b354a7bef28daa8b16a43dd0fa6d088e942a5a370b7dbc | absent | f6e392a56ed92eab64b354a7bef28daa8b16a43dd0fa6d088e942a5a370b7dbc |


### G-04 test-only version reconciliation

The Owner authorized exactly two assertion edits in tests/unit/test_decisions.py. At lines 119 and 152, decision records now assert equality to rule_versions.rule_version("G-04"). The source-specific v0.2 literals were removed; every test case, behavioral assertion and stub/version check remains. The unchanged tests/unit/test_rules.py registry-matrix test independently pins G-04 to v0.1 through its default expectation and permits only the existing J-02/N-03 overrides. No production code, registry, protected T1.7 file or deferred gate changed in this adjustment.

Historical reported combined gate: 645 passed, 64 failed, 4 skipped. Independently executed in this adjustment using Python 3.10.20 and pytest 9.2.0, with target src on PYTHONPATH and fresh scratch for each invocation:

    $py='C:\Users\ALFORS~1\AppData\Local\Temp\bionexus-t19-pytest-fb314af3b44b46df9a60194c0d33a4ed\Scripts\python.exe'
    $env:PYTHONPATH=(Join-Path (Get-Location) src)
    $scratch=Join-Path $env:TEMP ('bionexus_g04_validation_'+[guid]::NewGuid().ToString('N'))
    & $py -B -m pytest -p no:cacheprovider --basetemp "$scratch\decisions" -q --tb=short tests/unit/test_decisions.py
    $files=Get-ChildItem tests/unit/test_engine_*.py,tests/unit/test_j02*.py,tests/unit/test_decisions.py,tests/unit/test_rule_activation_decisions.py,tests/unit/test_study_activation.py,tests/unit/test_rules.py,tests/unit/test_metadata.py,tests/unit/test_duplicates.py,tests/unit/test_fileio.py,tests/unit/test_provenance.py,tests/integration/test_intake.py | ForEach-Object FullName
    & $py -B -m pytest -p no:cacheprovider --basetemp "$scratch\focused" -q --tb=short @files
    & $py -B -m pytest -p no:cacheprovider --basetemp "$scratch\full" -q --tb=short

- Decision suite: 76 passed in 1.57s, exit 0. All 64 previously failing cases ran.
- Combined focused gate: 709 passed, 4 skipped in 43.07s, exit 0.
- Full configured suite: 932 passed, 4 skipped in 67.75s, exit 0. No exclusions added.

Verified SHA-256 before and after:
- src/bionexus/metadata.py: 9f6315efa934a32f94171b5446e9ae1c12784bc4ac9ab0b6396a8407f631d7aa
- tests/unit/test_metadata.py: 5a75d557292647ccf01adedfe469993f04c283804b0b25b72dfc809d1694a118
- src/bionexus/rules_register.json: 737dd092e017fb1a86440c4b74442bb4ae48d3543a792d62e34aa57fe91f9c82
- tests/unit/test_rules.py: 43268eb5151c2d2b8667495354ff3afb41b25eda266c45d822b3be297e93f7ce

The decision test SHA-256 changed from 65cb9c8b3122402b783e838904a84a4ef1f2248b7f92694321fc4fdaab6f1638 to 8905372ae9f5af70d11f6d6bfeaec1a280648b55f8d0aae23cdf04637c9b05f9. Reversing the two line edits in memory recovered the starting hash.

Starting and final Git status: implementation/m1-intake at 63df4c0e19865d9c3f1c76c02bb0cfc2e47484f0, tracking the local origin/implementation/m1-intake ref, with the same previously modified tracked paths and untracked inventory. This adjustment edits the already untracked decision test and appends this already modified record. The index remains unchanged. No commit or push. The focused validation blocker is closed. S3 extraction and reviewer-transition acceptance remain out of scope.


### S3 GEO proposal and reviewer workflow

**Owner-authorized scope.** Add an S3-specific evidence review artifact that binds the exact proposal, study, input hashes, purpose/component and sample scope to an authorized reviewer decision. Keep original intake, protected T1.7, rule versions, CLI commands and existing decision schemas intact. Work only in the target checkout.

**Implementation.** engine/evidence.py reads a hash-pinned derived GEO metadata TSV, retains repeated fields and empty cells by source column and GSM, and emits deterministic unreviewed proposals for recognized explicit statements. Conflicting supported values remain recorded as incomplete evidence. A6 HTSeq counts and Cufflinks FPKM are separate value-space proposals. The narrow extraction rules do not infer quantifier arguments, strand mode, or production lineage.

decisions.py adds bionexus.s3_evidence_review.v1 alongside the existing Decision Artifact. Review JSON binds the complete canonical proposal digest and its scope. The Engine project loader recomputes proposals from the pinned source, excludes drafts and non-approvals from J-02, and refuses mismatched, stale or unauthorized approvals. An approved proposal requires an independent trusted_s3_reviews digest-to-reviewer mapping from the application caller. Project contents and reviewer names alone do not establish authority. The existing CLI gained no flags or commands and cannot supply this trust mapping. Existing direct claim loading is unchanged for studies outside the S3 path. Engine assessment uses existing J-02 adjudication and ranking, and verify-run checks S3 evidence and review receipt pins.

**Independent validation.** The fixture test reads the exact pinned A3 (174 rows) and A6 (28 rows) GEO metadata tables and creates synthetic value tables on selected documented GSMs. It verifies reported RPKM and FPKM, separates A6 counts from FPKM, checks draft isolation and approved promotion, produces ranked questions with distinct unlock counts and an unresolved J-02 finding, and detects review receipt tampering. No original expression matrices, external records or real integration were used. The synthetic fixture's reviewer grants are test-only. This validates the scoped A3/A6 workflow, not scientific compatibility or an Owner stage acceptance receipt.

Python 3.10.20 and pytest 9.2.0 ran independently, with fresh scratch, no test exclusions, and bytecode/cache writes disabled. The prior G-04 pass counts in the preceding record are historical for this change.

    $p='C:\Users\ALFORS~1\AppData\Local\Temp\bionexus-t19-pytest-fb314af3b44b46df9a60194c0d33a4ed\Scripts\python.exe'
    $env:PYTHONPATH=(Join-Path (Get-Location) src)
    $d=Join-Path $env:TEMP ('s3_remaining_final_'+[guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $d
    & $p -B -m pytest -p no:cacheprovider --basetemp "$d\s3" -q --tb=short tests/unit/test_s3_evidence.py tests/integration/test_s3_evidence_workflow.py
    $files=Get-ChildItem tests/unit/test_engine_*.py,tests/unit/test_j02*.py,tests/unit/test_decisions.py,tests/unit/test_rule_activation_decisions.py,tests/unit/test_study_activation.py,tests/unit/test_rules.py,tests/unit/test_metadata.py,tests/unit/test_duplicates.py,tests/unit/test_fileio.py,tests/unit/test_provenance.py,tests/integration/test_intake.py,tests/unit/test_s3_evidence.py,tests/integration/test_s3_evidence_workflow.py | ForEach-Object FullName
    & $p -B -m pytest -p no:cacheprovider --basetemp "$d\focused" -q --tb=short @files
    & $p -B -m pytest -p no:cacheprovider --basetemp "$d\full" -q --tb=short

Final results, all exit zero: S3 18 passed in 2.90s, combined focused 727 passed and 4 skipped in 36.13s, full configured suite 950 passed and 4 skipped in 52.15s. Initial fixture execution found an invalid synthetic namespace, corrected to ensembl_gene. Added malformed receipt checks confirmed duplicate keys and non-JSON numbers are reported as invalid; final rerun includes those checks.

**Git and protected files.** HEAD remains 63df4c0e19865d9c3f1c76c02bb0cfc2e47484f0 on implementation/m1-intake. Existing decisions.py and project.py remain untracked from prior transfer. This phase adds evidence.py and two test files and appends this tracked record. No staging, commit, push, Claude workspace writes or rule changes. Verified unchanged SHA-256:

- src/bionexus/metadata.py | 9f6315efa934a32f94171b5446e9ae1c12784bc4ac9ab0b6396a8407f631d7aa
- tests/unit/test_metadata.py | 5a75d557292647ccf01adedfe469993f04c283804b0b25b72dfc809d1694a118
- src/bionexus/rules_register.json | 737dd092e017fb1a86440c4b74442bb4ae48d3543a792d62e34aa57fe91f9c82
- src/bionexus/cli.py | ab42c1f0eb00507bd0fbca2129288e79456ab78b94fb74bea0913a37a72ef6af

Implementation/test file hashes:

- src/bionexus/decisions.py | d54c9251645c1da4cc8bce41a9b67fb77d160294c7f994b580b09111408b5f49
- src/bionexus/engine/project.py | 9a12664a41406cda5a19097d8541480d49b913f222c108d9ab0e5ca759f4734d
- src/bionexus/engine/evidence.py | bae136e1af6d1fd6d03e1781cdc1f20d2a9e1f55c4e18a649fbf0e61d12ede54
- tests/unit/test_s3_evidence.py | 4df3b84b4075d519dab04830244cdc4de68c6967bf177232f385c03bc99963ca
- tests/integration/test_s3_evidence_workflow.py | 9586542706a6e8fb0fb14d7470bd41e2bbfdb7b1fe7ff30b7fc0bf107820045d

## 2026-12-07 | S3 Evidence Proposal and Reviewer Approval acceptance

The owner authorized the bounded GEO proposal, exact reviewer approval, J-02 claim handoff, and ranked question workflow. T1.7, rule versions, and the existing CLI surface are protected.

- src/bionexus/engine/evidence.py binds the source artifact name and exact supporting GEO cells to each deterministic proposal. Supporting cells retain their field, column, GSM, and original text. The full extraction ledger preserves repeated, empty, and conflicting observations.
- src/bionexus/engine/project.py records the proposal-specific observations alongside the broader extraction ledger. Drafts are unreviewed. The existing src/bionexus/decisions.py S3 verifier checks independently supplied reviewer authority and all proposal/scope bindings before the Engine hands a claim to J-02. Missing, rejected, unresolved, stale, and mismatched decisions leave the proposal excluded.
- tests/unit/test_s3_evidence.py and tests/integration/test_s3_evidence_workflow.py verify exact bindings, deterministic replay, draft isolation, and actual J-02 handoff and rankings. A3 data_processing.2 covers 174 samples. A6 data_processing.4 and .5 cover 28 samples and preserve the distinct HTSeq count and Cufflinks FPKM statements. The fixture workflow leaves a fact open after review.

Validation uses pinned metadata-only fixtures with synthetic matrix inputs. Reviewer authority depends on the caller's independent trusted_s3_reviews mapping. Missing producer provenance and sample-to-run links remain unresolved.

### Independently executed tests

Working directory D:\BioNexus. Python 3.10.20 and pytest 9.2.0 from C:\Users\ALFORS~1\AppData\Local\Temp\bionexus-t19-pytest-fb314af3b44b46df9a60194c0d33a4ed\Scripts\python.exe. PYTHONPATH was D:\BioNexus\src. Each invocation used python -B -m pytest -p no:cacheprovider --basetemp <fresh-temp-root>/<gate> -q --tb=short with these positional arguments. All exited zero.

| Gate | Positional arguments | Observed result |
|---|---|---|
| S3 unit | tests/unit/test_s3_evidence.py | 10 passed |
| S3 integration | tests/integration/test_s3_evidence_workflow.py | 10 passed |
| J-02 and decisions | tests/unit/test_j02.py tests/unit/test_j02_e1.py tests/unit/test_decisions.py tests/unit/test_rule_activation_decisions.py tests/unit/test_study_activation.py tests/unit/test_rules.py | 185 passed, 1 skipped |
| Engine | All tests/unit/test_engine_*.py paths, expanded before invocation | 122 passed |
| Intake and T1.7 | tests/unit/test_metadata.py tests/unit/test_duplicates.py tests/unit/test_fileio.py tests/unit/test_provenance.py tests/integration/test_intake.py | 402 passed, 3 skipped |
| Full configured suite | No positional arguments or exclusions | 952 passed, 4 skipped |

The protected T1.7, registry, and CLI hashes matched the preflight values above. Branch implementation/m1-intake remained at 63df4c0e19865d9c3f1c76c02bb0cfc2e47484f0 with an empty staged diff. Tracked modifications remain BIONEXUS_RECORD.md, pyproject.toml, src/bionexus/cli.py, src/bionexus/rules_register.json, and tests/unit/test_rules.py. Only the record among those tracked files changed in this pass. Pre-existing untracked files remain in place. No commit or push occurred.

Status: S3_ACCEPTANCE_PASS.

## 2026-12-07 | S3 A3 aggregation evidence correction

The aggregation pattern previously assigned RPKM to the A3 quantification approach. Summing exon read counts describes a gene-level aggregation operation. The operation alone leaves the final value space unresolved.

Direct source inspection compared the local original GEO Series Matrix at data/raw/development/GSE54456/matrix/GSE54456_series_matrix.txt.gz (SHA-256 448078447d538a108182e68004f90da8582d0fc8d69eab5365975e6862b88965) with the pinned sample_metadata_from_series_matrix.tsv at data/derived/development/GSE54456 (SHA-256 0799496ec59383a77841dfa5f5b270614e21db5971c821d1afc6803e9ac38ada). Sample IDs and both relevant processing texts agreed exactly across 174 records.

- !Sample_data_processing.2 describes RefSeq-based quantification by summing exon read counts and counting reads mapped to multiple exons of one gene only once.
- !Sample_data_processing.3 explicitly describes gene or exon expression normalized to reads per kilobase per million mapped reads (RPKM). The Series record also lists GSE54456_RPKM_samples.txt.gz as a supplementary file. The public source is [GEO GSE54456](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE54456).

The aggregation proposal in src/bionexus/engine/evidence.py retains the quantification_approach claim "Sum of exon read counts per gene" with value_space=None. The explicit RPKM normalization remains a separate proposal. The change updates the aggregation proposal hash, so any receipt for the earlier hash requires fresh review. The published metadata documents the stated method. Execution for individual matrix values and scientific compatibility remain outside this check.

The unit regression in tests/unit/test_s3_evidence.py supplies the aggregation text alone and requires a single method proposal with no assigned value space. The fixture test in tests/integration/test_s3_evidence_workflow.py verifies separate A3 field provenance and preserves A3 library preparation and A6 HTSeq/FPKM assertions. Direct inspection of the pinned A6 metadata confirmed distinct fields .4 and .5 for all 28 samples.

Current automated results were observed in this review. Earlier acceptance results above are historical. The initial focused invocation returned 21 setup errors because the parent of the pytest scratch directory did not exist. Creating a fresh parent resolved setup. From D:\BioNexus with the previously recorded venv interpreter as python, PYTHONPATH=D:\BioNexus\src and a fresh scratch root, the successful invocations were:

- python -B -m pytest -p no:cacheprovider --basetemp <scratch>/focused -q --tb=short tests/unit/test_s3_evidence.py tests/integration/test_s3_evidence_workflow.py — 21 passed.
- python -B -m pytest -p no:cacheprovider --basetemp <scratch>/full -q --tb=short — 953 passed, 4 skipped.

Protected T1.7, Rule Registry, CLI, decisions.py and engine/project.py hashes matched the prior record. Branch implementation/m1-intake remains at 63df4c0e19865d9c3f1c76c02bb0cfc2e47484f0 with an empty staged diff. Existing working changes were preserved. No commit or push occurred.


## 2026-12-07 | Owner decision BN-V1-20261207-E6-PROCEDURES

The project owner approved the Scientific Evidence Checklist and Dataset-Pair Pre-screening Gate in the 2026-12-07 task instruction, following the E-6 investigation report in this conversation. BioNexus V1 adopts both as working procedures for research and evidence review.

### A. Scientific Evidence Checklist

Apply all ten domains to each exact matrix, the intended analysis, and the proposed pair. Record the source and exact record or file, evidence scope, verification status, uncertainty, and contradictions for each item. Distinguish **directly established facts**, **reproducible reference mappings**, **inferred relationships**, and **unresolved facts**. A direct producer statement is evidence of what the producer reported. Its applicability to a specific file still needs support.

| Domain | Evidence and sufficiency | Insufficient on its own | Existing authority and disposition |
|---|---|---|---|
| 1. Exact input and V1 scope | Pin the released matrix and metadata, their representation, feature and sample axes, and selected samples. Use producer manifests, GEO file records, and file-level evidence for human bulk RNA-seq gene-level scope. | Study name, extension, apparent shape, or platform name. | G-01–G-03, M-01/M-02. Refuse out-of-scope inputs and request facts for uncertain scope or identity. |
| 2. Producing annotation and assembly | Identify the quantification GTF/GFF or equivalent feature table through a producer manifest, original file, or uniquely identified official archive. Record exact release or export, track, assembly and applicable patch, and hash where available. Distinguish alignment and quantification resources when they differ. | RefSeq or UCSC label, genome build alone, a nearby release, or an alignment annotation with no quantification binding. | J-02 source annotation is conditional for P1/P2. Record applicability and impact, request obtainable facts, and reserve NOT_ASSESSABLE for the applicable case with no supported acquisition path. |
| 3. Source features and row binding | Obtain original gene, transcript, or feature-group IDs and their binding to released rows from producer outputs, supplements, or a reproducible versioned export with pinned inputs. Account for relabeling, filtering, and collapsing. | Symbol or undocumented positional matching, a current alias table, or an unverified join key. | J-01 and required J-02 feature-level mapping evidence. Keep unbound rows unresolved and outside shared quantitative scope. |
| 4. Gene-model comparison | Compare source-bound loci, contigs, strand, transcript sets, exon intervals, and feature grouping where relevant. Record equal definitions or differences, including split/merged models and alternate loci, and evaluate impact by purpose. | A common symbol, assembly family, canonical target, or coordinate overlap alone. | J-02 P2 and applicable P1 components. Preserve unresolved differences and use NEED_DECISION where evidence supports a judgment. N-04 remains deferred. |
| 5. Mapping provenance and row accounting | Pin the reference release, mapping procedure, row ledgers, and scoped activation where required. Account once for every source row with its candidates, target, comparator, and reason. Preserve one-to-one, study-only, one-to-many, many-to-one, duplicate, ambiguous, and unmapped cases. | A symbol intersection, mapping percentage, MAPPED_SHARED label alone, or selecting the first candidate. | J-01/J-02, N-01–N-03 and N-05. List and exclude one-to-many cases from automatic mapping. Apply N-03 v0.2 only where authorized and evidenced. Preserve the presence ledger without zero-fill. |
| 6. Quantification and value space | Use exact file documentation and producing methods or configuration. Establish approach, unit, aggregation, normalization, denominator, length treatment, feature universe, and relevant log/base/offset. Make aggregation and normalization separate claims. | Inferring RPKM from exon counts, counts from integers, TPM from column sums, or comparability from unit names. | J-02 P1 required approach and value calculation, applicable R and T rules. Request missing required facts. Record R-05 limits and evaluate their impact on the intended route separately. |
| 7. Conditional measurement settings | Use production manifests, settings, logs, or sample/run records for relevant quantifier versions and flags, assignment and multimapping, read length, layout, strandedness, and library preparation. Verify scope, applicability, and impact independently. | Shared producer or workflow names, tool versions, presumed defaults, or project-wide averages applied to all samples. | J-02 P1 and approved E1/E2. Keep unknown applicability, missing settings, and contradictions explicit. E1 and E2 retain their approved limits. |
| 8. Sample identity, production and design | Bind matrix columns to producer sample and specimen metadata. Where a claim relies on a run, bind the producing run(s) to the selected column and account for pooling. Document condition, tissue, donor overlap, and confounding for the intended analysis. | An accession relationship alone as proof of production, cross-study donor-name similarity, or inferred specimen/condition equivalence. | M-01–M-07, J-02 scope, J-03. Preserve uncertain links and design limitations. Request evidence where it can change the outcome. |
| 9. Integrity, review and replay | Record source identifiers, retrieval dates, versions, hashes, scope, parameters, software versions, and exact review/decision binding. Preserve originals and make claims independently traceable. | A URL without a pin, a hash without producer provenance, draft evidence, or an approval for a different input or representation. | G-04, J-01, V-01/V-02, existing S3 review and scoped decisions. Exclude stale, mismatched, or unauthorized evidence from approved handoff. |
| 10. Intended integration eligibility | Evaluate P1 and P2 separately, then the supported shared scope, permissible representation route, biological design, limitations, and applicable stage authorizations. | Successful identifier mapping, matching units, S3 acceptance, or a normal-looking matrix alone. | J-03/J-04/J-05, N-05 and applicable R/T and stage gates. Preserve outcome precedence and obtain any required authorization. |

### B. Dataset-Pair Pre-screening Gate

Complete the gate before detailed work on a new pair.

1. Identify and pin the exact candidate matrix and metadata files for both studies and record V1 scope, selected cohort, representation, and intended comparison.
2. Name a credible recovery path for both producing annotations and both row-to-feature bindings. Identify an accessible artifact or a specific archive/custodian and what it can supply.
3. Check for file-scoped evidence of quantification, aggregation, normalization, value space, and required production and sample provenance. Identify a plausible route under the existing integration rules and stages before investing in retrieval or full assessment.
4. Assign one research-triage disposition and record why, the missing artifact, the responsible recovery path if known, and the condition for reopening.

| Disposition | Use |
|---|---|
| Candidate for a positive end-to-end demonstration | Both annotation and binding chains are credible and accessible, the intended value space and relevant provenance are supported, and an approved route is plausible. Formal assessment and authorization follow. |
| Manual-review or incompatibility test only | The pair provides a reproducible case for an existing outcome. A missing or ambiguous fact can exercise manual review. An incompatibility case requires evidence of a blocker under the existing rules. |
| Defer or stop investigation | Defer when a specific artifact or custodian could resolve the decisive gap. Stop pursuing the positive demo when no credible recovery route remains after a bounded search or the intended route is outside approved scope. |

### C. Policy boundaries

This approval adopts working procedures only. It does not create, modify, activate, or supersede a scientific acceptance rule, rule card, or decision. J-01–J-05, the G, R, and T rules, N-01–N-05, and E1/E2 retain their existing scope and status. The procedure sets no general tolerance for gene-model differences. A shared Ensembl target alone leaves quantified-feature equivalence unresolved. Research triage confers neither a compatibility verdict nor integration authorization.

Use the existing decision routes and precedence. Obtainable missing facts or unresolved applicability go to NEED_FACT as applicable. Record temporary source inaccessibility distinctly. Use NOT_ASSESSABLE where the existing rule allows it and there is no supported acquisition path. Use NEED_DECISION for an evidence-supported judgment. Preserve J-04 outcome precedence and all applicable authorizations.

### D. Motivating case and provenance

**Owner-approved decision.** The approval in this task is for the checklist and research-triage gate.

**Agent-reported E-6 findings.** The existing G1 crosswalk remains approved for its exact pinned A3 GSE54456 RPKM and A6 GSE67785 FPKM scope, with 18,860 shared Ensembl GRCh37 Release 75 primary targets. The approval does not extend to A6 counts. Exact producing annotation releases and source row-to-feature bindings remain unrecovered. Biological equivalence of the original quantified features remains unresolved. E-6 remains **Requires Manual Review**. The latest investigation reported no transformation, integration, or compatibility reassessment. Its final attempt to obtain NIHMS556360-supplement-01.pdf did not produce a verified copy, and the PDF contents remain unverified.

**Documentation-task verification.** The sources linked below were located locally during this update. Evidence retrieval, biological claims, and historical workflows were not independently re-executed or revalidated in this documentation task. The pre-edit record prefix and Git state were checked after the append.

- [Earlier E-6 investigation](D:/BioNexus_t19_work/artifacts/t19_e6_investigation/2026-12-04_E6_authoritative_gene_annotation_mapping.md)
- [G1 mapping summary](D:/BioNexus_t19_work/artifacts/t19_g1_real_mapping_20261204/mapping_summary.json)
- [Approved Rule Cards](D:/BioNexus_t19_work/BIONEXUS_V1_RULE_CARDS.md) and [owner addendum, section 29.6.14](D:/BioNexus_t19_work/BIONEXUS_RECORD_ADDENDUM_20261206_OWNER_APPROVAL.md)


## 2026-12-07 | Verification note for BN-V1-20261207-E6-PROCEDURES

**Protected T1.7.** Independently recomputed SHA-256 with Get-FileHash on the files in D:\BioNexus. src/bionexus/metadata.py = 9f6315efa934a32f94171b5446e9ae1c12784bc4ac9ab0b6396a8407f631d7aa. tests/unit/test_metadata.py = 5a75d557292647ccf01adedfe469993f04c283804b0b25b72dfc809d1694a118. Both match the recorded hashes.

**Git provenance.** The 2026-11-26 one-ahead/unpushed state was owner-reported at the time. Current read-only Git checks show that f7d43e5ef92b91d6202bf8836e5d56aa310c52e0 follows cad84697ebcc3ee0f8e1f8fb6fd35ab99d31595b and is an ancestor of both HEADs. D:\BioNexus is the S3 checkout on implementation/m1-intake at 63df4c0e19865d9c3f1c76c02bb0cfc2e47484f0, tracking local origin/implementation/m1-intake at 0 ahead and 0 behind. D:\BioNexus_t19_work is a separate checkout with its own Git common directory, on t1.9/dev-data-validation at 23f3ef8d8f335a3eb0053d3a2ea8cc5637ad7eaa with no upstream configured for that branch. Both repositories' local origin/implementation/m1-intake refs contain f7d43e5. The live remote and the exact checkout used for the 2026-11-26 commit were not independently established. The neighboring M1.5 fresh-verify and work checkouts were permission-denied.

**S3 chronology and reviewer approval.** The earlier agent-recorded S3_ACCEPTANCE_PASS preceded the A3 correction. The subsequent 21 focused passes and 953 full-suite passes (4 skipped) are recorded test results, not a reviewer approval. Read-only recomputation with the current extractor gives corrected aggregation proposal SHA-256 377f504a2950a3e12258053d72b2427894c081cc65525a6ea6bc2e475bf14afd for the Windows synthetic fixture bindings. Binding study A3 to the original A3 RPKM matrix and pinned GEO TSV as both source and metadata instead gives 2918c803ccfee078604540a1249d0201479962797659f4aa5a7a0aad2a1c0e3f. Both are unreviewed proposals. No matching authorized reviewer receipt was verified in accessible persistent project artifacts. Receipt and authority for any actual assessment binding remain open. Prior hashes and synthetic approvals cannot authorize the corrected production proposal. No new S3 acceptance is recorded here.


## 2026-12-07 | A3 S3 formal review and J-02 claim handoff

### Reviewer authorization and separate receipts

**Owner-authorized.** The Owner designated Antigravity for these two exact A3 GSM projection v1 proposals and authorized caller trust for the two receipt SHA-256-to-identity pairs below, conditional on independent verification. The reviewer identity identifies the decision maker. Receipt validity depends on the exact file bytes and proposal binding. Caller trust comes from the separate Owner authorization.

**Antigravity-reported.** Antigravity recommended approval for both producer-reported methodology claims and issued separate receipts. Both receipts record reviewer `Antigravity`, status `approved`, and timestamp `2026-12-07T11:21:06Z`.

| Proposal | Proposal SHA-256 | Receipt | Receipt SHA-256 |
|---|---|---|---|
| Exon-count aggregation, `quantification_approach`, `value_space: null` | `207c57a2a47899b7c0c257241fa99c17ee6e4cf7b9299b3a82bc09ea6b25cef0` | `artifacts/A3_S3_GSM_projection_v1/A3_aggregation_review_v1.json` | `a37a753d16457246e0398773cb906fe67111ee1f7e0f029b9b47b8518d2c4f8a` |
| RPKM normalization, `gene_level_value_calculation_normalization`, `value_space: RPKM` | `d199cfc64c5718124d52677d901cd8d8554a019cbe759e74bd0f6d8285e1c813` | `artifacts/A3_S3_GSM_projection_v1/A3_RPKM_normalization_review_v1.json` | `3860d4e3c2ef086242dceaf4e5368f5ccdf8bf1ed126e5c0d460d5ca2900976d` |

**Codex-reported independent receipt verification.** Both hashes recomputed from disk matched the Owner-authorized digests. Both complete bindings matched the saved proposals and recomputed extractor output, including all 174 ordered GSM sample IDs. The actual `verify_s3_review` rejected both receipts with empty trust and accepted both with exactly the two receipt digests above mapped to `Antigravity` in memory. No trust mapping was persisted. This verification applies to the GSM projection bindings above. The earlier note records the distinct original-file and fixture bindings.

### Loader-only annotation and replay

**Owner-authorized.** The Owner separately authorized a temporary project JSON and one `load_project` replay only. The declared Engine reference was the existing Ensembl GRCh37 Release 75 primary reference table, SHA-256 `aa58e7d3434efef28cee2a5501c79301914874cea8f6e5b152099ad83b070960`, used to satisfy the loader's pinned annotation requirement. The A3 producer reported RefSeq gene models on NCBI Build 37. The exact historical RefSeq release or export and original feature-to-row bindings remain unresolved. The Engine declaration leaves that production provenance gap open.

**Codex-reported replay result.** The actual `load_project` call with the two authorized in-memory trust entries returned exactly these receipt-backed claims in the single A3 upload's `uploads[0].j02_claims`.

| Claim key | Returned value | Citation | Missing fact key |
|---|---|---|---|
| `J02-P1:quantification_approach` | `Sum of exon read counts per gene` | `GEO series-matrix sample metadata: !Sample_data_processing.2` | `A3: verify quantification_approach` |
| `J02-P1:gene_level_value_calculation_normalization` | `RPKM` | `GEO series-matrix sample metadata: !Sample_data_processing.3` | `A3: verify gene_level_value_calculation_normalization` |

Both claims had receipt status `approved`, reviewer `Antigravity`, and review timestamp `2026-12-07T11:21:06Z`. Both returned `source_scope: A3 GEO samples; exact scope in proposal`, `source_level: sample metadata`, evidence SHA-256 `0799496ec59383a77841dfa5f5b270614e21db5971c821d1afc6803e9ac38ada`, `complete: true`, and `missing_route: need_fact`. Both retained the uncertainty `Source description does not verify the production execution.` The completeness field describes extracted evidence coverage. Production execution has not been independently reproduced or scientifically verified.

### Scope, cleanup, and evidence attribution

This milestone closes formal review and J-02 claim handoff for these two A3 proposals only. Raw-read reproduction, exact RefSeq release, counting software and parameters, RPKM denominators, and complete upstream execution remain unverified. A3/A6 comparability, compatibility, and integration eligibility remain outside this milestone. E-6 remains `requires_manual_review`. The replay ran no assessment, integration, validation, or export. It changed no scientific rules, registry entries, or acceptance criteria and granted no new S3 acceptance.

**Codex-reported repository state during replay.** The temporary `A3_S3_review_project_v1.json` was removed after replay, the scratch output path was never created, and no trust mapping or registry was persisted. Before/after Git status, tracked diffs, and untracked path inventory matched on `implementation/m1-intake` at `63df4c0e19865d9c3f1c76c02bb0cfc2e47484f0`. There were five pre-existing tracked modifications, 60 untracked status entries, and nothing staged. No commit or push occurred. These are Codex's checks from the earlier verification and replay, as reported in the conversation. This documentation update did not rerun them or independently reverify the prior replay snapshots.



## 2026-12-07 | V1 Autonomous Takeover & Release Completion

**Autonomous completion summary (branch `implementation/m1-intake`).** Following full project takeover authorization, all remaining V1 user-facing components, end-to-end packaging, documentation, and verification were completed without altering protected T1.7 metadata/duplicate modules or test fixtures.

### Verified Baseline & Decisions Made
- **Protected T1.7 & fixtures untouched:** `src/bionexus/metadata.py`, `src/bionexus/duplicates.py`, `tests/unit/test_metadata.py`, `tests/unit/test_duplicates.py`, and `tests/integration/fixtures/` were preserved unmodified.
- **Zero extra runtime dependencies:** `src/bionexus/web.py` and `src/bionexus/engine/export.py` were implemented strictly on Python standard library modules (`http.server`, `zipfile`, `html`, `json`, `hashlib`, `tempfile`, `os`, `urllib.parse`), preserving the `pandas` + `numpy` dependency footprint in `pyproject.toml`.
- **Full CLI exposure with fail-closed real-data guard preserved:** `src/bionexus/cli.py` now wires every command in `bionexus.engine.cli_commands.COMMANDS` (`integrate`, `assess`, `verify-run`, `report-html`, `export`, `verify-bundle`) plus `ui`, and `pyproject.toml` exposes the `[project.scripts]` console entrypoint `bionexus = "bionexus.cli:main"`. `tests/unit/test_engine_project.py::test_product_cli_exposes_only_scoped_engine_commands` was updated to assert the full V1 subcommand set (`{intake,integrate,assess,verify-run,report-html,export,verify-bundle,ui}`), while preserving all 30+ engine & authorization guard tests (`test_real_data_integration_requires_owner_authorization` still enforces `EXIT_UNAUTHORIZED = 4` without `--owner-authorization`).

### Newly Implemented Components & Tests
- `src/bionexus/engine/export.py`: Implemented `ExportError`, `render_html(run_dir)`, `export_bundle(run_dir, out_path)`, and `verify_bundle(bundle_path)` (fail-closed `verify_run` prerequisite, strict `html.escape` XSS protection, overwrite & inside-run-dir refusals, atomic temp-file + `os.replace` ZIP writing, `bionexus.export_bundle.v1` SHA-256 manifest, archive path-traversal/symlink checks).
- `src/bionexus/web.py`: Implemented `BioNexusWebService`, `build_v1_demo_workspace`, `create_server`, and `serve` providing a local interactive Web UI & JSON API wired directly to `run_intake`, `run_project` (`assess` / `integrate`), `verify_run`, `render_html`, `export_bundle`, and `verify_bundle`.
- `scripts/run_demo.py`: Implemented reproducible end-to-end synthetic demonstration exercising M1 intake (in-scope vs out-of-scope mouse refusal), `assess`, `integrate`, all four J-04 compatibility outcomes (`compatible`, `compatible_with_warnings`, `requires_manual_review`, `incompatible`), V-01 validation, `verify-run`, HTML report generation, verified ZIP export, `verify-bundle`, and before/after SHA-256 input immutability checks.
- `README.md`: Complete V1 documentation covering scope, installation, CLI reference, Web UI workflow, demo walkthrough, exit codes, and known limitations.
- Added automated test coverage in `tests/unit/test_engine_export.py` (5 tests), `tests/unit/test_cli_v1.py` (2 tests), `tests/integration/test_web_ui.py` (2 tests), and `tests/integration/test_demo_e2e.py` (1 test).

### Observed Verification Results
- **Full pytest suite (`PYTHONPATH=D:\BioNexus\src`, `pytest -q -rs -p no:cacheprovider`):** **963 passed, 4 skipped, 0 failed** (55.06s). The 4 skips are expected Windows platform skips (POSIX `chmod 000` checks at `tests/integration/test_intake.py:452,1277`; Windows `WinError 1314` symlink checks at `tests/integration/test_intake.py:1266` and `tests/unit/test_study_activation.py:393`).
- **End-to-end demo (`python -B scripts/run_demo.py`):** Exited 0; verified all four compatibility states, M1 out-of-scope mouse `incompatible` refusal, `G1` integration (9 samples × 35 shared genes, V-01 PASS), `verify-run` PASS (14 outputs), `verify-bundle` PASS (16 members checked + `bundle_manifest.json`), and 27/27 inputs verified SHA-256 unchanged.
- **M1 AC8 coverage gate (`python -B scripts/coverage_report.py`):** Exited 0; `AC8 overall: PASS`.


## 2026-12-07 | Final Security Hardening & Release Closure

### 1. Security Hardening Fixes Implemented
- **Windows NTFS directory junction protection (`src/bionexus/engine/export.py`):** Added `_is_symlink_or_junction()` checking `Path.is_symlink()`, `os.path.isjunction()` (when available), and Windows `os.lstat()` `FILE_ATTRIBUTE_REPARSE_POINT` / `st_reparse_tag != 0`. Replaced `rglob` with `os.walk(..., followlinks=False)` and explicit `resolve().is_relative_to(run_dir_res)` checks, rejecting junctions on `run_dir`, `out_path`, `out_path.parent`, and any subdirectory/file inside `run_dir`. Added `test_is_symlink_or_junction_detects_windows_reparse_attribute` and `test_export_bundle_rejects_windows_directory_junctions` (`mklink /J`) in `tests/unit/test_engine_export.py`.
- **Fail-closed cached export verification (`src/bionexus/web.py`):** `BioNexusWebService.export_bundle_api` now re-verifies `verify_run(rdir)` (`RUN_VERIFY_FAILED`, HTTP `409`), pins the exported archive's SHA-256 in session state on creation, and re-verifies both `sha256_file(bundle_path)` and `verify_bundle(bundle_path)` (plus `run_manifest_sha256` match) on every repeated `POST /api/sessions/<id>/runs/<run_id>/export` and `GET .../bundle.zip` call (`BUNDLE_VERIFY_FAILED`, HTTP `409`). Added `test_web_ui_cached_export_tampering_fails_closed` in `tests/integration/test_web_ui.py`.
- **Server-side dataset origin classification (`src/bionexus/web.py`):** `load_demo` assigns server-controlled `origin: "server_synthetic_demo"`; `upload_file` unconditionally assigns `origin: "user_upload"` on uploaded annotations or any study touched by a user upload (cannot be overridden by callers). `run_engine` refuses `data_class="synthetic"` with HTTP `403` (`DATA_CLASS_MISCLASSIFICATION`) whenever any selected study or annotation is not strictly `server_synthetic_demo`, and forces `data_class="real"` for all uploaded/mixed runs so `integrate` without explicit Owner authorization fails closed (`403 UNAUTHORIZED_REAL_DATA`). Documented explicitly in `README.md` that local CLI `project.json` continues to treat `data_class` as a trusted local-operator declaration. Added `test_web_ui_prevents_synthetic_misclassification_bypass` in `tests/integration/test_web_ui.py`.

### 2. Governance & Protected Assets Reconciliation
- **Branch choice (`implementation/m1-intake`):** Earlier Stage S2 entry (`BIONEXUS_RECORD.md:291–293`) scoped `implementation/m1-intake` CLI registration to `assess` and `verify-run` before S8 export and UI existed. Under full V1 release completion authorization, the complete V1 CLI (`integrate`, `assess`, `verify-run`, `report-html`, `export`, `verify-bundle`, `ui`) and Web UI/demo were completed directly on `implementation/m1-intake` (keeping `main` untouched at `76ca98a`) because `implementation/m1-intake` already held the complete S0–S8 engine stack.
- **Protected T1.7 & frozen F01–F31 fixtures:** Confirmed `git diff 63df4c0..HEAD` is completely empty across `src/bionexus/metadata.py`, `src/bionexus/duplicates.py`, `tests/unit/test_metadata.py`, `tests/unit/test_duplicates.py`, and `tests/integration/fixtures/`. Protected hashes and `expected_outcomes.sha256` (`24c257f3b3395f5435353057f2e74bae3cc8a712a683fbe7aa1a887155fcba0b`) remain unchanged.

### 3. Post-Hardening Verification Evidence
- **Targeted hardening tests (`pytest tests/unit/test_engine_export.py tests/integration/test_web_ui.py -v`):** **11 passed, 0 failed** (10.95s).
- **Full pytest suite (`$env:PYTHONPATH="D:\BioNexus\src"`, `pytest -q -rs -p no:cacheprovider`):** **967 passed, 4 skipped, 0 failed** (60.59s). The 4 skips remain the exact Windows platform skips (`chmod 000` ×2, `WinError 1314` symlink ×2).
- **Dual reproducibility demo (`scripts/run_demo.py` into `demo_c` & `demo_d`):** Both exited `0`; both produced identical `G1/integrated_matrix.tsv` SHA-256 `47EE79D228492399EA8E3BFA2969C3BCF2D020C45C5527CA353F5D42EF00BD78`.
- **M1 AC8 coverage gate (`scripts/coverage_report.py`):** Exited `0` (`AC8 overall: PASS`).


## 2026-12-07 | Product Readiness Verification & UX Fixes

### 1. Real-User Usability Defects Found & Fixed
- **Web UI `run_study_intake` records format bug (`src/bionexus/web.py`):** `run_study_intake` previously returned the full `records.json` wrapper dict instead of `records_doc.get("records", [])`. Fixed to return the records list directly and added a full per-check M1 intake table (`Check ID`, `Rule`, `Outcome`, `Decision Basis`, `Limitations`) in `_HTML_PAGE` plus a list assertion in `tests/integration/test_web_ui.py`.
- **Reopen & Verify Exported Bundle workflow in Web UI (`src/bionexus/web.py`):** Added `verify_uploaded_bundle` + `POST /api/verify-bundle` and UI Card 6 (`Reopen & Verify Exported Bundle (.zip)`), enabling users to upload a previously exported `.zip` bundle, verify all SHA-256 member hashes, inspect tamper errors, and view the embedded `run_manifest.json` summary.
- **Usability polish (`src/bionexus/web.py`):** Added `try/catch` error surfacing in `newSession()`/`loadDemo()`/`uploadSelected()`, `onRoleChange()` field disabling for annotation uploads, explicit `V-01 PASS`/`V-01 FAIL` badges, and expandable `<details>` scientific findings per study pair.
- **Fresh-Machine Quick Start (`README.md`):** Added copy-paste Windows PowerShell and Linux/macOS bash setup/launch commands.

### 2. Clean-Environment End-to-End Verification Evidence
- **Clean wheel installation (no `PYTHONPATH`):** Created fresh venv (`python -m venv --system-site-packages` with offline `pandas`/`numpy` available, no `PYTHONPATH`), installed `bionexus-0.1.0` via `pip install --no-build-isolation --no-deps D:\BioNexus` (exit `0`), verified `bionexus.exe --help` and `bionexus.rule_versions.rule_version("J-02") == "0.2"`.
- **Live 9-workflow server & CLI test (executed from `$env:TEMP` with `PYTHONPATH` unset):** Launched `bionexus.exe ui --no-open`, verified `GET /`, uploaded matrix/metadata/annotation, ran M1 `intake` (9 records returned), verified HTTP `403` refusal for un-authorized upload integration, loaded demo and ran `assess` (all 4 compatibility outcomes + ranked questions + exclusions), ran `integrate` (`V-01 passed = true`), fetched HTML report, exported & downloaded `.zip`, verified via `POST /api/verify-bundle` (16 members checked), and verified via CLI `bionexus.exe verify-bundle` (exit `0`).
- **Full pytest suite (`$env:PYTHONPATH="D:\BioNexus\src"`, `pytest -q -rs -p no:cacheprovider`):** **968 passed, 4 skipped, 0 failed** (63.30s).


## 2026-12-07 | Phase 1 Completion (`M-05`, `M-07` Tests, `B-05`)

**Independently implemented and verified on branch `implementation/m1-intake` using synthetic fixtures only.**

### 1. Files Modified / Created (Zero Protected Files Touched)
- `src/bionexus/engine/model.py`: Added optional `donor_column: str | None = None` to `StudyUpload`.
- `src/bionexus/engine/project.py`: Added `"donor_column"` to `_META_KEYS` and wired it cleanly in `load_project`.
- `src/bionexus/engine/spt.py`: Updated `_read_metadata` and `_sample_ledger` (shared by `SP-T` and `SP-P`) to preserve exact study-qualified `donor_id` strings verbatim without normalization/folding.
- `src/bionexus/engine/integrate.py`: Implemented `assess_donor_overlap()` (`M-05`, retaining all samples and annotating `donor_id` and `shared_donor` in `sample_ledger.tsv`, recording `donor_overlap` and `M-05` rule version + limitation in `manifest.json`) and independent `validate_corrected_matrix()` (`B-05` structural post-check validator; no batch correction algorithm implemented or activated).
- `tests/unit/test_phase1_m05_m07_b05.py`: Added 19 focused synthetic P/N/E unit tests covering `M-05`, all four `M-07` branches (`none`, `partial`, `complete`, `not_applicable`), and `B-05`.

### 2. Independently Verified Test & Protection Evidence
- **Focused Phase 1 + engine tests (`pytest tests/unit/test_phase1_m05_m07_b05.py tests/unit/test_engine_project.py tests/unit/test_engine_spt.py tests/unit/test_engine_spp.py -v`):** **103 passed, 0 failed** (10.03s).
- **Full repository pytest suite (`$env:PYTHONPATH="D:\BioNexus\src"`, `pytest -q -rs -p no:cacheprovider`):** **987 passed, 4 skipped, 0 failed** (61.20s). Skips remain the 4 expected Windows platform skips (`chmod 000` ×2, `WinError 1314` symlink ×2).
- **End-to-end synthetic demo (`python -B scripts/run_demo.py`):** Exited `0`.
- **M1 AC8 coverage gate (`python -B scripts/coverage_report.py`):** Exited `0` (`AC8 overall: PASS`).
- **Protected T1.7 & frozen `F01`–`F31` fixtures:** `git diff --name-status 63df4c0..HEAD -- src/bionexus/metadata.py src/bionexus/duplicates.py tests/unit/test_metadata.py tests/unit/test_duplicates.py tests/integration/fixtures/` empty; recomputed SHA-256 hashes verified unchanged (`metadata.py = 9F6315...`, `duplicates.py = C94E79...`, `test_metadata.py = 5A75D5...`, `test_duplicates.py = 8A3F2F...`).
- **Governance boundaries preserved:** No real `A3`/`A5` datasets accessed; no batch correction (`B-03`/`B-04`) implemented or activated; all `ACCEPT-GATED` and `CONDITIONAL` rules remain disabled by default.


## 2026-12-07 | Phase 2 Completion (`J-01` T/Q/J Grading & `J-03` L1–L6 Material Limitations)

**Independently implemented and verified on branch `implementation/m1-intake` using synthetic fixtures only, strictly within Owner Phase 2 conditions.**

### 1. Files Modified / Created (Zero Protected Files Touched)
- `src/bionexus/engine/integrate.py`: Added canonical `J03_CATALOGUE` (`L1`–`L6`), `build_group_ledger_preview()`, `grade_j01()`, and `build_j03_limitations()`; wired `"j01_grades"`, `"j03_limitations"`, and `"J-03"` into `groups/<gid>/manifest.json` and `integrate_group()` return summary.
- `src/bionexus/engine/compat.py`: Extended `PairAssessment` (`j01_grades`, `j03_limitations`) and `assess_pair()` without altering `combine_outcomes()` (`J-04`) or `GATE_STATES`.
- `src/bionexus/engine/run.py`: Attached `j01_grades` and `j03_limitations` to planned groups in `groups.json` (both `assess` and `integrate` modes) and rendered `J-01` and coded `J-03` (`L1`–`L6`, marked `pending_od4_supervisor_review`) sections in `report.md`.
- `src/bionexus/engine/export.py`: Rendered `J-01 (T / Q / J)` columns and structured `J-03` L1–L6 table (with explicit `pending_od4_supervisor_review` status) in XSS-escaped `render_html()`.
- `tests/unit/test_phase2_j01_j03.py`: Added 4 comprehensive synthetic tests covering `T`/`Q`/`J` separation (`Q=conditional` keeping `J=suitable`), strict distinction between `overlap_detected`, `no_overlap_detected`, and `not_assessed` in both `J-01` and `J-03.L3`, all six `L1`–`L6` categories, `J-04` gate invariance, determinism, cross-format JSON/Markdown/HTML consistency, XSS escaping, `verify_run`, `export_bundle`, and `verify_bundle`.

### 2. Design Decisions & Governance Compliance
- **Conceptually separate `T` / `Q` / `J` grades:** `T` reflects technical/structural admissibility (`compatible` / `conditional` / `needs_review` / `incompatible`); `Q` reflects quantitative/methodological comparability (`high` / `conditional` / `not_assessable` / `incompatible`); `J` reflects joint statistical inference suitability (`suitable` / `limited` / `not_suitable`), determined by integration gate, `M-07` study–condition structure, and `M-05` detected donor overlap (never forced to `limited` by `Q=conditional` or `M-05=not_assessed`).
- **`J-03` L1–L6 catalogue status:** All six categories (`L1`–`L6`) are implemented deterministically and explicitly tagged `catalogue_validation_status: "pending_od4_supervisor_review"` until `OD-4` supervisor review closes (`I-02`).

### 3. Independently Verified Test & Protection Evidence
- **Focused Phase 2 tests (`pytest tests/unit/test_phase2_j01_j03.py tests/unit/test_engine_export.py tests/unit/test_engine_project.py tests/unit/test_cli_v1.py -v`):** **44 passed, 0 failed** (15.07s).
- **Full pytest suite (`$env:PYTHONPATH="D:\BioNexus\src"`, `pytest -q -rs -p no:cacheprovider`):** **991 passed, 4 skipped, 0 failed** (62.61s). Skips remain the 4 expected Windows platform skips (`chmod 000` ×2, `WinError 1314` symlink ×2).
- **End-to-end demo (`python -B scripts/run_demo.py`):** Exited `0`.
- **M1 AC8 coverage gate (`python -B scripts/coverage_report.py`):** Exited `0` (`AC8 overall: PASS`).
- **Protected T1.7, frozen `F01`–`F31`, baseline docs, and `rules_register.json`:** Zero modifications during Phase 2 (`git diff fb029c9..HEAD` untouched; protected T1.7 hashes match `metadata.py = 9F6315...`, `duplicates.py = C94E79...`, `test_metadata.py = 5A75D5...`, `test_duplicates.py = 8A3F2F...`).


## 2026-12-07 | Phase 3 Completion (Uncorrected `SP-C` Exact `int64` Integration & 25-Rule `ACCEPT_M1` Coverage Gate)

**Independently implemented and verified on branch `implementation/m1-intake` using synthetic fixtures only, incorporating Owner's mandatory exact-integer preservation correction.**

### 1. Files Modified / Created (Zero Protected Files Touched)
- `src/bionexus/engine/model.py`: Added `SPC_REPRESENTATIONS = {"counts": "R1"}`.
- `src/bionexus/engine/parse.py`: Added `INT64_MAX`, `ParsedIntegerMatrix`, `exact_int64_sum()` (Python-`int` overflow-checked summation), strict text-to-Python-`int` parser `read_integer_matrix()` (validates exact ASCII non-negative integer tokens without `float64` coercion, rejecting negatives, `-0`, decimals including `.0`, scientific notation, empty tokens, malformed strings, and values `> INT64_MAX`), and `write_integer_matrix()` (rejects floats/bools/negatives/`> INT64_MAX` and writes exact integer tokens).
- `src/bionexus/engine/spc.py`: Added `prepare_spc_study()` and `_n03_int64_ladder()` enforcing R1 raw integer counts admissibility, `R-02` citation checks, `T-07` refusals (`TPM`, `RPKM`, `FPKM`, `FPKM-UQ`, `estimated_counts`, `CPM`/`TMM`/`DESeq2`/`UQ`, `quantile`/`gene_specific`/`RUV`/`ComBat`/`ComBat-seq`/`VST`/`rlog`), `R-06` NA exclusion without imputation, `exact_int64_sum()` overflow blocking, `N-01`/`N-02`/`N-05` gene mapping, and exact `int64` matrix retention without closure, scaling, or log transform.
- `src/bionexus/engine/integrate.py`: Added `SPC_STANDING_LIMITATIONS`, `SPACE_VALUE["SP-C"]`, `SP-C` validation in `group_space()`, exact `int64` `build_group()` and `recompute_from_sources()`, `integrate_group()` `write_integer_matrix()` + `V-01` exact `int64` round-trip verification + non-applicable `offset_sensitivity.json`, and `SP-C` `L4`/`L6` entries in `build_j03_limitations()`.
- `src/bionexus/engine/run.py`, `src/bionexus/engine/project.py`, `src/bionexus/web.py`: Wired `SP-C` across project loading (rejecting `offset_c_T` / `offset_c_P` on `SP-C`), CLI/project execution, Markdown reporting, and Web UI (`SP-C` selector and API execution without offsets).
- `scripts/coverage_report.py`: Preserved exact 15-rule M1 AC8 reporting (`m1_implemented`, `not_scheduled_in_M1`, `ac8_pass`, `tests/integration/test_intake.py::test_coverage_report_script_ac8` untouched) while adding full 25-rule `ACCEPT_M1` tracking (`v1_all_accept_m1`, `v1_accept_m1_count = 25`, `v1_accept_m1_pass`, failing exit `1` if any of the 25 rules lacks `P`, `N`, or `E`).
- `tests/unit/test_engine_project.py`: Updated invalid-space check at line 148 to `"SP-X"` (`must be 'SP-T', 'SP-P', or 'SP-C'`).
- `tests/unit/test_phase3_spc_and_coverage.py`: Added 63 synthetic tests covering exact `int64` preservation beyond float64 precision (`9007199254740993`, `9007199254740995`), `N-03` exact `int64` sums, `R-06` NA exclusion, `INT64_MAX + 1` / summation overflow rejection, malformed/negative/`-0`/decimal/`.0`/empty/unsupported representation refusals, offset rejection, CLI & Web backend end-to-end `SP-C` runs, disabled gated rules (`B-01`–`B-04`, `R-03`, `R-04`, `T-04`, `T-05`), genuine `P`/`N`/`E` coverage for all 10 post-M1 `ACCEPT_M1` rules (`M-05`, `M-06`, `M-07`, `N-05`, `T-07`, `B-05`, `J-01`, `J-02`, `J-03`, `V-01`), and `coverage_report.py --json` validation.
- `README.md`: Updated supported spaces and known limitations to document uncorrected `SP-C` raw integer counts while keeping ComBat-seq / `B-01`–`B-04` documented as disabled.

### 2. Independently Verified Test & Protection Evidence
- **Focused Phase 3 suite (`pytest tests/unit/test_phase3_spc_and_coverage.py -q`):** **63 passed, 0 failed** (3.59s).
- **Full repository pytest suite (`$env:PYTHONPATH="D:\BioNexus\src"`, `pytest -q -rs -p no:cacheprovider`):** **1054 passed, 4 skipped, 0 failed** (65.93s). The 4 skips remain the expected Windows platform skips (`chmod 000` ×2, `WinError 1314` symlink ×2).
- **Rule coverage verification (`python -B scripts/coverage_report.py` & `--json`):** Exited `0`; `AC8 overall (15 M1 rules): PASS`; `V1 ACCEPT_M1 overall (25 rules): PASS` (`P >= 1, N >= 1, E >= 1` for every `ACCEPT_M1` rule).
- **End-to-end demo (`python -B scripts/run_demo.py`):** Exited `0` (`verify_run_passed: true`, `verify_bundle_passed: true`, 27 input pins verified unchanged).
- **Protected T1.7 & frozen assets:** Protected SHA-256 hashes match baseline verbatim (`metadata.py = 9F6315EFA934A32F94171B5446E9AE1C12784BC4AC9AB0B6396A8407F631D7AA`, `duplicates.py = C94E7988EC52E565A7C52E5809DBC8DE21335ACA750BB4570CA0857A7626FDB2`, `test_metadata.py = 5A75D557292647CCF01ADEDFE469993F04C283804B0B25B72DFC809D1694A118`, `test_duplicates.py = 8A3F2FDDC3F0E505E8ECD47A5C2FF994BD12AF105D0C54B215E3FE4989E59DEB`); `tests/integration/fixtures/*`, `tests/integration/test_intake.py`, `src/bionexus/rules_register.json`, `BIONEXUS_V1_CONSOLIDATED_PLAN.md`, and `BIONEXUS_V1_RULE_CARDS.md` are unmodified (`git diff --name-only` empty).
- **Governance boundaries preserved:** Synthetic tests only; no `A3`/`A5` access; `B-01`–`B-04` (`ComBat-seq`), `R-03`, `R-04`, `T-04`, and `T-05` remain disabled in `rules_register.json`.


## 2026-12-07 | Phase 4 Completion (Gated `R-04`, `T-04`, `B-01`, `B-02` & Synthetic `E-UNIV` / `E-OFFSET`)

**Implemented on branch `implementation/m1-intake` strictly within Owner-approved Phase 4 scope (synthetic-only; zero gated/conditional rules activated; production default pipeline and `rules_register.json` unchanged).**

### 1. Implementation Notes (Agent-Implemented Modules & Tests)
- `src/bionexus/log_scale.py`: Implemented gated `R-04` (`assess_r04_log_evidence`) and `T-04` (`invert_t04_log_matrix`), each guarded by `RuleRegistry.require_enabled(...)` (`RuleDisabled` raised by default). Separates `c > 0` (`positive_offset`, checking `min_value >= log_b(c) - tol` and clamping `-1e-12` IEEE-754 cancellation) from `c = 0` (`zero_offset_strictly_positive`, rejecting any inverted `<= 0.0`, `NaN`, or `inf` without permitting `log(0)`), while treating minimum-value ties strictly as supporting evidence only (never inferring `base` or `offset`).
- `src/bionexus/batch.py`: Implemented gated `B-01` (`assess_b01_batch_diagnostics`) and `B-02` (`assess_b02_eligibility`), each guarded by `RuleRegistry.require_enabled(...)`.
  - **`B-01` PCA & diagnostics:** Explicitly transposes `genes x samples` input so samples are observations and genes are features, gene-centers across samples, decomposes the sample Gram matrix (`np.einsum` + pure-NumPy deterministic symmetric Jacobi eigensolver avoiding Windows MKL delay-load dependencies), enforces deterministic positive max-magnitude loading sign orientation, and computes PCA/RLE/ANOVA variance shares (`study` and `condition`) strictly as numbers without cut-offs or correction triggers.
  - **`B-02` Condition 6 governance:** Rejects bare booleans, dicts, and unregistered/forged `BatchRuleValidationEvidence` instances; production mode requires a registered `BatchRuleValidationEvidence` bound to a verified Decision Artifact (`is_verified_rule_activation`), `od1_approved`, `od4_approved`, `frozen`, `e_batch_passed`, `set_b_passed`, and enabled `B-03`/`B-04` in `RuleRegistry`. Synthetic tests simulate eligibility solely via registered `test_only_simulation=True` evidence opted in explicitly (`allow_test_validation_evidence=True`); `B-03` and `B-04` remain disabled and unexecuted.
- `src/bionexus/experiments.py` & `scripts/run_phase4_experiments.py`: Implemented deterministic synthetic-only `run_e_univ_synthetic()` (recovering CPM/TPM proportions across complete vs partial universes) and `run_e_offset_synthetic()` (reusing `bionexus.transforms.offset_sensitivity` across 4 expression regimes, explicitly marking `a3_a6_component_status: "deferred_outside_phase4_synthetic_only"` and `policy_status: "evidence_only_no_auto_rule_change"`).
- `tests/unit/test_phase4_gated_rules_and_experiments.py`: Added 14 synthetic P/N/E tests covering disabled-by-default `RuleDisabled` enforcement, `R-04` (`c > 0`, `c = 0`, missing docs, contradictions, underflow, `NaN`), `T-04` (exact recovery, `NaN` preservation, immutability, `c = 0` positivity), `B-01` (PCA/RLE/variance share, missing/single condition, non-finite rejection), `B-02` (all 6 eligibility conditions, individual condition failures, `[3, 1]` single-sample batch, `not_assessed` donors, forged/bool evidence rejection), and deterministic `E-UNIV` / `E-OFFSET` execution + CLI runner.

### 2. Independently Executed Verification Evidence
- **Focused Phase 4 suite (`pytest tests/unit/test_phase4_gated_rules_and_experiments.py -v`):** **14 passed, 0 failed** (1.74s).
- **Full repository pytest suite (`$env:PYTHONPATH="D:\BioNexus\src"`, `pytest -q -rs -p no:cacheprovider`):** **1068 passed, 4 skipped, 0 failed** (64.76s). The 4 skips remain the expected Windows platform skips (`chmod 000` ×2, `WinError 1314` symlink ×2).
- **Synthetic Phase 4 experiments CLI (`python -B scripts/run_phase4_experiments.py --out <scratch>`):** Exited `0`; deterministic `E-UNIV` reported lower RMSE for `study_own_universe` on both `T-01` (CPM) and `T-02` (TPM); `E-OFFSET` reported `a3_a6_component_status = "deferred_outside_phase4_synthetic_only"`.
- **Rule coverage report (`python -B scripts/coverage_report.py`):** Exited `0` (`AC8 overall (15 M1 rules): PASS`; `V1 ACCEPT_M1 overall (25 rules): PASS`).
- **End-to-end demo (`python -B scripts/run_demo.py`):** Exited `0` (`verify_run_passed: true`, `verify_bundle_passed: true`, 27 input pins unchanged).
- **Protected T1.7 & untouched production/baseline files:** Protected hashes match baseline verbatim (`metadata.py = 9F6315EFA934A32F94171B5446E9AE1C12784BC4AC9AB0B6396A8407F631D7AA`, `duplicates.py = C94E7988EC52E565A7C52E5809DBC8DE21335ACA750BB4570CA0857A7626FDB2`, `test_metadata.py = 5A75D557292647CCF01ADEDFE469993F04C283804B0B25B72DFC809D1694A118`, `test_duplicates.py = 8A3F2FDDC3F0E505E8ECD47A5C2FF994BD12AF105D0C54B215E3FE4989E59DEB`); `git diff --name-only` showed zero prior tracked files modified (`src/bionexus/rules_register.json`, `src/bionexus/engine/*`, `tests/integration/fixtures/*`, `tests/integration/test_intake.py`, `BIONEXUS_V1_CONSOLIDATED_PLAN.md`, and `BIONEXUS_V1_RULE_CARDS.md` all untouched).
- **Activation & dataset boundaries preserved:** No restricted real datasets (`A3`, `A5`, `A6`, Set B, Set U) accessed; `R-04`, `T-04`, `B-01`, `B-02`, `B-03`, `B-04`, `R-03`, and `T-05` remain disabled by default.


## 2026-12-07 | Phase 5A Completion (Isolated `B-03`/`B-04` Interfaces, Synthetic `E-BATCH`, & Read-Only Pre-Freeze Verifier)

**Implemented in working tree on branch `implementation/m1-intake` (`HEAD fa121274ab8f1580e5d7a9ce49f5ca79861f340d`) strictly within Owner-approved Phase 5A constraints (no commits, no pushes, zero rules activated, zero real datasets accessed).**

### 1. Implementation Summary (Agent-Implemented Code & Scripts)
- `src/bionexus/batch_correction.py`:
  - **`B-04` (`run_b04_combat_experimental`):** Disabled by default (`RuleRegistry.require_enabled("B-02")` & `"B-04"` raise `RuleDisabled`); requires explicit `synthetic_only_confirmed=True`, strict 1:1 matrix-column to included-ledger-sample bijection (`_validate_ledger_bijection`, failing closed before eligibility checks), `B-02` structural eligibility (`M-07 == "none"`, `M-05 == "no_overlap_detected"`, `MR-16`), and verified `BatchRuleValidationEvidence`; runs pure-NumPy parametric empirical Bayes ComBat using canonical `sva::ComBat` `n_samples` pooled variance denominator (retaining `dof >= 1` guard; no SciPy, R, or BLAS/LAPACK DLL dependencies); runs `B-05` `validate_corrected_matrix()` (discarding failed candidates); and always preserves `primary_matrix` uncorrected.
  - **`B-03` (`validate_b03_combat_seq_contract`):** Fail-closed contract interface ONLY (no negative-binomial solver, no R, no SciPy); disabled by default; validates `space == "SP-C"`, non-empty exact non-negative `int64` matrix (`0 <= v <= INT64_MAX`), strict 1:1 matrix-column to included-ledger-sample bijection, verified `B-02` eligibility, and `B-05` post-validation contract while always returning `solver_implemented: false`, `correction_executed: false`, and `secondary_matrix: None`.
- `src/bionexus/experiments.py` & `scripts/run_phase5_ebatch.py`: Added deterministic synthetic-only `run_e_batch_synthetic()` and companion CLI runner (`scripts/run_phase5_ebatch.py`), testing balanced unconfounded (`M-07 = none`), unbalanced unconfounded (`S1` 4 lesional / 2 normal vs `S2` 2 lesional / 4 normal against a batch-only centering baseline), confounded (`partial` / `complete`) refusals, `B-01` batch variance reduction, independent condition fold-change recovery / Spearman rank preservation, and `B-03` fail-closed `SP-C` contract checks (`policy_status: "evidence_only_no_auto_rule_change"`). Phase 4 `scripts/run_phase4_experiments.py` was not modified.
- `scripts/verify_v1_prefreeze.py`: Added strictly read-only V1 pre-freeze verification checker verifying tracked clean status separately (`tracked_clean_required_for_freeze: true`), reporting both directory-collapsed `untracked_status_entries` (`git status --short`) and expanded `untracked_files_expanded` (`git ls-files --others --exclude-standard`), protected T1.7 SHA-256 hashes, frozen `F01–F31` `expected_outcomes.sha256` & 31 fixture file hashes, `rules_register.json` disabled-by-default invariants, 15/15 AC8 & 25/25 `ACCEPT_M1` coverage gates, and disposable-temp-dir dual-run determinism across `SP-T`, `SP-P`, and `SP-C`, while reporting missing governance/freeze baselines as `NOT_VERIFIABLE` without inventing expected values.
- `tests/unit/test_phase5_ebatch_and_prefreeze.py`: Added 10 synthetic P/N/E, determinism, bijection, small-sample denominator, unbalanced `E-BATCH`, and pre-freeze verifier tests.

### 2. Independently Executed Verification Evidence (Run Directly in This Workspace)
- **Focused Phase 5A suite (`PYTHONPATH=src python -B -m pytest -p no:cacheprovider tests/unit/test_phase5_ebatch_and_prefreeze.py -v`):** Exit `0` (**10 passed, 0 failed**, `5.24s`).
- **Full repository pytest suite (`PYTHONPATH=src python -B -m pytest -p no:cacheprovider -q`):** Exit `0` (**1078 passed, 4 skipped, 0 failed**, `72.08s`). The 4 skips remain the expected Windows platform skips (`chmod 000` ×2, `WinError 1314` symlink ×2).
- **Synthetic `E-BATCH` CLI (`PYTHONPATH=src python -B scripts/run_phase5_ebatch.py --out <scratch>`):** Exit `0`; balanced unconfounded `M-07 = none` reduced `B-01` `total_variance_share_study` from `0.745400` to `0.000508` with condition fold-change Spearman `0.918591`; unbalanced unconfounded (`S1` 4L/2N vs `S2` 2L/4N) achieved lower fold-change MAE (`0.142181`) than batch-only centering baseline (`0.154566`); `confounded_m07_partial` and `confounded_m07_complete` both refused execution (`correction_executed: false`); `b03_solver_implemented: false`.
- **Read-only pre-freeze checker (`PYTHONPATH=src python -B scripts/verify_v1_prefreeze.py --json`):** Exit `0` (`technical_prefreeze_pass: true`; `protected_t17: PASS`; `frozen_fixtures_f01_f31: PASS` across `31` fixtures, canonical SHA-256 `24c257f3b3395f5435353057f2e74bae3cc8a712a683fbe7aa1a887155fcba0b`; `rule_register: PASS`, SHA-256 `737dd092e017fb1a86440c4b74442bb4ae48d3543a792d62e34aa57fe91f9c82`; `coverage_gates: PASS`; `dual_run_reproducibility: PASS` for `SP-T`, `SP-P`, and `SP-C`; `tracked_clean_required_for_freeze: true`; `not_verifiable_items` listed cleanly for unsigned governance/freeze artifacts).
- **Rule coverage report (`PYTHONPATH=src python -B scripts/coverage_report.py`):** Exit `0` (`AC8 overall (15 M1 rules): PASS`; `V1 ACCEPT_M1 overall (25 rules): PASS`).
- **End-to-end synthetic demo (`PYTHONPATH=src python -B scripts/run_demo.py`):** Exit `0` (`verify_run_passed: true`, `verify_bundle_passed: true`, `27` inputs verified unchanged).
- **Protected files & boundaries:** `metadata.py`, `duplicates.py`, `test_metadata.py`, `test_duplicates.py`, `rules_register.json`, `tests/integration/fixtures/*`, `tests/integration/test_intake.py`, production `src/bionexus/engine/*`, `web.py`, `cli.py`, and pre-existing untracked files untouched; zero commits or pushes performed; zero restricted real datasets (`A3`, `A5`, `A6`, Set B, Set U) accessed.


## 2026-12-07 | Phase 5B Completion (V1 Governance Manifest, Set B Preregistration, Lockfiles, & Verifier Integration)

**Implemented in working tree on branch `implementation/m1-intake` (`HEAD 5119431822c9e4d9185699e119081e7130810907`) under delegated V1-scope execution authority (no commits, no pushes, zero rules activated, zero external approvals fabricated, zero restricted datasets opened).**

### 1. Files Created / Modified
- `V1_GOVERNANCE_DECISIONS.json` & `V1_GOVERNANCE_DECISIONS.sha256` (`canonical SHA-256: 8dc751038bd74c65523c616ef6965619ca949e1646c73a13c2ec217fe0c14646`): Records conservative V1 dispositions (`OD-1` deferred keeping `B-02`–`B-04` disabled; `R-03` and `T-05` formally deferred per Plan §3.4 M2/M3 deadlines; `B-03` fail-closed contract-only; `E-UNIV`/`E-OFFSET` synthetic evidence recorded without mutating defaults) while explicitly keeping external approvals (`OD-3` Owner accession record, `OD-4` Supervisor review / `J-03` freeze) honestly marked pending with `approved_by: null`.
- `SET_B_PREREGISTRATION.json` & `SET_B_PREREGISTRATION.sha256` (`canonical SHA-256: b4fe884c9ea4fe9bad9f80a1521307330a5dd4347f994074d057dec102bc3374`): Hash-locked metadata-only Set B preregistration policy (`data_access_status: "metadata_policy_only_no_datasets_opened"`) defining `B_main`/`B_reserve` evaluate-once pools, required role slots, Set `U` / Set `A` string-exclusion rules, and quantitative/structural acceptance criteria.
- `rules_register.sha256` (`737dd092e017fb1a86440c4b74442bb4ae48d3543a792d62e34aa57fe91f9c82`): Exact SHA-256 lockfile pinning unmodified `src/bionexus/rules_register.json`.
- `scripts/verify_v1_prefreeze.py`: Added strictly read-only verification (`check_canonical_lockfile`, `check_governance_manifest`, `check_set_b_preregistration`) verifying all three lockfiles without writing or repairing any file, while explicitly separating `external_pending_approvals` from `not_verifiable_items` (`v1_0_freeze_tag`).
- `tests/unit/test_phase5b_governance_prefreeze.py`: Added P/N/E tests covering valid lockfile verification, 1-byte tamper fail-closed checks, missing decision checks, non-creation of missing lockfiles, and unchanged disabled-by-default rules.

### 2. Independently Executed Verification Evidence (Run Directly in This Workspace)
- **Focused Phase 5B + 5A tests (`PYTHONPATH=src python -B -m pytest -p no:cacheprovider tests/unit/test_phase5b_governance_prefreeze.py tests/unit/test_phase5_ebatch_and_prefreeze.py -v`):** Exit `0` (**13 passed, 0 failed**, `14.87s`).
- **Full repository pytest suite (`PYTHONPATH=src python -B -m pytest -p no:cacheprovider -q`):** Exit `0` (**1081 passed, 4 skipped, 0 failed**, `80.97s`; the 4 skips remain the expected Windows `chmod 000` and symlink skips).
- **Rule coverage gates (`PYTHONPATH=src python -B scripts/coverage_report.py`):** Exit `0` (`AC8 overall (15 M1 rules): PASS`; `V1 ACCEPT_M1 overall (25 rules): PASS`).
- **Read-only pre-freeze verifier (`PYTHONPATH=src python -B scripts/verify_v1_prefreeze.py --json`):** Exit `0` (`technical_prefreeze_pass: true`; `protected_t17: PASS`; `frozen_fixtures_f01_f31: PASS`; `rule_register: PASS`, `external_lockfile_status: PASS`; `governance_manifest: PASS`; `set_b_preregistration: PASS`; `dual_run_reproducibility: PASS` across `SP-T`, `SP-P`, `SP-C`; `external_pending_approvals: ["od3_unseen_accession_resolution", "od4_supervisor_review_and_j03_freeze"]`; `not_verifiable_items: ["v1_0_freeze_tag"]`).
- **End-to-end synthetic demo (`PYTHONPATH=src python -B scripts/run_demo.py`):** Exit `0` (`verify_run_passed: true`, `verify_bundle_passed: true`, `27` input pins unchanged).
- **External pending dependencies preserved honestly:** `OD-3` (external Owner record confirming `U` accession resolution), `OD-4` (external Supervisor review of `T-*`, `B-*`, and `J-03` freeze), and V1.0 freeze tagging (Phase 5C) remain unfabricated external prerequisites. Protected T1.7 files, `rules_register.json`, `F01–F31` fixtures, `tests/integration/test_intake.py`, baseline docs, production engine, and all pre-existing untracked artifacts remain untouched.

### 3. Phase 5B Targeted Hardening (Post-Review Fixes Before Commit)
- **Resolved Review Findings (`scripts/verify_v1_prefreeze.py`, `tests/unit/test_phase5b_governance_prefreeze.py`):**
  - **`MEDIUM-1`:** Caught `OSError`, `UnicodeDecodeError`, and `json.JSONDecodeError` across lockfiles and `rules_register.json`; rejected symlinks (`is_symlink()`) and resolved paths escaping `repo_root` (`_validate_repo_path`); enforced strict lowercase 64-char SHA-256 hex format (`^[0-9a-f]{64}$`).
  - **`MEDIUM-2`:** Fixed `_check_governance_baselines` so `OD-3`/`OD-4` remain `PENDING_EXTERNAL` only when genuinely pending and can transition to `PASS` once signed external approval is recorded; validated `bionexus.v1_governance_decisions.v1` schema, `dict` decision entries, non-empty `approved_by` on any `approved` status, and zero fabricated approvals.
  - **`MEDIUM-3`:** Validated `repo_root`'s `src/bionexus/rules_register.json` schema/status map directly (catching rule promotions to `ACCEPT_M1` or explicit enable flags in isolated checkouts) alongside runtime `RuleRegistry()` default checks.
  - **`LOW-1` & `LOW-2`:** Enforced `bionexus.set_b_preregistration.v1` schema, `B_main`/`B_reserve` `evaluation_limit == 1` (non-boolean), and `tuning_permitted is False`; added negative tests covering malformed JSON, non-UTF-8 raw bytes, bad hex digests, missing `.json` with existing lockfile, non-dict decisions, unsigned approvals, valid approval transition, `repo_root` rule promotion, Set B constraint tampering, path containment (`PASS`), and OS symlink rejection (`SKIP` on Windows without symlink privilege).
- **Post-Hardening Independently Executed Verification:**
  - **Focused Phase 5B tests (`PYTHONPATH=src python -B -m pytest -p no:cacheprovider tests/unit/test_phase5b_governance_prefreeze.py -v`):** Exit `0` (**7 passed, 1 skipped**, `20.08s`; 1 OS symlink skip).
  - **Full repository pytest suite (`PYTHONPATH=src python -B -m pytest -p no:cacheprovider -q`):** Exit `0` (**1085 passed, 5 skipped, 0 failed**, `106.69s`; executed outside sandbox network/junction block for loopback Web UI server & Windows NTFS junction tests; 5 skips are OS permission/symlink checks).
  - **Rule coverage gates (`PYTHONPATH=src python -B scripts/coverage_report.py --json`):** Exit `0` (`ac8_pass: true` across 15 M1 rules; `v1_accept_m1_pass: true` across 25 rules).
  - **Read-only pre-freeze verifier (`PYTHONPATH=src python -B scripts/verify_v1_prefreeze.py --json`):** Exit `0` (`technical_prefreeze_pass: true`; `protected_t17: PASS`; `frozen_fixtures_f01_f31: PASS`; `rule_register: PASS`, `external_lockfile_status: PASS`; `governance_manifest: PASS`; `set_b_preregistration: PASS`; `dual_run_reproducibility: PASS`; `external_pending_approvals: ["od3_unseen_accession_resolution", "od4_supervisor_review_and_j03_freeze"]`; `not_verifiable_items: ["v1_0_freeze_tag"]`).
  - **Synthetic end-to-end demo (`PYTHONPATH=src python -B scripts/run_demo.py`):** Exit `0` (`verify_run_passed: true`, `verify_bundle_passed: true`, `27` input pins unchanged).


## 2026-12-07 | Phase 5C Freeze & Release-Readiness Assessment (No Tag Created)

**Audited on branch `implementation/m1-intake` (Phase 5B committed `HEAD 975244b3b6ab7073e2427a1cac4c9a03ee078f28`) under delegated V1-scope authority. Zero tags created, zero commits pushed, zero rules activated, zero external approvals fabricated, zero restricted datasets accessed.**

### 1. V1.0 Freeze Prerequisite Audit (`BIONEXUS_V1_CONSOLIDATED_PLAN.md` Alignment)
- **Technical Prerequisites (`PASS` on committed `975244b`):**
  - Tracked working tree clean on commit `975244b` (`freeze_working_tree_ready: true` prior to Phase 5C doc updates).
  - Protected T1.7 SHA-256 baseline verified (`metadata.py`, `duplicates.py`, `test_metadata.py`, `test_duplicates.py`: all `PASS`).
  - Frozen `F01`–`F31` fixtures verified (`31/31` files and `expected_outcomes.sha256` `24c257f3b3395f5435353057f2e74bae3cc8a712a683fbe7aa1a887155fcba0b` exact match).
  - Coverage gates satisfied (`15/15` AC8 M1 rules and `25/25` `ACCEPT_M1` rules with `P >= 1, N >= 1, E >= 1`).
  - Dual-run determinism verified (`SP-T`, `SP-P`, `SP-C` identical SHA-256 matrices + `verify_run: true`).
  - Full test suite (`1085 passed, 5 skipped`, where skips are POSIX `chmod 000` ×2 and Windows `WinError 1314` symlink ×3), CLI `--help` (`exit 0`), and `run_demo.py` (`exit 0`, `27` input pins unchanged) verified.
- **Scientific Prerequisites (`PASS`):**
  - `src/bionexus/rules_register.json` unmodified and SHA-256 locked (`737dd092e017fb1a86440c4b74442bb4ae48d3543a792d62e34aa57fe91f9c82`); all 12 `ACCEPT_GATED` and 2 `CONDITIONAL` rules remain disabled by default.
  - `R-03` (M2 deadline) and `T-05` (M3 deadline) formally deferred for V1 (`Plan §3.4`); `B-02`–`B-04` and `B-03` ComBat-seq fail-closed contract remain disabled by default.
  - Zero restricted real datasets (`data/raw/`, `A3`, `A5`, `A6`, Set B, Set `U` accessions `GSE52471`/`GSE121212`/`GSE205748`) tracked in Git (`git ls-files`) or opened.
- **Governance Prerequisites (External Dependencies Isolated):**
  - Signed-manifest lockfiles verified (`V1_GOVERNANCE_DECISIONS.sha256` `8dc75103...`; `SET_B_PREREGISTRATION.sha256` `b4fe884c...`).
  - **`OD-4` (External Supervisor review of `T-*`/`B-*` and formal `J-03` L1–L6 freeze, `DR-13` / `Plan §7` line 393): HARD FREEZE BLOCKER** before applying the official `v1.0.0` release tag (`Plan §3`: required before M4 freeze; `J-03` explicitly retains `pending_od4_supervisor_review` until signed).
  - **`OD-3` (External Owner resolution of conflicting Stage 1 / Set `U` accession, `DR-12` / `Plan §7` lines 393 & 401): NOT A V1.0 FREEZE BLOCKER** (required before M5 Set B selection/evaluation; conservatively kept excluded in locked `U`).
- **Documentation & Packaging Release Integrity (`PASS`):**
  - `README.md` updated to document `scripts/verify_v1_prefreeze.py --json` and accurate Windows skip count (`5 expected skips`: 2 `chmod 000` + 3 symlink).
  - `pyproject.toml` restricts build targets to `packages = ["bionexus", "bionexus.engine"]` + `rules_register.json`; `git ls-files --others` confirms **zero** untracked files inside `src/` or `tests/`.
  - All 35 pre-existing untracked status entries (41 expanded files) preserved untouched; release wheels/sdists must be built from a clean `git archive` or fresh tagged clone so workspace notes/diffs never enter an sdist. Package version remains `"0.1.0"` until `OD-4` sign-off and freeze commit/tag authorization.

### 2. Independently Executed Phase 5C Verification (With `README.md` Updated)
- **Full repository pytest suite (`PYTHONPATH=src python -B -m pytest -p no:cacheprovider -q`):** Exit `0` (**1085 passed, 5 skipped, 0 failed**, `70.82s`; run with loopback/junction access outside sandbox).
- **Rule coverage gates (`PYTHONPATH=src python -B scripts/coverage_report.py --json`):** Exit `0` (`ac8_pass: true`; `v1_accept_m1_count: 25`; `v1_accept_m1_pass: true`).
- **End-to-end synthetic demo (`PYTHONPATH=src python -B scripts/run_demo.py`):** Exit `0` (`verify_run_passed: true`; `verify_bundle_passed: true`; `inputs_verified_unchanged: 27`).
- **CLI entrypoint (`PYTHONPATH=src python -B -m bionexus.cli --help`):** Exit `0`.

### 3. Exact Freeze Target & Remaining Steps for Official `v1.0.0` Release
- **Current verified technical code/governance baseline commit:** `975244b3b6ab7073e2427a1cac4c9a03ee078f28` (`Phase 5B: governance manifest, Set B preregistration, and pre-freeze verification`).
- **Recommended `v1.0.0` tag sequence (only after external `OD-4` closes):**
  1. Commit the Phase 5C documentation updates (`README.md`, `BIONEXUS_RECORD.md`).
  2. Record external Supervisor `OD-4` sign-off in `V1_GOVERNANCE_DECISIONS.json` (+ `.sha256`), clear `J-03`'s `pending_od4_supervisor_review` tag if authorized, and bump `version = "1.0.0"` in `pyproject.toml` / `src/bionexus/__init__.py` as the release commit.
  3. Confirm `verify_v1_prefreeze.py --json` reports `tracked_clean: true`, `od4_supervisor_review_and_j03_freeze: "PASS"`, and all technical checks `"PASS"`, then create and verify the annotated Git tag on that release commit.
- **OD-4 Supervisor Review Package Prepared (`OD4_SUPERVISOR_REVIEW_PACKAGE.md`):** Consolidates `T-01`–`T-07`, `B-01`–`B-06`, `J-03` (`L1`–`L6`), `DR-13` approval criteria, supporting evidence links, scientific limitations, and separate `OD-3` tracking (`M5` dependency, non-blocking for freeze). **`OD-4` remains `PENDING_EXTERNAL` (`approved_by: null`); no tags, commits, pushes, or version bumps performed.**


## 2026-12-07 | Interactive 8-Page Web Application, Zero-Dependency Excel Export, & Public Real-Data Validation

**Implemented in working tree without modifying protected T1.7 files, `rules_register.json`, frozen `F01–F31` fixtures, governance lockfiles, or pre-existing untracked artifacts. Zero commits, tags, pushes, or version bumps performed; `OD-4` and `OD-3` remain `PENDING_EXTERNAL` (`approved_by: null`); gated/deferred rules remain disabled by default.**

### 1. Product, UI, & Export Capabilities Added
- **Zero-Dependency OOXML Excel Exporter (`src/bionexus/engine/xlsx_export.py`, `bionexus export-xlsx`):** Generates verified multi-sheet `.xlsx` workbooks (`Summary`, `Integrated_Matrix` only when integrated, `Sample_Metadata`, `Dataset_Manifest`, `Compatibility`, `Warnings`, `Transformations`, `Validation`) with midnight-navy frozen headers, readable widths, exact full-precision numbers, `> 2^53` `SP-C` `int64` inline-string preservation, self-verification (`verify_xlsx`), and fail-closed `verify_run`/symlink/junction/overwrite guards.
- **8-Page Interactive Web Application (`src/bionexus/web_ui.py` & `src/bionexus/web.py`):** Implemented separated workflow pages (**Overview**, **Matrix Intake**, **Metadata Intake**, **Compatibility Assessment**, **Transformation & Preparation**, **Integration Workspace**, **Results & Interpretation**, **Export & Downloads**) with drag-and-drop uploads, `/api/rules-status`, `/api/sessions/<sid>/studies/<id>/preview`, `/api/sessions/<sid>/runs/<rid>/results`, `/api/sessions/<sid>/runs/<rid>/export-xlsx`, `/workbook.xlsx` (HTTP `409` tamper check), and `/files/<artifact>` downloads, preserving server-side `real`/`synthetic` origin tracking and positive-first explainability.
- **Large-Matrix Performance Fix (`src/bionexus/engine/integrate.py`):** Cached `runs[s].genes` locally in `build_group()` (`study_genes`) after public real-data runs exposed an $O(G^2)$ set-rebuild hotspot on 26,906-gene human presence tables (`>4 min` reduced to `28s` total across all real-data scenarios, zero scientific behavior changed).

### 2. Synthetic vs. Public Real-Data Verification Evidence
- **Synthetic Suite (`PYTHONPATH=src python -B -m pytest -p no:cacheprovider -q`):** Exit `0` (**1089 passed, 5 skipped, 0 failed**, `65.05s`; includes new `tests/unit/test_xlsx_export.py` ×3 and expanded `tests/integration/test_web_ui.py` ×6; 5 skips remain OS `chmod`/`os.symlink` platform checks).
- **Public Human Bulk RNA-Seq Real-Data Validation (`scripts/run_real_data_validation.py`, `REAL_DATA_VALIDATION_REPORT.md`):** Retrieved unmodified public GEO FTP datasets outside restricted `A1–A6`, `U1–U3`, and Set B (`Human.GRCh38.p13.annot.tsv.gz`, `GSE207202` NSCLC H1975 n=12, `GSE259344` NSCLC H2009 n=9, `GSE243175` blood macrophage TPM n=7) under gitignored `data/real_validation/`:
  - **Scenario 1 (`SP-T` & `SP-C` Cross-Study Integration):** `GSE207202 | GSE259344` -> `compatible_with_warnings` (`J-01`: `T=conditional, Q=conditional, J=suitable`), **26,896 shared genes × 21 samples**, `V-01 validation_passed: true`, `verify_run: true`, `verify_xlsx: true` (`8` sheets), `verify_bundle: true`, `raw_immutability_verified: true`.
  - **Scenario 2 (`requires_manual_review`):** Omitted quantifier evidence -> `requires_manual_review` with 3 ranked unlock questions.
  - **Scenario 3 (`incompatible`):** `GSE207202` (`lung`) vs `GSE243175` (`blood`) -> `incompatible` (`exit_code: 3`), zero integrated matrix produced.
- **Coverage, Demo, & Pre-Freeze Gates:** `coverage_report.py --json` (`15/15` AC8 & `25/25` `ACCEPT_M1`: `PASS`); `run_demo.py` (`exit 0`, `27` input pins unchanged); `verify_v1_prefreeze.py --json` (`technical_prefreeze_pass: true`, protected T1.7 `PASS`, `F01–F31` `PASS`, `rules_register.json` `PASS`).

### 3. Final Product QA, Authorization Refinement, & Browser Disclosure
- **Owner Authorization Boundary Refined ([`src/bionexus/engine/project.py`](src/bionexus/engine/project.py), [`src/bionexus/web.py`](src/bionexus/web.py)):** Separated ordinary user datasets (`data_class="user"`, allowed to run both `assess` and `integrate` without blocking legitimate user workflows) from governed real data (`data_class="real"`) and reserved project accessions (`_RESERVED_ACCESSIONS`: `A1–A6`, `U1–U3`, `data/raw/`), which continue enforcing explicit Owner authorization (`EXIT_UNAUTHORIZED` / HTTP `403 UNAUTHORIZED_REAL_DATA`). Uploading user datasets disguised as `"synthetic"` remains blocked (`HTTP 403 DATA_CLASS_MISCLASSIFICATION`).
- **Exclusions & Refresh Persistence Fixes ([`src/bionexus/engine/xlsx_export.py`](src/bionexus/engine/xlsx_export.py), [`src/bionexus/web_ui.py`](src/bionexus/web_ui.py)):** Fixed `exclusions.tsv` `item` field rendering in both the `Warnings` worksheet (`xlsx_export.py`) and Page 7 Exclusions table (`web_ui.py`), added `localStorage` (`bionexus_v1_session_id`, `bionexus_v1_page`) + hash reload persistence, cleared stale export panels on new sessions/runs, and updated upload/auth labels (`User Uploaded Data (Integration Ready)`).
- **Independent Real-Data & Excel QA (`GSE207202 + GSE259344`):** Verified all `9` raw GEO FTP SHA-256 digests, all `21` samples (`12` + `9`), `SP-T` (`26,896 × 21`, `[0.0, 13.20212382383046]`, clean-temp reproduction exact SHA-256 match `e327b09be94711c0cdf590be781fb4a7f92948a9d3d1169b427d1265b769766a`), `SP-C` (`26,896 × 21`, max `368,706`), all `7` `J-03` items, and `.xlsx` structure (`sc1_spt_workbook.xlsx` `8` sheets, `sc1_spc_workbook.xlsx` `8` sheets, `assess` workbook `7` sheets omitting `Integrated_Matrix`).
- **Automated Web UI, DOM/JS, & Verification Results:** Full suite after final code/test edits (`PYTHONPATH=src python -B -m pytest -p no:cacheprovider -q`): **`1089 passed, 5 skipped, 0 failed`** (`73.69s`, including `tests/integration/test_web_ui.py` `6 passed` and `tests/unit/test_xlsx_export.py` + `tests/unit/test_engine_project.py` `34 passed`); `coverage_report.py --json` (`15/15` AC8, `25/25` `ACCEPT_M1`: `PASS`); `run_demo.py` (`exit 0`, `verify_run_passed: true`, `verify_bundle_passed: true`, `inputs_verified_unchanged: 27`); DOM/JS static audit (`duplicate_ids: []`, `missing_handler_fns: []`, `missing_dom_ids: []`, `node --check` `PASS`). Live interactive Chrome browser rendering was **`BLOCKED`** on this host because Chrome DevTools remote debugging (`DevToolsActivePort`) was unavailable; `OD-4` and `OD-3` remain `PENDING_EXTERNAL` (`approved_by: null`).


## 2026-12-07 | Package 1 (`AMEND-V1-J02-0.3`) & Package 2 (Automated Discovery, UI Workflow, & Versioned Real-Data Re-Evaluation)

**Implemented in working tree under Owner approvals (`AMEND-V1-J02-0.3` and Package 2 Authorization). Protected T1.7 files, frozen `F01–F31` fixtures, `SET_B_PREREGISTRATION.json`, `OD4_SUPERVISOR_REVIEW_PACKAGE.md`, and all pre-existing raw/historical validation files remain untouched. `OD-3` and `OD-4` remain `PENDING_EXTERNAL` (`approved_by: null`); zero commits, tags, pushes, or version bumps performed.**

### 1. Package 1 (`AMEND-V1-J02-0.3`)
- **Governance & Rules (`src/bionexus/rules_register.json`, `rules_register.sha256`, `V1_GOVERNANCE_DECISIONS.json`, `V1_GOVERNANCE_DECISIONS.sha256`):** Advanced `J-02` `0.2 -> 0.3` (SHA-256 `9812b0aca36bd1401f4f6102f9195de90912af805f65fa95e44a6bb534aef40c`) and added Owner-approved `AMEND-V1-J02-0.3` (canonical JSON SHA-256 `caccfe73065d22caa6ce979f1cb92097e4cbe7d8434c04e166d4c2246eea029f`). Gated/deferred rules (`B-01`–`B-04`, `R-03`, `R-04`, `T-04`, `T-05`, `N-04`, `X-01`–`X-03`) remain disabled.
- **Engine Policy Implementation (`model.py`, `spt.py`, `j02.py`, `compat.py`, `integrate.py`):** Implemented 4-tier J-02 v0.3 missing-evidence handling (missing evidence never emits `PASS`; non-triggered gaps emit `LIMITATION`; essential/triggered scenarios escalate to `NEED_FACT` / `NEED_DECISION` / `BLOCKED`), filtered-TPM (`filtered_tpm_universe=True`) closure preservation, `R-05` 4-diagnostic evaluation, `M-01` `E3` scope blocking, `SP-P` `E1+E2` non-equivalence notice, `SP-C` 4-dimension counting-semantics checks, `M-03.biological_model` (`L5` for same-organ cell lines, `NEED_DECISION` when mixing primary tissue + cell line/organoid), `J-01 Q = uncontradicted_partial_evidence` separated from `evidence_completeness`, and `J-03 L6` non-biological-equivalence warning. Added `tests/unit/test_j02_v03_amendment.py` (`7` tests).

### 2. Package 2 (Automated Discovery, UI Integration, & Versioned Real-Data Re-Evaluation)
- **Project JSON Round-Trip (`src/bionexus/engine/project.py`):** Extended `_STUDY_KEYS` and `load_project()` with strict validation and pass-through for all optional Package 1 `StudyUpload` fields and `discovery_provenance`.
- **Universal Automated Discovery (`src/bionexus/engine/discovery/`):** Added `inspect.py` (namespace + 4-layer representation diagnostics + GEO/SRA accession & metadata column extraction), `references.py` (SHA-256-verified local human `Human.GRCh38.p13.annot.tsv.gz` catalog), `geo_sra.py` (`FORBIDDEN_ACCESSIONS` guard, CAPTCHA `unavailable_source_blocked` fail-closed, GEO `series_matrix` + SRA RunInfo `GSM->SRX->SRR` + SRA `efetch` XML `READ_SPEC` / `<Statistics><Read average=...>` verification, strict separation of `sra_run_coverage` vs `quantified_matrix_coverage` with `unverified_upstream_exclusion`), and `claim_builder.py` (AMEND-V1-J02-0.3 claim builder quarantining author `!Sample_data_processing` from NCBI-reprocessed matrices + focused **Additional Dataset Information** request generator). Updated `pyproject.toml` `packages`.
- **Web UI & API (`src/bionexus/web.py`, `src/bionexus/web_ui.py`):** Added `GET /api/references`, `POST /api/sessions/<sid>/select-reference`, `POST /api/sessions/<sid>/discover`, `POST /api/sessions/<sid>/additional-info`, automatic matrix/metadata upload inspection hints, Page 2 verified reference + auto-discovery panels, and Page 3/4 **Additional Dataset Information** cards.
- **Versioned Real-Data Re-Evaluation (`scripts/run_real_data_validation.py --v2`, `REAL_DATA_VALIDATION_REPORT.md` §5):** Preserved historical `sc1_*`/`sc2_*`/`sc3_*` runs while explicitly withdrawing the prior `_ncbi_j02_claims()` conclusion; re-ran using only universal `discovery/` + `AMEND-V1-J02-0.3` (`validation_results_v2_j02v03.json`):
  - Verified live official SRA XML mate structures: `GSE207202` `1 x 50 bp (SINGLE; SRA Run Statistics)` (`12/12`), `GSE259344` `2 x 150 bp (PAIRED; SRA Run Statistics)` (`9/9`), `GSE243175` `25 + 50 bp (PAIRED; SRA Run Statistics)` (`8/8` SRA vs `7/8` matrix with `GSM7780247` `unverified_upstream_exclusion`). `https://www.ncbi.nlm.nih.gov/geo/info/rnaseq_counts.html` recorded untouched as `unavailable_source_blocked` (reCAPTCHA).
  - Run A (`v2_j02v03_unadjudicated_assess`): honest `requires_manual_review` before user confirmation/adjudication.
  - Run B (`v2_j02v03_partial_spt_integrate`, `GSE207202` + `GSE259344` + `GSE243175` in `SP-T`): real partial integration (`GSE243175` excluded `incompatible`; `GSE207202+GSE259344` `26,896 × 21`, `V-01 PASS`, `verify_run`, `verify_xlsx` [`ee0a961c...`], `verify_bundle` [`52783c40...`], dual-run identical SHA-256 `e327b09be94711c0cdf590be781fb4a7f92948a9d3d1169b427d1265b769766a`; `Q=conditional` with `j02_limitation_count: 1` from `1×50 SINGLE` vs `2×150 PAIRED` bounded adjudication, while `BGISEQ-500 | cDNA` vs `Illumina NovaSeq 6000 | cDNA` remains a non-blocking `J-03 L4` limitation with `plausible_quantitative_impact: false`).
  - Run C (`v2_j02v03_spc_integrate`, `SP-C` exact `int64` on `GSE207202_raw_counts_GRCh38.p13_NCBI.tsv.gz` [`eeae4eb7...`] + `GSE259344_raw_counts_GRCh38.p13_NCBI.tsv.gz` [`6fb02807...`]): `26,896 × 21`, `V-01 PASS`, `verify_run`, `verify_xlsx` [`1d2b5545...`], `verify_bundle` [`8e157eb8...`], dual-run identical SHA-256 `5945b8094d941d356f64af1f15dfc6e020f561700e8ff053ec85dce6e4071437`.
- **Built-In Verified Default Human Reference (`src/bionexus/engine/discovery/references.py`, `src/bionexus/web.py`, `src/bionexus/web_ui.py`):** Added `ensure_default_human_reference()` pinning `Human.GRCh38.p13.annot.tsv.gz` (`expected_sha256: a0b6ff49b0851334c709edbd52ae9c80ae998d66d9a30185de364ffb4a59efea`, `assembly: GRCh38.p13`). Sessions automatically pin locally verified files or retrieve and SHA-256-verify from NCBI FTP before caching (`ReferenceVerificationError` fail-safe refusal on mismatch); UI transparently displays reference identity, assembly, annotation version, and `verified_sha256` status while placing custom/alternate reference upload under Advanced so ordinary users upload only 1 matrix + 1 metadata per study.
- **Ordinary-User End-to-End Real Browser Acceptance (`chrome.exe --headless=new --remote-debugging-port=9229`, session `s_adec091d6dac`, run `run_69191e4c`):** Executed clean workflow launching `python -B -m bionexus.cli ui --host 127.0.0.1 --port 8771 --workspace ... --no-open`, auto-pinning the SHA-256-verified default GRCh38.p13 reference without manual annotation upload, uploading 1 matrix + 1 metadata each for `GSE207202` and `GSE259344`, running automatic GEO/SRA discovery (`12/12` and `9/9`, `READ_SPEC` verified, author pipeline quarantined), inspecting all 3 **Additional Dataset Information** prompts (2 required `REPRESENTATION_CONFIRM`, 1 `NEED_DECISION` layout/read-length adjudication), verifying `assess` before (`requires_manual_review`) and after adjudication (`compatible_with_warnings`, `J-01`: `T=conditional, Q=conditional, J=suitable`), executing `SP-T` integration (`26,896 x 21`, matrix SHA-256 `e327b09be94711c0cdf590be781fb4a7f92948a9d3d1169b427d1265b769766a`, `exclusionsCount: 24739`), and downloading verified exports (`bionexus_run_69191e4c.xlsx` [`31866a5e828e3817c1fa3b0ccf7dd6f6e338ca79c43ed5b676b8d7da36cfb601`, `8` sheets, `6,277,162` bytes] and `bionexus_run_69191e4c_bundle.zip` [`192c06cb96ea610899e9e754ac1e4f4b5b7e8216e39e1ee5399ae7a543f28b99`, `15` members checked]). Fixed Page 7 `j03_limitations` group lookup in `src/bionexus/web_ui.py` (`renderResultsPage`, reading `res.groups.integrated[0].j03_limitations` before summary fallback) after visual Chrome inspection and re-verified all 6 screenshots + exports + original raw input SHA-256 immutability + fresh-install live NCBI FTP fetch (`4,417,321` bytes, `verified_sha256`), tampered-reference refusal, missing-evidence gate, and 3-study partial integration (`GSE207202+GSE259344` integrated while `GSE243175` blood remains `incompatible`).
- **Verification Results (independently executed after final code/test/record edits):** Full pytest suite (`PYTHONPATH=D:\BioNexus\src python -B -m pytest -p no:cacheprovider -q`, `BypassSandbox=true`): **`1105 passed, 5 skipped, 0 failed`** (`73.24s`; `tests/integration/test_web_ui.py` `9 passed`, `tests/unit/test_discovery.py` `6 passed`, `tests/unit/test_j02_v03_amendment.py` `7 passed`); DOM/JS static audit (`dup_ids=[]`, `missing_handlers=[]`, `node --check` `PASS`); `coverage_report.py --json` (`15/15` AC8, `25/25` `ACCEPT_M1`: `PASS`); `verify_v1_prefreeze.py --json` (`technical_prefreeze_pass: true`, protected T1.7 `PASS`, `F01–F31` `PASS`, `rule_register: PASS`, `governance_manifest: PASS`, `set_b_preregistration: PASS`).


## 2026-12-08 | Final Acceptance Policy Correction: Default Exploratory Purpose & Non-Blocking Missing Evidence

- **Owner-Approved Product Decision (`V1_GOVERNANCE_DECISIONS.json` / `.sha256` `632b11d7467611a530b8b58fe08fe15c22174637d456393293e153baab1eabd8`):** Recorded `OWNER-V1-DEFAULT-PURPOSE-AND-MISSING-EVIDENCE` (`approved_by: "Owner"`): every ordinary BioNexus V1 user operates under the default purpose **`Exploratory Analysis & Pattern Discovery`** without selecting or confirming a purpose (without expanding V1 into DE, Prediction, or Meta-analysis), and missing/unavailable evidence does not imply incompatibility. Protected T1.7 assets, frozen `F01–F31` fixtures, `rules_register.json`, `SET_B_PREREGISTRATION.json`, historical `sc1_*`–`sc3_*` runs, and external `OD-3`/`OD-4` `PENDING_EXTERNAL` boundaries remain untouched.
- **Agent-Reported Implementation Changes:**
  - `src/bionexus/engine/discovery/geo_sra.py`, `claim_builder.py`, `__init__.py`, `src/bionexus/web.py`, `src/bionexus/web_ui.py`: Added cryptographic `verify_ncbi_rnaseq_counts_scale()` (byte-for-byte SHA-256 verification against authoritative NCBI GEO `rnaseq_counts`, zero guessing from filenames or numbers); unverified uploads default to `"unknown"` / `"unavailable"` instead of heuristic `"TPM"` or mandatory `REPRESENTATION_CONFIRM` prompts; cross-study `library_layout`/`read_length` disparity evaluates as `"exploratory_limitation"` under `Exploratory Analysis & Pattern Discovery`; UI displays the active default purpose banner and refreshes study preview after auto-discovery (`runAutoDiscovery()`).
  - `src/bionexus/engine/model.py`, `spt.py`, `integrate.py`, `compat.py`, `src/bionexus/j02.py`: Added exploratory `"unknown": "R_UNK"` support in `SP-T` (preserving uploaded values verbatim with `R-02`/`R-05`/`J-02` `LIMITATION` + `V-01` `recompute_from_sources` checks while preserving strict `R1` raw count gating in `SP-C` and blocking on `scale_contradicted`, negative values, `E3`, or tissue mismatches) and non-blocking `exploratory_limitation` handling for sequencing layout/read-length disparities; updated `J-03 L6` to state the default `Exploratory Analysis & Pattern Discovery` scope explicitly.
  - Regression tests updated/added in `tests/unit/test_discovery.py`, `tests/unit/test_j02_v03_amendment.py`, and `tests/integration/test_web_ui.py`.
- **Independently Verified Execution & Real-Browser Results (after final code/test edits):**
  - Clean zero-confirmation real Chrome CDP run (`chrome.exe --headless=new --remote-debugging-port=9229`, session `s_01476e1dea18`, assess `run_7e5c9e8a`, integrate `run_f69a6817`): auto-pinned default GRCh38.p13 reference (`a0b6ff49...`), post-upload scale remained `unknown`/`unavailable`, GEO/SRA discovery cryptographically SHA-256-verified `TPM` (`source_verified`) and `1 x 50 bp SINGLE` vs `2 x 150 bp PAIRED` (`READ_SPEC` verified) with **0** `additional_info_requests`, direct `assess` returned `compatible_with_warnings` (`T=conditional, Q=conditional, J=suitable`), `SP-T` integration produced `26,896 × 21` (`V-01 PASS`, `matrix_sha256: e327b09be94711c0cdf590be781fb4a7f92948a9d3d1169b427d1265b769766a`, `exclusions: 24,739`, `15` `J-03` items), `verify_xlsx` passed (`bionexus_run_f69a6817.xlsx`, `6,277,326` bytes, `8` sheets, `SHA-256: 69b53ea81b28587c8b77b88aee6a682ce115a33a89f613957e91b368cd1d564c`), `verify_bundle` passed (`bionexus_run_f69a6817_bundle.zip`, `15` members checked, `SHA-256: ef6e7834ed7a251829abfce094c54ce198ce3e0ac168a31fd0db0f89433437c4`), and all 5 original input/reference SHA-256 hashes verified unchanged.
  - Post-edit DOM/JS check: `dup_ids: []`, `missing_handlers: []`, `node_rc: 0`. Full pytest suite (`PYTHONPATH=D:\BioNexus\src python -B -m pytest -p no:cacheprovider -q`, `BypassSandbox=true`): **`1108 passed, 5 skipped, 0 failed`** (`74.46s`).


## 2026-12-08 | Final V1 Governance Alignment, Engineering Fixes, Packaging & Multi-Space Real-Data Verification

**Executed in working tree with protected T1.7 assets, frozen `F01–F31` fixtures, `src/bionexus/rules_register.json`, `SET_B_PREREGISTRATION.json`, historical validation runs (`sc1_*`–`sc3_*`), and `A1–A6`/`U1–U3` untouched. Zero Git commits, pushes, tags, releases, or version bumps (`pyproject.toml` remains `0.1.0`). Batch correction (`B-01`–`B-04`) remains disabled.**

### 1. Governance Alignment & Pending-Gate Resolution
- **`V1_GOVERNANCE_DECISIONS.json` / `.sha256` (`0669b84727f22cacf3937453d8bdf527eb27478831beff5f92ec53ee5203d7f5`):** Recorded Owner-approved governance alignment (`OWNER-V1-GOVERNANCE-ALIGNMENT-2026-12-08`, `approved_by: "Owner"`): retired legacy `OD-4` (`status: "retired_as_v1_blocker_by_owner"`, `approved_by: null`, preserving `"historical_status": "pending_external_supervisor_review"`) and deferred `OD-3` post-V1 (`status: "deferred_post_v1_superseded_by_owner"`, `approved_by: null`, preserving `"historical_status": "pending_external_owner_record"`). Neither `OD-3` nor `OD-4` claims external approval.
- **Engine, UI, Export, & Pre-Freeze Alignment (`scripts/verify_v1_prefreeze.py`, `src/bionexus/engine/integrate.py`, `run.py`, `export.py`, `xlsx_export.py`, `src/bionexus/web_ui.py`):** Replaced stale `pending_od4_supervisor_review` / `OD-4 Pending Review` tags on V1 runs and exports with `catalogue_validation_status: "owner_approved_v1_active"` and `legacy_od4_status: "retired_as_v1_blocker_by_owner"` (UI pill `"V1 Policy: Owner-Approved Exploratory"`, badge `"Active V1 Catalogue"`); updated `verify_v1_prefreeze.py` `check_governance_manifest()` to report Owner-retired/deferred legacy gates cleanly (`status: "SUPERSEDED_BY_OWNER"`, `external_pending_approvals: []`). Updated `tests/unit/test_phase2_j01_j03.py`, `tests/unit/test_phase3_spc_and_coverage.py`, and `tests/unit/test_phase5b_governance_prefreeze.py`.

### 2. Engineering Fixes & Clean-Environment Packaging Verification
- **Gene Mapping & Default Reference Compatibility (`src/bionexus/engine/mapping.py`):** Added `_map_tsv_ensembl_or_symbol()` so `ensembl_gene` and `symbol` namespaces cleanly skip empty `EnsemblGeneID` cross-reference rows present in BioNexus's default NCBI table (`Human.GRCh38.p13.annot.tsv.gz`, `12,299` Entrez-only rows) while still rejecting any non-empty malformed or non-human Ensembl identifier.
- **`SP-P` / `SP-C` `"unknown"` Diagnostic Wording (`src/bionexus/engine/spp.py`, `src/bionexus/engine/spc.py`):** Explicitly refused `"unknown"` scale with `"declared representation 'unknown' is unverified/unavailable: not admissible to SP-P/SP-C"` instead of calling it length-normalized R4/R5.
- **`SP-P` Mixed-Scale `J-02 v0.3` Harmonization & NCBI `rnaseq_counts` Provenance (`src/bionexus/engine/compat.py`, `src/bionexus/j02.py`, `src/bionexus/engine/discovery/claim_builder.py`):** Added `spp_harmonized_mixed_scales` handling so mixed verified `SP-P` representations (`counts` + `estimated_counts` / `CPM` / `TMM` / `DESeq2` / `UQ`) and their differing quantification approaches evaluate as `Outcome.LIMITATION` (`plausible_quantitative_impact: True`, `implies_spc_compatibility: False`) instead of stalling as `NOT_ASSESSABLE`; populated source-verified `quantification_approach` for NCBI GEO `rnaseq_counts` studies. Added regression tests in `tests/unit/test_j02_v03_amendment.py`.
- **`README.md` Updated:** Replaced outdated pre-Package-2 CLI/JSON/governance descriptions with the implemented 8-page Web UI flow, ordinary-user upload & auto-discovery flow, default `Exploratory Analysis & Pattern Discovery` purpose, non-blocking missing-evidence policy, `data_class="user"` vs reserved `real` boundary, exports, and fresh-venv install instructions.
- **Fresh Virtual Environment Packaging (`fresh_venv`, `PYTHONPATH=""`):** Rebuilt and installed `bionexus-0.1.0-py3-none-any.whl` (`265,842` bytes, SHA-256 `32407fcd9e8ca9144e97947d4c5e5f58ccd9f8b84a4285db9dc7dbad8f3a9542`), verified `PYTHONPATH=""` module imports (`IMPORTS_OK 45`) and `bionexus.exe --help`, and verified `bionexus.exe ui --no-open` `/api/health` + auto-reference startup (`a0b6ff49...`).

### 3. Real-Data Validation Across All Spaces & Live Headless Chrome Scenarios
- **Real-Data `SP-P` Dual-Run Validation (`GSE207202` raw counts `R1`/`E1` + `GSE329205` Salmon `estimated_counts` `R2`/`E2`, cell line `NCI-H146`, `PAIRED 2x100 bp` verified via SRA `efetch` XML `PRJNA1458136`):** Dual-run deterministic (`rc1=0`, `rc2=0`, `verify_run` passed `13` outputs), **`26,900 × 18`**, `matrix_sha256: e33a6aad0baa6918fc472ebc8939125ecd4e38fc33271cf563b7a618f183cb04`, `V-01 PASS`, `J-01`: `T=conditional, Q=conditional, J=not_suitable` (`M-07=complete`, `implies_spc_compatibility=False`), `verify_xlsx: true` (`87bf16d896cdaf332b4781f4a23c6daf5e24630dee6bdb0ec986632dfe2aa224`), `verify_bundle: true` (`672c7bad862f4229dea9d22db47627eee96fd95fc472cec4fe2a28b307ad4f3d`, `15` members checked).
- **Live Headless Chrome CDP Verification (`chrome.exe --headless=new`, 3 clean sessions, all raw/derived input SHA-256 hashes unchanged):**
  - **`SP-C` (`run_817da2c4`, `GSE207202` + `GSE259344` raw counts):** `0` prompts, **`26,896 × 21` exact `int64`** (`min_val=0`), `V-01 PASS`, `matrix_sha256: 5945b8094d941d356f64af1f15dfc6e020f561700e8ff053ec85dce6e4071437`, `verify_xlsx: true` (`95c4e1af7b9118035e1013e48f32de54d2a640994e3ed9618d1287cd53c4f173`), `verify_bundle: true` (`301f33a22ae45fde662f66bfba4dcc8915ffb30fba5edf17259dd2d908d2055a`).
  - **3-Study Real Partial Integration (`run_7f9e0ce4`, `GSE207202` + `GSE259344` + `GSE243175` TPM):** `0` prompts; `GSE207202|GSE259344 = compatible_with_warnings`, `GSE207202|GSE243175 = incompatible`, `GSE243175|GSE259344 = incompatible`; integrated `G1` (`GSE207202+GSE259344`, `26,896 × 21`, `V-01 PASS`, `matrix_sha256: e327b09be94711c0cdf590be781fb4a7f92948a9d3d1169b427d1265b769766a`) with `GSE243175` excluded, `verify_xlsx: true` (`08d4beadb39e2d4999368cf6c295717c4bb4cbfc0c6f3eca3406cd3096f07f19`), `verify_bundle: true` (`6a16a7baa804bd9596ae6ebb831b489945b328f6945a74cabe8425a357cbb4ac`).
  - **`SP-T` Recheck + `Page.reload` Session Persistence + Page 8 `.zip` Bundle Reopen/Verify (`run_911f8324`, `s_da37bd8ea0b9`):** `0` prompts, `26,896 × 21`, `e327b09b...`, `V-01 PASS`; `Page.reload` restored `sessionId`, `studiesCount=2`, `runId`, and `matrixSha`; uploading `scenario_c_spt.zip` (`9491a332d89f046356792e7a520c70f29b2987aef208fbed9dad6262ab7100f1`) on Page 8 rendered `Bundle Verification PASSED · Members checked: 15`; `verify_xlsx: true` (`81699aa749e58fe52debba12c083e8d8a8bac8b58b81fd94fde154e8cd3ad037`).

### 4. Final Verification Summary
- **DOM/JS Audit:** `dup_ids: []`, `missing_handlers: []`, `node_rc: 0`.
- **Full Regression Suite (`PYTHONPATH=D:\BioNexus\src python -B -m pytest -p no:cacheprovider -q`, `BypassSandbox=true`):** **`1110 passed, 5 skipped, 0 failed`** (`76.18s`).
