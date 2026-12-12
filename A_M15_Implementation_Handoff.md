# BioNexus V1 — Complete M1.5 Implementation Handoff (Deliverable A)

**Prepared by:** lead architect / reviewing agent (Claude). **Status:** READ-ONLY preparation. Nothing was implemented, no project test or intake was run, no Git state changed, no restricted data touched.
**Baseline:** `implementation/m1-intake` @ `63df4c0` (clean clone re-verified: 0 modified files).
**Authorization:** **OD-01 NOT APPROVED.** No implementation, branch creation, P0, CR application or milestone work is authorized. Owner decisions OD-04…OD-10 (message of 2026-11-28) are incorporated as binding. OD-02 (branch) is provisional.

Fact labels used throughout:
- **[V]** verified by me by reading the files at `63df4c0` or the Architecture document (static inspection only).
- **[O]** owner-approved decision (Architecture D-01..D-06, Q1, CR approvals in principle).
- **[R]** owner-reported or agent-reported, not verified by me (e.g. 636 passed, 3 skipped).
- **[P]** architect-proposed design detail. Delegated to implementation by Architecture §8B, but my wording. Needs owner acknowledgement (see D).
- **[U]** unrun. Planned or inspected only; no result exists.

---

## 1. Source hierarchy and what was cross-checked

Authority order: (1) owner messages and Q1/Q2 rulings; (2) M1.5 Architecture document (955 lines, not in repo); (3) CR-M15-01/02 v4 package; (4) repo docs (`BIONEXUS_V1_CONSOLIDATED_PLAN.md`, `…IMPLEMENTATION_ROADMAP.md`, `…RULE_CARDS.md`, `ANTIGRAVITY_M1_PROMPTS.md`, `BIONEXUS_RECORD.md`); (5) code at `63df4c0`.

Cross-checked [V]: Architecture §1–§9 in full; public signatures of all 10 modules; `cli.py` and `fileio.py` and `orientation.py` in full; `metadata.py` `match_samples` and `tier_a_check`; `provenance.py`; `scripts/coverage_report.py`; test layout (unit tests per module, 1 integration file); frozen manifest (31 fixtures, key set, F01/F05/F10/F11/F12/F16/F19/F21/F22/F24/F25/F28/F31 entries); the v4 CR diffs (`git apply --check` passes on the clean baseline for the three repo diffs; no file changed).

## 2. Contradictions, stale wording, gaps (found by the cross-check)

