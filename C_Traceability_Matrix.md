# Deliverable C — Traceability (milestone → requirement → file → test; fixture → requirement → test)

All tests are planned; none has been run. Test names are proposed and must follow `test_<RuleNoHyphen>_<P|N|E>_<description>` for rule-bearing tests (AC8 pattern `^test_([A-Z])_?(\d{2})_([PNE])_`). "Test" means file::function; an entry is coverage only once that exact test exists and was run by the implementer.

## Part 1 — Milestone matrix

| Milestone | Requirement (source) | Source files | Tests | Rule / version |
|---|---|---|---|---|
| P0 | Record decisions, FCR entries, OD-04…OD-10 (Arch §3 pre-flight; OD-04) | `BIONEXUS_RECORD.md` | `git diff --stat` shows only this file | — |
| M1.5-1 | CR-M15-02 helper + sourcing | `rule_versions.py`, `cli.py`, `fileio.py` | `tests/integration/test_rule_versions.py` (full file, incl. negative scanner tests); suite equals baseline before Gap work | 0.1 until the bump |
| M1.5-1 | CR-M15-01 map | `tests/unit/test_rules.py` | existing register test with exact map | G-02 0.2 |
| M1.5-1 | Gaps 1 and 2, D-01, D-04 | `fileio.py` | R-G1…R-G2 in Part 2 | G-02 0.2 |
| M1.5-2 | Decision Artifact, OD-06, OD-09 | `decisions.py` | R-D1…R-D6 in Part 2 | G-04 0.2 |
| M1.5-3 | Gap 3, M-05 boundary | `metadata.py` | R-M1…R-M3 | M-02 0.2 (M-01 stays 0.1) |
| M1.5-4 | Gap 5, D-02, Q1, OD-05, OD-08 | `orientation.py` | R-O1…R-O6 | G-03 0.2 |
| M1.5-5 | Gap 4, D-03 | `metadata_norm.py`, `metadata.py` | R-N1…R-N4 | M-03 0.2 |
| M1.5-6 | CLI, fixtures, Stage-0, OD-05, OD-06, OD-10 | `cli.py`, fixtures, manifest + sidecar, `test_intake_m15.py`, `test_metamorphic_m15.py`, `test_rule_versions.py` (flag only) | Part 2 and Part 3 | helper only |
| M1.5-7 | Closure | `BIONEXUS_RECORD.md`, `docs/M1.5_FINAL_REPORT.md`, `docs/m15_test_reports/` | all suites, F01–F31, both manifests, coverage report, protected-file diff | — |

Every milestone: F01–F31 outcomes unchanged; canonical manifest hash `24c257f3b3395f5435353057f2e74bae3cc8a712a683fbe7aa1a887155fcba0b` equals the sidecar; AC8 PASS; protected files have an empty diff; `test_rules.py` and `test_rule_versions.py` pass.

## Part 2 — Requirement → test (unit and integration)