| # | Finding | Evidence | Handling in this handoff |
|---|---|---|---|
| X-01 | Architecture §3 M1.5-3 says final CLI wiring stays in "M1.5-7". M1.5-7 allows documentation and test reports only; M1.5-6 owns `cli.py`. | Arch L431 vs §3 M1.5-6/M1.5-7 | Wiring is in M1.5-6. Fix is in `cr_package/DOCFIX_M15-3_wiring.diff` (regenerated: the earlier version did not apply to the CRLF Architecture file). Apply the three Architecture diffs in the order given in D. |
| X-02 | Architecture is not in the repo. Its allowed-file lists lack CR-M15-01/02 files. | `git ls-files` has no architecture file | The owner applies `CR-M15-02_architecture_v3.diff` to the external doc. Antigravity does not edit it. All decisions are embedded in the prompt. |
| X-03 | D-06 and §3/§4 give the new manifest path `tests/integration/expected_outcomes_m15.json`; the frozen manifest and sidecar actually live in `tests/integration/fixtures/`. | Arch D-06; `ls`; `test_intake.py` L21 | Resolved (Owner): M1.5 manifest `tests/integration/expected_outcomes_m15.json`, sidecar `tests/integration/expected_outcomes_m15.sha256`; frozen manifest and sidecar stay in `fixtures/`. Wording corrected in `DOCFIX_M15-D06_manifest_sidecar.diff`. Q3/AC4/AC9 untouched. |
| X-04 | Repo `BIONEXUS_RECORD.md` at `63df4c0` has no M1.5 content (286 lines; mentions M1.5 once). My §10–§17 draft (457 lines) is separate. | `grep -c` | The draft is supplied. Pre-flight commit P0 adds it, then fixes known wording (X-05, X-09). |
| X-05 | Draft record §17 says "the roadmap" where the M1.5 Architecture document is meant. Draft §12 says M1.5-6 for wiring (correct) but the Architecture says M1.5-7 (X-01). | my record | Corrected in P0 under the "architect-correction" label. |
| X-06 | AC4/AC9 definitions differ: Plan L348–356 (AC4 = A1/A2/A4 refused by scope gate; AC9 = static scan for unseen accessions) vs Architecture §6 (AC4 = denylist clean; AC9 = determinism). | Plan L352, L356; Arch §6 | **Q3, deferred to T1.9. Not touched.** |
| X-07 | AC8 coverage is computed from test function names: `^test_([A-Z])_?(\d{2})_([PNE])_` (e.g. `test_G03_P_…`). | `scripts/coverage_report.py` L25 | Every new rule test must follow this pattern so AC8 stays satisfiable for G-02, G-03, G-04, M-02, M-03. `coverage_report.py` is not modified. |
| X-08 | Existing tests assert version "0.1" for rules that M1.5 bumps: `tests/unit/test_metadata.py` L291 (`M-01`/`M-02` records). Others are for protected rules (scope, duplicates, provenance, M-01) and stay valid. `test_rules.py` L25 is covered by CR-M15-01. | grep | M1.5-3 must update L291 to a per-rule expectation (`M-01`→0.1, `M-02`→0.2). Same for M-03 at M1.5-5 if any test asserts it. In scope: `test_metadata.py` is allowed. |
| X-09 | Rule card G-03 says "signals are structural, no thresholds"; Architecture §8B-4 mentions "evidence thresholds" for gene labels. | RULE_CARDS L14; Arch §8B | Approved as OD-05: pattern `^ENSG\d{11}(\.\d+)?$`, every label of the axis must match, no numeric threshold. |
| X-10 | Existing `test_orientation.py::test_patterns_match_nothing_is_ambiguous` (L116) asserts supplied patterns that match nothing give an ambiguous vote. If the CLI passed an Ensembl-only pattern, every frozen fixture (labels are `G1`, `S1`) would turn NEED_FACT. | `test_orientation.py` L116; fixtures head | The orientation API keeps that behavior. The CLI passes gene patterns only when one axis fully matches them (otherwise the labels signal is unavailable). [P] |
| X-11 | Architecture requires independent review "before proceeding" after M1.5-1..6; the earlier handoff proposed one coordinated run. | Arch §3 | Superseded by OD-07: every milestone M1.5-1…6 passes review by Claude and Owner acceptance before the next starts (B §0). M1.5-7 is closure only. |
| X-12 | The decision-artifact field-level schema, gene-label allowlist, F32+ fixture contents, provenance structure and CLI/API signatures are not specified. | Arch §8B-3,4,5,6,7 | Section 7 gives [P] defaults with explicit STOP conditions. |
| X-13 | D-02 does not say what a square matrix with agreeing content signals does. Baseline: square is always NEED_FACT (F11 frozen). | Arch §1 D-02; `orientation.py` | Approved as OD-08: stays NEED_FACT even when content signals agree; only a validated Decision Artifact override resolves it. |
| X-14 | Gzip single-column metadata after M1.5-1 raises `UnicodeDecodeError` in the `cli.py` fallback (exit 1, no records) until M1.5-6. | CR-M15-02 analysis | Documented interim limitation; fixed in M1.5-6 via `read_text_bytes`. Do not pull forward. |
| X-15 | Baseline fixtures reach the orientation step with exactly one content signal agreeing with shape (metadata overlap on the columns axis, 4×2 shape). Only F24/F31 are shape-only (invalid ID column ⇒ no ID set). | my static computation over fixture files (not project code) | Q1 keeps these without a limitation. A new G-03 limitation record on F24/F31 does not change their state (already requires_manual_review). If any existing test's expected state moves, STOP (see section 9). |
| X-16 | F10 evidence count was described inconsistently ("two-signal"; "two content-style agreement"). | F10 fixture, `orientation.py`, `cli.py` | **Resolved from evidence.** F10 has exactly one independent content signal (metadata overlap, votes transpose); labels are unavailable; shape (2×4) votes transpose and is not a content signal. Q1 applies → RESOLVED, no limitation. Corrected in B and D-D. Frozen expectation unchanged. |
| X-17 | The earlier `DOCFIX_M15-3_wiring.diff` did not apply to the CRLF Architecture file (`patch` reported "different line endings"). | scratch `patch` on a copy | Regenerated; the three Architecture diffs now apply in order and reproduce the intended document byte for byte on a scratch copy. |
| X-18 | `\d` in a Python `str` pattern matches non-ASCII digits. | Python semantics | OD-05 pattern is used exactly; the CLI qualifies an axis with `re.ASCII` so such labels never qualify. |
| X-19 | D-06 names the frozen manifest `tests/integration/expected_outcomes.json`; the real path is `tests/integration/fixtures/expected_outcomes.json`. | `ls`; `test_intake.py` L21 | Corrected in `DOCFIX_M15-D06_manifest_sidecar.diff`. |

## 3. Execution order and dependencies

```
P0  pre-flight (record, branch, baseline evidence)         docs only
M1.5-1  Gaps 1+2 + CR-M15-01/02            -> G-02 0.2
M1.5-2  decisions.py                         -> G-04 0.2   (needs 1)
M1.5-3  Gap 3 (metadata.py M-02)             -> M-02 0.2   (needs 2)
M1.5-4  Gap 5 (orientation.py)               -> G-03 0.2   (needs 3 mandatory; 2 for override)
M1.5-5  Gap 4 (metadata_norm.py, metadata.py)-> M-03 0.2   (needs 2; run after 4)
M1.5-6  cli.py wiring + M1.5 fixtures/tests  (needs 1-5)
M1.5-7  documentation + test reports, final validation (needs 6)
```
**Gates (OD-07).** After each of M1.5-1…M1.5-6: commit → independent review by Claude → resolve blocking findings → present to the Owner → explicit `OWNER ACCEPTS M1.5-n` → only then the next milestone. M1.5-7 is closure only. See B §0.

Shared changes and their timing:
- `rules_register.json`: one edit per milestone for its own rule only. `tests/unit/test_rules.py` `EXPECTED_VERSION_OVERRIDES` gets the matching entry **in the same commit**.
- `rule_versions.py` helper: M1.5-1. Every later emitter (decisions.py, metadata_norm.py, any new record site) must use it, never a literal.
- `tests/integration/test_rule_versions.py`: created M1.5-1; `TRANSITIONAL_LITERAL_SITES` loses `("metadata.py","_rec")` in M1.5-3 and `("orientation.py","_record")` in M1.5-4; The supplied test already lists the M1.5 manifest in `MANIFESTS` when it exists and forwards every manifest-declared `run_intake` option; M1.5-6 sets `M15_MANIFEST_REQUIRED = True` and may extend `OUTPUT_STEP_MAP` only for a new `cli.py` provenance step, with justification. No assertion is weakened.
- `provenance.py`, `records.py`, `scope.py`, `representation.py`, `duplicates.py`, `rules.py`: never modified.

## 4. File inventory

**New:** `src/bionexus/rule_versions.py` (M1.5-1); `src/bionexus/decisions.py` (M1.5-2); `src/bionexus/metadata_norm.py` (M1.5-5); `tests/unit/test_decisions.py` (M1.5-2); `tests/unit/test_metadata_norm.py` (M1.5-5); `tests/integration/test_rule_versions.py` (M1.5-1); `tests/integration/test_intake_m15.py`, `tests/integration/test_metamorphic_m15.py`, `tests/integration/expected_outcomes_m15.json` + `tests/integration/expected_outcomes_m15.sha256`, `tests/integration/fixtures/F32_*…` (M1.5-6); `docs/M1.5_FINAL_REPORT.md` and `docs/m15_test_reports/*` (M1.5-7; approved, OD-04).
**Modified:** `fileio.py` (M1.5-1 CR-M15-02 sourcing + Gaps 1/2); `cli.py` (M1.5-1 sourcing-only; M1.5-6 wiring); `metadata.py` (M1.5-3 `_rec` conversion + M-02 candidates; M1.5-5 normalization hooks); `orientation.py` (M1.5-4); `rules_register.json` (5 entries, one per milestone); `tests/unit/test_rules.py` (M1.5-1 map, then +1 entry in each of M1.5-2..5); `tests/unit/test_fileio.py`, `test_metadata.py`, `test_orientation.py`; `BIONEXUS_RECORD.md` (P0 and M1.5-7 only).
**Untouched (protected or frozen):** the six protected modules above; `tests/integration/fixtures/expected_outcomes.json` and `.sha256`; fixtures F01–F31 and `test_intake.py`; `scripts/*`; `pyproject.toml` (package-data already covers the register; new modules live in the existing package); roadmap, plan, rule cards, prompts file (divergences are recorded, not edited, unless the owner authorizes); anything in `scripts/stage2_inspection`.

## 5. Technical specifications per milestone