| Req | Requirement | Test(s) |
|---|---|---|
| R-G1a | gzip single member parses identically to plain | `test_fileio.py::test_G02_P_gzip_single_member_matches_plain` |
| R-G1b | multi-member gzip lossless | `test_G02_P_gzip_multi_member_lossless` |
| R-G1c | CRC corruption BLOCKED | `test_G02_N_gzip_crc_corruption_blocked` |
| R-G1d | truncation BLOCKED | `test_G02_N_gzip_truncated_blocked` |
| R-G1e | trailing garbage BLOCKED | `test_G02_N_gzip_trailing_garbage_blocked` |
| R-G1f | malformed header BLOCKED | `test_G02_N_gzip_malformed_header_blocked` |
| R-G1g | ceiling enforced incrementally | `test_G02_N_gzip_over_ceiling_blocked_incrementally` |
| R-G1h | unsupported codec NOT_ASSESSABLE names format | `test_G02_N_unsupported_codec_not_assessable` |
| R-G1i | suffix/magic mismatch recorded; originals unchanged; separate hashes | `test_G02_E_gzip_suffix_magic_mismatch_recorded`, `test_G02_E_original_bytes_unchanged` |
| R-G2a | explicit delimiter success / failure closed | `test_G02_P_explicit_delimiter_resolves_ambiguity`, `test_G02_N_explicit_delimiter_invalid_fails_closed` |
| R-G2b | quoted delimiters, malformed quotes | `test_G02_E_quoted_delimiter_and_malformed_quote` |
| R-G2c | metadata complete header; A6 structural case | `test_G02_P_metadata_complete_header_selects_tab` |
| R-G2d | matrix ragged header kept; F05 unchanged | `test_G02_E_matrix_ragged_header_preserved`; frozen `test_intake.py` F05 |
| R-D1 | valid artifact → typed result; equivalent serializations equal | `test_decisions.py::test_G04_P_valid_artifact`, `test_G04_P_equivalent_serializations_equal` |
| R-D2 | schema/field/type/unknown-type/draft rejection | `test_G04_N_missing_field`, `_N_unexpected_field`, `_N_unsupported_decision_type`, `_N_wrong_types`, `_N_draft_rejected` |
| R-D3 | input hash binding to original (compressed) bytes; swapped, mutated | `test_G04_N_input_hash_mismatch`, `_P_hash_binds_compressed_bytes`, `_N_swapped_study_inputs`, `_N_matrix_mutated_after_approval`, `_N_metadata_mutated_after_approval` |
| R-D4 | declared-study binding | `test_G04_N_declared_study_mismatch`, `_N_blank_declared_study` |
| R-D5 | timestamp and ID rules | `test_G04_N_timestamp_invalid_forms`, `_P_timestamp_utc_z`, `_N_duplicate_decision_ids`, `_N_foreign_namespace_nested_id` |
| R-D6 | block rules (mapping bijection, projections, override) | `test_G04_N_invalid_mapping_structures`, `_N_conflicting_decisions`, `_N_invalid_override` |
| R-M1 | delimiter-bounded candidates; `M1` vs `M10_normal` | `test_metadata.py::test_M02_P_delimiter_bounded_candidates`, `test_M02_N_substring_only_not_a_candidate` |
| R-M2 | collisions and bijection; A5-style 42/42 proposal only | `test_M02_N_one_to_many`, `_N_many_to_one`, `_N_duplicate_targets`, `_P_bijective_42_proposal_not_applied` |
| R-M3 | corroboration, replay, determinism, IDs preserved, F22 | `test_M02_P_column_corroboration`, `test_M01_P_approved_mapping_replay`, `test_M02_E_reordering_invariant`, `test_M02_E_identifiers_preserved` |
| R-O1 | content signals on rows/columns; zero overlap not contradictory | `test_orientation.py::test_G03_P_gene_labels_rows_and_columns`, `_P_metadata_overlap_rows_and_columns`, `_E_zero_overlap_both_axes_unavailable` |
| R-O2 | shape-only as_is → pass + limitation; shape-only transpose → NEED_FACT | `test_G03_E_shape_only_as_is_limitation`, `_N_shape_only_transpose_need_fact` |
| R-O3 | one content signal vs shape (agree → accept, conflict → NEED_FACT); F10 and F12 semantics | `test_G03_P_one_content_agrees_with_shape` (F10 pattern), `_N_one_content_conflicts_with_shape` (F12 pattern) |
| R-O4 | two content signals (agree with shape; agree against shape; conflict each other); 50×200 | `test_G03_P_two_content_agree_with_shape`, `_E_two_content_against_shape_limitation`, `_N_content_signals_conflict`, `_P_targeted_50x200_as_is` |
| R-O5 | square stays NEED_FACT even if content agrees (OD-08); override resolves | `test_G03_N_square_content_agree_still_need_fact`, `_P_square_resolved_only_by_verified_override` |
| R-O6 | override validity, typed object only; table parametrized | `test_G03_N_invalid_override`, `_N_raw_string_override_rejected`, `_E_every_d02_row_parametrized`; metamorphic `_E_transpose_roundtrip_same_oriented_output`, `_E_metadata_id_order_invariant` |
| R-N1 | organism aliases; no `source_name` inference; canonical conflict | `test_metadata_norm.py::test_M03_P_organism_alias_allowlist`, `_N_no_source_name_inference`, `_N_canonical_column_conflict` |
| R-N2 | characteristics parsing, first colon, malformed, duplicate keys | `test_M03_P_characteristics_heterogeneous_columns`, `_E_first_colon`, `_N_malformed_cells`, `_N_duplicate_conflicting_keys` |
| R-N3 | projection whole-column / value map / fail closed / lineage; typed input only | `test_M03_P_whole_column`, `_P_value_map_exhaustive`, `_N_unmapped_fails_closed`, `_P_per_cell_lineage`, `_N_raw_projection_rejected` |
| R-N4 | raw preserved; order invariance | `test_M03_E_raw_metadata_preserved`, `_E_column_order_invariant`, `_E_equivalent_mappings_equal` |
| R-C1 | Stage-0 semantics: only diagnostics written; no scientific output; flags | `test_intake_m15.py::test_G04_N_stage0_failure_writes_diagnostics_only` |
| R-C2 | decision binding and rejection through the CLI; study mismatch (F42 inputs, changed declared study) | `test_G04_N_cli_hash_mismatch_rejected`, `test_G04_N_cli_declared_study_mismatch` |
| R-C3 | mapping before orientation; normalization before Tier A | `test_M01_P_mapping_applied_before_orientation`, `test_M03_P_normalization_before_tier_a` |
| R-C4 | Ensembl evidence: whole axis only; partial axis → no pattern; non-ASCII digits → no | `test_G03_P_ensembl_whole_axis_passes_pattern`, `_N_partial_axis_no_pattern`, `_N_non_ascii_digit_not_qualifying` |
| R-C5 | CLI/API parity; no inline decision flags | `test_G02_P_cli_api_parity`, `test_G04_N_no_inline_decision_flags` |
| R-C6 | gzip single-column metadata fallback | `test_G02_P_gzip_single_column_metadata` |
| R-C7 | provenance completeness | `test_G04_P_provenance_completeness`; `test_rule_versions.py` per-fixture step checks |
| R-C8 | deterministic repeats | `test_metamorphic_m15.py::test_G02_E_deterministic_repeated_runs` |
| R-V1 | rule versions, scanner blind spots, replace site | `test_rule_versions.py` (all, incl. `test_scanner_detects_blind_spot[*]`, `test_g04_restamp_site_is_exactly_the_approved_one`) |
| R-V2 | register bumps exactly five | `test_rules.py` register test with final `EXPECTED_VERSION_OVERRIDES` |
| R-X1 | metamorphic: compression, delimiter/quoting, transposition round trip, column order | `test_metamorphic_m15.py::test_G02_E_compression_invariance`, `_E_delimiter_quoting_invariance`, `test_G03_E_transposition_roundtrip`, `test_M03_E_metadata_column_order` |