### P0 Pre-flight
1. Work only in a fresh isolated clone, never the Owner's working directory (untracked review artifacts live there and must be preserved: no deleting untracked files, no clean, reset or stash, no staging or committing existing artifacts, no modifying handoff files). In the clone, `git rev-parse HEAD` must equal `63df4c0` and the tree must be clean; otherwise STOP.
2. Create branch `m15/intake-hardening` in the clone (OD-02, provisional).
3. Run the baseline: full suite, integration suite, `python scripts/coverage_report.py`, canonical manifest hash. Save outputs outside the tracked tree (e.g. a scratch directory). Expect the owner-reported 636 passed / 3 skipped and 96 / 3 [R]; report any difference as a finding, do not "fix" it.
4. Commit P0: `BIONEXUS_RECORD.md` only (OD-04; see section 8). P0 is not a milestone and has no gate. It carries the pre-filled Formal Change Request entries (FCR-1 `fileio.py`; FCR-3 `metadata.py`; FCR-4 `orientation.py`; FCR-5 `metadata.py`) required by Architecture §4.

### M1.5-1 Compression and delimiter hardening (Gaps 1, 2) + CR-M15-01/02
Order: (a) apply `cli_CR-M15-02.diff`, `fileio_CR-M15-02.diff`, add `rule_versions.py` → run full suite (pure refactor; results must equal baseline); (b) add `test_rule_versions.py` and apply `CR-M15-01_test_rules.diff` (empty map) → suite; (c) implement Gaps 1/2; (d) register G-02 → 0.2 and `EXPECTED_VERSION_OVERRIDES = {"G-02": "0.2"}`; (e) tests; (f) full validation.

**Gap 1 [O + P detail].** Add `read_text_bytes(path, *, max_decompressed_bytes=536_870_912)` in `fileio.py`, shared by matrix and metadata paths. It returns the decoded-input bytes plus an info object (codec, original size and SHA-256, decompressed size and SHA-256, member count, extension/magic consistency) and any records.
- Detect by magic bytes (`1f 8b`), never by suffix. Record whether suffix and magic agree.
- Valid single- or multi-member RFC 1952 gzip (including concatenated bgzip-style members): decompress losslessly and emit `G-02.decompress` outcome **NOTE** (evidence: codec, sizes, both hashes, members, suffix consistency). NOTE must not degrade an otherwise clean run (`combine_outcomes`: note → compatible).
- Corrupt header, bad CRC/ISIZE, truncated stream, missing termination, trailing garbage, over-limit output: **BLOCKED** `G-02.decompress`.
- Detected but unsupported codec/container (at least bzip2, xz, zstd, zip, 7z; others `unknown`): **NOT_ASSESSABLE** naming the detected format.
- Incremental, bounded decompression (e.g. `zlib.decompressobj(wbits=31)`, `max_length` per call, loop over `unused_data` member by member), counting output and aborting the instant the ceiling is exceeded. Never expand fully before checking. The default ceiling is a keyword argument so the API and CLI can override it.
- Trailing-garbage behavior must be proven with adversarial tests on the chosen implementation; if the approach accepts garbage, switch to the strict member-by-member loop.
- Never write to the input; original bytes and hash unchanged. After decompression the existing UTF-8/BOM/NUL/control-character/structure pipeline runs unchanged.

**Gap 2 [O + P detail].** `parse_matrix(path, out_path=None, *, delimiter=None, allow_ragged_header=True, max_decompressed_bytes=…)`. New keywords are keyword-only so every existing caller is unaffected.
- Per-candidate structural diagnostics (tab/comma/semicolon: rows, header columns, body width set, structure, quote error) go into the evidence of failure records under a new key. Existing PASS evidence keys stay as they are; existing assertions in `test_fileio.py` must pass unmodified.
- Explicit delimiter (`tab|comma|semicolon`): only that candidate is evaluated, with the same strict structural and quote validation. If it fails the result is NOT_ASSESSABLE with diagnostics; no fallback to another candidate, no padding, truncation or re-interpretation. An unsupported token raises `ValueError` in the API; the CLI restricts via `choices`.
- `allow_ragged_header=False` (metadata): header width must equal the body width; the ragged "one label short" reading is not offered as plausible. The matrix default stays `True`.
- Ambiguity with no override stays NOT_ASSESSABLE; never choose by column count. F05 unchanged.
- The A6 metadata case (tab 44/44 vs semicolon 1/2) becomes a synthetic unit test.

### M1.5-2 Replayable decision artifact (`decisions.py`, G-04 → 0.2)
Schema, API, validation rules, timestamp, ID namespace, study binding, hash representation and Stage-0 semantics are specified once, in Deliverable B (M1.5-2), as the binding contract (OD-06, OD-09). Summary: schema version `"1.0"`; root `decision_id` plus nested `<root id>.<local>` IDs, all unique; `approved_at` RFC 3339 UTC with `Z`; `matrix_sha256`/`metadata_sha256` = SHA-256 of the original on-disk bytes (compressed bytes for gzip); `verify_decisions(path, *, matrix_path, metadata_path, declared_study)` with the declared study passed explicitly and compared exactly (the artifact's own `study` is never proof); unknown keys and decision types, drafts, wrong types, hash mismatch and ID conflicts fail closed; typed frozen results; failures are BLOCKED `G-04.decision_artifact` with `decisions_applied: false`. **Stage-0 distinction:** scientific derived outputs are never produced on failure; diagnostic `records.json` and `provenance.json` may be written and must state that no decision was applied and no scientific processing occurred. No real development-data decision file is created.

### M1.5-3 Sample-ID matching (Gap 3, M-02 → 0.2)
- First convert `metadata._rec` to `rule_versions.rule_version(rule_id)` and delete `_VERSION`; remove `("metadata.py","_rec")` from `TRANSITIONAL_LITERAL_SITES`; update `test_metadata.py` L291 per X-08.
- Reuse `match_samples(mapping=…)` unchanged for application and validation. Do not duplicate its logic.
- Add delimiter-bounded affix candidate generation for unmatched IDs: an affix must be separated by one of `_ - . whitespace`; reject substring-only matches (`M1` vs `M10_normal`); detect one-to-many and many-to-one; duplicate candidate targets; deterministic ordering (sorted by matrix ID then metadata ID); order of inputs must not change the set.
- Corroboration from metadata columns: report, for each proposed pair, which metadata columns carry the matrix-side token (evidence only).
- Proposals are emitted as `M-02` NEED_FACT with the evidence and consequence, never applied. Existing `M-02.candidates` check_id and F22 behavior stay.
- Approved mapping enters only through the verified decision (M1.5-2 interface) into the existing `mapping=` argument. Original identifiers preserved.
- M-05 boundary: record that the mapping establishes sample correspondence only; no donor inference, no grouping.
- A5-style 42/42 bijection test is synthetic. A5 suffix stripping is never generic.

### M1.5-4 Orientation (Gap 5, G-03 → 0.2)
- Convert `orientation._record` to the helper; remove its transitional exemption.
- Signals: **content** = gene-label vote, metadata-ID overlap vote; **shape** = length vote.
- Fix: metadata overlap with zero matches on both axes is *unavailable evidence*, not ambiguous. Matches on both axes stays ambiguous.
- Decision table (D-02 + Q1) as code:
  1. validated `VerifiedOrientationOverride` (from the Decision Artifact only) → apply; record it with the signals and decision ID; if content signals contradict it, add a limitation. A square matrix is resolved only here.
  2. empty axis → NEED_FACT; square → NEED_FACT even if content signals agree (OD-08); the record states the votes, that agreement does not resolve a square matrix, and the unresolved ambiguity.
  3. any available content signal ambiguous, or content signals conflict → NEED_FACT.
  4. no content signal: shape as_is → PASS (as_is) **plus** separate limitation record; shape transpose → NEED_FACT.
  5. exactly one content signal, agrees with shape → accept with no limitation (Q1).
  6. exactly one content signal, conflicts with shape → NEED_FACT.
  7. two content signals agree with each other and shape → accept (no limitation).
  8. two content signals agree with each other, conflict with shape → follow them; record shape disagreement as limitation.
- Records: keep `G-03.orientation` (PASS/RESOLVED/NEED_FACT) so F01/F10/F12/F22/F24/F28 keep their required records. Add `G-03.orientation_unconfirmed` and `G-03.orientation_shape_disagreement` (outcome LIMITATION) as separate records; add `G-03.orientation_override` for overrides.
- API [P]: `detect_orientation(..., *, orientation_override=None)`; existing positional parameters and defaults unchanged.
- Never transpose on shape alone. Values untouched (`astype(object).T` stays).
- Required fixture behavior (verified from fixtures, see D-D): F10 = one content signal (metadata overlap) + shape, both transpose → row 5 (Q1) → resolved, no limitation; F12 = one content signal conflicts with shape → row 6 → need_fact; F24/F31 = no ID set → row 4 → pass + limitation; F11 square → row 2; F01 = one content signal agreeing with shape → row 5. A 50×200 panel with two agreeing content signals stays as_is.
- Existing unit tests superseded by D-02 (if any) may be updated only in `test_orientation.py` and each change listed in the report with the D-02 row that justifies it. Tests that still describe valid behavior must pass unmodified.

### M1.5-5 Structural metadata normalization (Gap 4, M-03 → 0.2)
New `metadata_norm.py` (all records through the helper). Functions [P]: `normalize_metadata(df, projections=(), scope=…) -> NormalizationResult(df_normalized, column_mapping, records)`.
- Organism header aliasing: narrow allowlist of unambiguous organism headers only; never overwrite an existing canonical column with conflicting values; never infer condition/tissue from `!Sample_source_name_ch1`, `group`, `disease`, etc.
- Characteristics parsing: `key: value`, split on the **first** colon; heterogeneous keys across `.1/.2…` columns; conflicting duplicate keys in one row → flagged, not resolved; non key/value cells unchanged; raw columns and values preserved (output is a derived copy).
- Explicit projection (D-03): `whole_column` copies approved values; `value_map` applies exactly the enumerated map. Every matched-sample value must be covered; unmapped value → fail closed (NEED_FACT naming the values). Per-cell lineage: source column, mode, decision_id, raw value. No semantic subgroup harmonization (M-06 boundary).
- `tier_a_check` is called on the normalized table by the CLI. Raw metadata file unchanged. Outputs (normalized table + column-mapping record) are written by the CLI in M1.5-6.

### M1.5-6 CLI integration, fixtures, rule-version completion
`run_intake(..., *, metadata_id_column, annotation_genes=None, matrix_delimiter=None, metadata_delimiter=None, decisions_path=None, max_decompressed_bytes=536870912)`: new arguments keyword-only with defaults, so every T1.8 caller is unchanged. CLI flags: `--matrix-delimiter`, `--metadata-delimiter`, `--decisions`, `--max-decompressed-bytes`. **No inline flags or parameters for mapping, projection or override (OD-06).**
Flow [P]: S0 hash originals (and the decision file) → verify decisions with the declared study (failure ⇒ Stage-0 semantics) → parse matrix → parse metadata (complete header; fallback via `read_text_bytes`) → scope gate → M-01 ID-column validation → normalization/projection → orientation (ID set = metadata IDs ∪ matrix-side IDs of the verified mapping; the human Ensembl pattern `^ENSG\d{11}(\.\d+)?$` is passed only when one whole axis qualifies, checked with `re.ASCII`; partial matches, symbols and other species never qualify; a missing qualifying axis means the labels signal is unavailable, not contradictory; both axes qualifying is ambiguous) → matching with the verified mapping (pre-check that pair IDs exist; otherwise NEED_FACT naming the decision ID) → Tier A on normalized metadata → representation → duplicates → finalize (re-verify hashes; G-04 re-stamp). Evidence limits to document: versioned IDs accepted; `_PAR_Y`-style suffixes, spike-ins and custom IDs (A5) disqualify an axis, so those matrices rely on metadata overlap and shape.
Fixtures F32–F48 with disposition and traceability: Deliverable C Part 3 (OD-10). Manifest `tests/integration/expected_outcomes_m15.json`, sidecar `tests/integration/expected_outcomes_m15.sha256`, separate from the frozen pair in `fixtures/`.
Metamorphic tests: compression invariance, delimiter/quoting invariance, transposition round trip, metadata column-order invariance, deterministic repeats.

### M1.5-7 Closure
Full unit, integration, adversarial, metamorphic suites; F01–F31 frozen verification; M1.5 manifest verification; coverage report; protected-file diff review; Git diff review; final report; `BIONEXUS_RECORD.md` update. Antigravity cannot be the independent reviewer; the report prepares the review packet and states that independent review is pending (OD-07).

## 6. Testing and validation plan (all [U] until run)

At each milestone: focused tests of the touched module → full unit suite → full integration suite (F01–F31 unchanged) → canonical manifest hash equals `24c257f3b3395f5435353057f2e74bae3cc8a712a683fbe7aa1a887155fcba0b` (canonical JSON, `sort_keys=True`, separators `(",",":")`; do **not** use the raw-file hash `9c7d7978…d0df`) and equals the sidecar → `git diff --stat` against the authorized file list → `git diff --check` → `python scripts/coverage_report.py` (AC8 PASS) → `test_rule_versions.py` and `test_rules.py`.

Per-milestone completion evidence: the exact commands, counts passed/failed/skipped copied from real output, the `git diff --stat`, manifest hashes, and a list of any existing test that was modified, each with its justification. No claim without pasted output.

Cross-cutting checks to cover at the point they first apply:
- **Immutability/hashing:** input hash before and after every run; compressed originals unchanged; original and decompressed SHA-256 recorded separately; decision-bound hashes.
- **Gzip:** plain/gzip parity, single and multi-member, CRC corruption, truncation, trailing garbage, malformed header, incremental ceiling (prove memory-bound behavior with a high-ratio stream and a tiny ceiling), unsupported codecs, suffix/magic mismatch.
- **Delimiter:** explicit success and failure, quoted delimiters, malformed quotes, complete-header enforcement, matrix ragged-header retained, A6 structural case, F05 unchanged.
- **Mapping:** bijection, collisions both directions, `M1`/`M10_normal`, determinism, explicit mapping replay, original IDs preserved.
- **Orientation:** every D-02 row, square, 50×200, zero overlap both axes, override valid/invalid, F10/F12/F24/F31/F11/F01.
- **Metadata projection:** whole-column, exhaustive map, unmapped fails closed, conflicts, raw preserved, per-cell lineage.
- **Rule versions:** register-driven equality for every record and provenance step over F01–F31 and the M1.5 manifest; `EXPECTED_VERSION_OVERRIDES` equals exactly {G-02, G-04, M-02, G-03, M-03} after M1.5-5.
- **Provenance:** every produced output hashed and logged; steps carry correct versions; Stage-0 decision failure writes diagnostics only (no scientific derived output).
- **AC8:** P, N and E test names for G-02, G-03, G-04, M-02, M-03 (X-07).
- **Final:** full suite from a clean checkout of the final commit.

Nothing in this document has been executed.

## 7. Delegated technical details and defaults (Architecture §8B)

| §8B item | Handoff default [P] | Where |
|---|---|---|
| 1 gzip validation strategy | strict member-by-member with `zlib.decompressobj(31)` | M1.5-1 |
| 2 candidate ordering | sorted by (matrix ID, metadata ID) | M1.5-3 |
| 3 decision schema | section 5 M1.5-2 | M1.5-2 |
| 4 gene-label allowlist | **Approved (OD-05):** `^ENSG\d{11}(\.\d+)?$`, whole axis must match, human only, no symbols, no threshold | M1.5-6 |
| 5 provenance structure | existing `ProvenanceLog.add_step`/`add_input`; no change to `provenance.py` | M1.5-6 |
| 6 CLI order and signatures | section 5 M1.5-6 | M1.5-6 |
| 7 F32+ fixtures | section 5 M1.5-6 list | M1.5-6 |
| 8 characteristics edge cases | first colon; empty value; empty key; duplicate keys; whitespace trimmed only for key/value boundary; free text unchanged | M1.5-5 |
| 9 D-02 coverage | decision table in M1.5-4 plus a parametrized test of all rows | M1.5-4 |

Any implementation finding that contradicts an approved decision must be reported with a reproducible case before anything is changed.

## 8. Documentation and Git requirements

- **Workspace (P0):** implement only in a fresh isolated clone at `63df4c0`; never in the Owner's working directory (it holds untracked review artifacts). Prohibited there: deleting untracked files, cleaning, resetting, stashing, staging or committing existing artifacts, modifying or replacing handoff files.
- **Branch (OD-02, provisional):** `m15/intake-hardening` from `63df4c0`, in the clone only. Never commit to `implementation/m1-intake` or main; no force-push; no merge; no amending reviewed commits.
- **Commits:** P0; M1.5-1…M1.5-6 (one each) plus any `M1.5-n review fix` commits from the OD-07 gates; M1.5-7. `git add <explicit paths>` only.
- **Push:** none until the Owner authorizes it; then only the work branch, followed by verification (`git fetch`; local HEAD equals remote; `git log --oneline 63df4c0..HEAD` lists exactly the expected commits; `git diff --stat 63df4c0..HEAD` shows only authorized files; protected files and the frozen manifest have empty diffs).
- **`BIONEXUS_RECORD.md`:** P0 adds the M1.5 decision, plan, authorization and pre-filled FCR sections from the supplied architect draft, with X-05 corrections labelled. M1.5-7 appends results. Every fact line carries one label: *owner-approved*, *architect-reported*, *agent-reported (Antigravity)*, *owner-reported*, or *independently verified (by whom, how)*. Antigravity's own test results are *agent-reported* until Claude or the owner re-runs them. Do not rewrite or relabel earlier T1.8 entries. Keep Windows-reported and Linux-reported results separate. State plainly that T1.9 is NO-GO and Q3 is deferred.
- Roadmap, plan, rule cards, existing prompts and all other docs are not edited (OD-04); list their divergences (with locations) in the record as open documentation items. Roadmap L122/L166/L168/L190–196, prompts L3/L133–139, rule cards G-02/G-03/G-04/M-02/M-03 text, plan/Architecture AC4/AC9 wording (Q3, deferred) are the known ones.

## 9. Scope protection and STOP conditions

Do not: touch protected files or frozen manifest/fixtures; edit `scripts/`; access `.u_denylist`, A1/A2/A4 expression data, C1–C4, Set B/U, or any real development data; run T1.9; change AC wording; resolve Q3; add semantic inference, generic suffix stripping, donor inference, automatic shape-only transposition; reopen D-01..D-06.

STOP and report (do not improvise) only for: (1) a D-01..D-06/Q1/Q2 decision cannot be satisfied without changing it; (2) a required change in a protected or unlisted file; (3) an existing frozen test or F01–F31 outcome would change; (4) a safety issue (input mutation, restricted data in reach); (5) a missing approval the handoff marks as a blocker; (6) baseline mismatch at P0; (7) any step that would touch the Owner's working directory. Between milestones the OD-07 gates apply (B §0). Routine failures are fixed within scope and reported.

## 10. Honest limits of this handoff

Not run in this closure: any test, intake, implementation code or Git command. When this handoff was written, `test_rule_versions.py` had only been syntax-parsed and statically reviewed; it has since been executed in a scratch copy (see §11). Not verified: the A5/A6 matrix-side headers (profiles missing); line counts of upcoming code; whether the Windows environment yields identical hashes. The proposed schema, flows, allowlist and fixture list are mine and are labelled [P].

## 11. Finalization update (2026-11-29): B1–B6 proposal v2.1

Documentation of the final state of the CR package only. It changes no Owner decision and no scope.

- **Adopted:** `test_rule_versions_B1-B6.proposed.v2.1.diff` (SHA-256 `fc7e5c296520d3ba3290d861c93bb1123b1c61c2dc3903ac14150c35f3946c5f`) is adopted **instead of** `v2`. `v2.1` differs from `v2` only in the sidecar rule: exactly 64 lowercase hexadecimal characters, optionally followed by one LF or one CRLF; any other whitespace or extra line is malformed (the `.strip()` of `v2` is removed). The package contains `v2.1` only; `v1` and `v2` are not in it. `PROPOSAL_B1_B6_contract_wording.v2.md` is included unchanged.
- **Contents of the proposal (Owner-approved):** B1 duplicate identity = all record fields except `rule_version` (no scope-based uniqueness constraint); B2 sidecar checks for every manifest other than the frozen one (frozen manifest and sidecar unchanged, still verified by `test_intake.py::test_manifest_canonical_sha256_matches_pinned_hash`); B3–B5 scanner fixes (alias fixed point, `dataclasses` and `ProvenanceLog` aliases, exact `getattr(self, name)` exemption); B6 exactly one `G-04` provenance step with operation `decision_artifact_verification` whenever a Decision Artifact is supplied, including on Stage-0 failure (blocked `G-04.decision_artifact` record with `evidence.decisions_applied` false, diagnostic `records.json` and `provenance.json` only, no scientific output files); no decision file means no such step.
- **Reported verification (scratch copy only, never in the Owner's repository):** `tests/integration/test_rule_versions.py` + `tests/unit/test_rules.py` with the v2.1 file: **155 passed**. Full suite with the v2.1 file: **780 passed, 2 skipped, 1 failed**; the single failure is `tests/unit/test_provenance.py::test_make_read_only_keeps_content_and_blocks_write`, which also fails on the clean baseline clone (the scratch environment runs as root, so a read-only file stays writable). The scratch copy was the baseline at `63df4c0` with CR-M15-01/02 applied; these figures are not baseline results and are not Owner-environment results.
- **Not applied:** the package, including `v2.1`, has not been applied to the repository. The package `test_rule_versions.py` is the pre-proposal version (`ddef4e30…8fb66`); the `v2.1` diff applies to it with `patch` in a temporary directory and reproduces the proposed file (`a4b569d2…25cee1`).
- **Not tested end to end:** `run_intake` has no decisions parameter yet, so the Stage-0 contract is exercised through synthetic outputs until M1.5-2 and M1.5-6.
- **OD-01 remains NOT APPROVED. M1.5 has not started.**