## Part 3 — Fixture → requirement → test (F32–F48; OD-10)

Disposition: **R** retained; **M** merged; **X** removed from fixtures with coverage retained elsewhere. This table is the initial disposition; Antigravity must keep it consistent, and any change needs a written reason in the report.

| Fixture | Scenario | Req | Integration test (`test_intake_m15.py::`) | Disposition |
|---|---|---|---|---|
| F32 | clean gzip pair | R-G1a, R-C7, R-X1 | `test_G02_P_gzip_clean_intake_note_not_degrading` | R |
| F33 | multi-member gzip | R-G1b | `test_G02_P_multi_member_gzip_intake` | R |
| F34 | gzip with CRC corruption | R-G1c | `test_G02_N_corrupt_gzip_blocked_intake` | R |
| F35 | truncated gzip | R-G1d | `test_G02_N_truncated_gzip_blocked_intake` | R (kept as a fixture; trailing-garbage and malformed-header inputs are generated in `tmp_path` by `test_G02_N_gzip_variants_blocked_intake`, parametrized) |
| F36 | over-limit gzip (low `max_decompressed_bytes`) | R-G1g | `test_G02_N_over_limit_gzip_blocked_intake` | R |
| F37 | unsupported codec | R-G1h | `test_G02_N_unsupported_codec_intake` | R |
| F38 | explicit delimiter override | R-G2a | `test_G02_P_explicit_delimiter_intake` | R |
| F39 | A6-style prose semicolon in metadata | R-G2c | `test_G02_P_a6_style_metadata_intake` | R |
| F40 | gzip single-column metadata | R-C6 | `test_G02_P_gzip_single_column_metadata` | R |
| F41 | A5-style suffix proposal | R-M2 | `test_M02_N_a5_style_proposal_need_fact_intake` | R |
| F42 | approved mapping replay (decision file) | R-M3, R-C2, R-C3 | `test_M01_P_approved_mapping_replay_intake`, `test_G04_N_cli_declared_study_mismatch` (same inputs, changed declared study) | R (also covers study mismatch: no extra fixture) |
| F43 | decision with wrong input hash | R-D3, R-C1, R-C2 | `test_G04_N_stage0_failure_writes_diagnostics_only`, `test_G04_N_cli_hash_mismatch_rejected` | R |
| F44 | targeted 50×200 as_is | R-O4 | `test_G03_P_targeted_panel_as_is_intake` | R |
| F45 | shape-only transpose | R-O2 | `test_G03_N_shape_only_transpose_need_fact_intake` | R |
| F46 | square matrix + approved override (decision file) | R-O5, R-O6 | `test_G03_P_square_resolved_by_override_intake`; `test_G03_N_square_without_decision_need_fact_intake` (same inputs, decision omitted) | R (replaces the earlier non-square override fixture; non-square override stays covered by `test_G03_P_valid_override_non_square` in the unit file) |
| F47 | characteristics + whole-column projection | R-N2, R-N3, R-C3 | `test_M03_P_whole_column_projection_intake` | R |
| F48 | value map with an unmapped value | R-N3 | `test_M03_N_unmapped_value_fails_closed_intake` | R |

Checks performed on this table (static, by reading): every requirement R-G/R-D/R-M/R-O/R-N/R-C/R-V/R-X appears in at least one test row; every fixture maps to at least one named test; no two fixtures share an identical purpose (F34 and F35 differ in failure mode and evidence and are kept, F41/F42 differ in decision presence); no fixture covers a requirement without a unit-level counterpart except R-C1…R-C8, which are integration-only by nature. Not verified: that the named tests exist (they do not yet).

## Part 4 — OD-09/Stage-0 coverage

| Aspect | Test |
|---|---|
| no scientific derived outputs on Stage-0 failure | R-C1 |
| diagnostic `records.json` / `provenance.json` allowed and explanatory | R-C1 (evidence `decisions_applied: false`, `scientific_processing: "not_performed"`; provenance has only the V-02 step) |
| declared study passed explicitly | R-D4, R-C2 |
