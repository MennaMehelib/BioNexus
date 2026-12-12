"""Per-study preparation into linear TPM on canonical genes (SP-T, stage S1).

Order (plan §2.6, design §4): parse → sample ledger (M-01/M-03, E-8) →
linear-representation checks (T-07) → R-06 NA → per-sample closure
(R4: D3 closure; R5: T-02) over the study's own uploaded universe → N-01/N-02
mapping on the pinned annotation → N-03 v0.2 ladder. T-03 (log2(x + c_T)) is
applied per group at integration so one c is used per group (D4).

Nothing here zero-fills, imputes, rounds, or infers a representation.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .. import rule_versions
from .mapping import map_ids
from ..provenance import sha256_file
from ..records import AssessmentRecord, Outcome
from .model import (NAMESPACES, READ_ASSIGNMENT, SPT_REPRESENTATIONS,
                    T02_V02_REPRESENTATIONS, Exclusion,
                    PinnedAnnotation, StudyRun, StudyUpload)
from ._num import close_column, column_total, sum_rows
from .parse import ParseError, read_matrix

TPM_TOTAL = 1_000_000.0


def _record(check_id: str, rule_id: str, scope: str, outcome: Outcome, evidence: dict,
            basis: str, limitations: tuple[str, ...] = ()) -> AssessmentRecord:
    return AssessmentRecord(check_id=check_id, rule_id=rule_id,
                            rule_version=rule_versions.rule_version(rule_id), scope=scope,
                            outcome=outcome, evidence=evidence, confidence=None,
                            limitations=limitations, decision_basis=basis)


def _exclude_study(run: StudyRun, rule_id: str, outcome: Outcome, reason: str,
                   unlock: str, evidence: dict | None = None) -> StudyRun:
    run.status = "excluded"
    run.linear_tpm = None
    run.sample_info = None
    run.records.append(_record(f"{rule_id}.study", rule_id, run.study_id, outcome,
                               evidence or {}, reason))
    run.exclusions.append(Exclusion("study", run.study_id, run.study_id, rule_id,
                                    outcome.value, reason, unlock))
    run.questions.append({"study": run.study_id, "level": "study", "rule_id": rule_id,
                          "question": unlock, "reason": reason})
    return run


def _read_metadata(upload: StudyUpload) -> pd.DataFrame:
    path = Path(upload.metadata_path)
    sep = "," if path.name.lower().endswith(".csv") else "\t"
    table = pd.read_csv(path, sep=sep, dtype=str, keep_default_na=False)
    if upload.sample_column not in table:
        raise ValueError(f"metadata lacks the sample column '{upload.sample_column}'")
    for column in (upload.tissue_column, upload.condition_column):
        if column not in table:
            table[column] = ""
    if upload.donor_column and upload.donor_column not in table:
        table[upload.donor_column] = ""
    return table


ORIGINAL_LABEL_COLUMNS = ("tissue_original", "condition_original")


def _sample_ledger(run: StudyRun, upload: StudyUpload, sample_ids: tuple[str, ...]
                   ) -> dict[str, dict]:
    """M-01 tier 1 (exact ID) matching; M-03 tissue required; condition missing kept (E-8)."""
    kept: dict[str, dict] = {}
    if upload.metadata_path is None:
        for sample in sample_ids:
            reason = "no metadata uploaded: tissue unknown"
            run.sample_ledger.append({"study": run.study_id, "sample": sample, "tissue": "",
                                      "condition": "", "donor_id": "", "status": "excluded",
                                      "reason": reason})
            run.exclusions.append(Exclusion("sample", run.study_id, sample, "M-03",
                                            Outcome.NEED_FACT.value, reason,
                                            "upload sample metadata with tissue"))
        run.questions.append({"study": run.study_id, "level": "sample", "rule_id": "M-03",
                              "question": "Upload sample metadata with sample_id and tissue",
                              "samples_unlocked": len(sample_ids)})
        return kept
    table = _read_metadata(upload)
    by_id: dict[str, list[dict]] = {}
    for row in table.to_dict("records"):
        by_id.setdefault(str(row[upload.sample_column]).strip(), []).append(row)
    missing_tissue: list[str] = []
    for sample in sample_ids:
        rows = by_id.get(sample, [])
        status, reason, tissue, condition, donor_id = "included", "", "", "", ""
        originals: dict[str, str] = {}
        if not rows:
            status, reason = "excluded", "no exact metadata match (M-01 tier 1)"
            rule, unlock, outcome = "M-01", "add a metadata row with this exact sample_id", Outcome.NEED_FACT
        else:
            distinct = {tuple(sorted(r.items())) for r in rows}
            if len(distinct) > 1:
                status, reason = "excluded", "duplicate metadata rows with different values (M-04)"
                rule, unlock, outcome = "M-04", "resolve the conflicting metadata rows", Outcome.NEED_FACT
            else:
                tissue = str(rows[0][upload.tissue_column]).strip()
                condition = str(rows[0][upload.condition_column]).strip()
                if upload.donor_column and upload.donor_column in rows[0]:
                    raw_donor = str(rows[0][upload.donor_column])
                    # M-05 requires exact study-qualified donor IDs (never normalize/strip characters).
                    donor_id = raw_donor if raw_donor.strip() else ""
                originals = {k: str(rows[0][k]) for k in ORIGINAL_LABEL_COLUMNS
                             if k in rows[0]}
                if not tissue:
                    status, reason = "excluded", "tissue missing (M-03)"
                    rule, unlock, outcome = "M-03", "provide the tissue for this sample", Outcome.NEED_FACT
                    missing_tissue.append(sample)
        run.sample_ledger.append({"study": run.study_id, "sample": sample, "tissue": tissue,
                                  "condition": condition, "donor_id": donor_id, **originals,
                                  "status": status, "reason": reason})
        if status == "excluded":
            run.exclusions.append(Exclusion("sample", run.study_id, sample, rule,
                                            outcome.value, reason, unlock))
            continue
        if not condition:
            run.records.append(_record("M-03.condition", "M-03", f"{run.study_id}:{sample}",
                                       Outcome.NEED_FACT, {"sample": sample},
                                       "condition missing; sample integrated (E-8)"))
        kept[sample] = {"tissue": tissue, "condition": condition, "donor_id": donor_id, **originals}
    if missing_tissue:
        run.questions.append({"study": run.study_id, "level": "sample", "rule_id": "M-03",
                              "question": f"Provide tissue for {len(missing_tissue)} sample(s)",
                              "samples_unlocked": len(missing_tissue)})
    return kept


def d3_printed_precision_tolerance(col: np.ndarray, places: np.ndarray,
                                   total: float) -> tuple[float, dict]:
    """D3 printed-precision tolerance for one sample (Owner-approved clarification,
    2026-12-06). A correctly rounded printed value lies within half a unit of its last
    displayed digit, so:
      rounding term = Σ over nonzero values of 0.5 · 10^last_place(value)
      zero term     = n_zero · 0.5 · 10^finest_place (the finest place the column displays;
                      a true value at least that large would have printed as nonzero)
      fp term       = n · ε · |sum|  (floating-point summation bound, unchanged)
    Each term is computed from the tokens as printed; no value is rounded or changed."""
    n = col.shape[0]
    nonzero = col != 0
    p = places[nonzero].astype(np.float64)
    rounding = math.fsum((0.5 * 10.0 ** p).tolist())
    finest = int(places[nonzero].min()) if nonzero.any() else 0
    n_zero = int(n - nonzero.sum())
    zero_term = n_zero * 0.5 * 10.0 ** finest
    fp = n * float(np.finfo(np.float64).eps) * abs(total)
    tolerance = rounding + zero_term + fp
    evidence = {"method": "per-value printed-precision bound (D3, 2026-12-06)",
                "values": n, "nonzero_values": int(nonzero.sum()), "zero_values": n_zero,
                "finest_place": finest,
                "coarsest_place": int(places[nonzero].max()) if nonzero.any() else 0,
                "rounding_term": rounding, "zero_term": zero_term, "fp_term": fp}
    return tolerance, evidence


def _close_r4(run: StudyRun, values: np.ndarray, samples: list[str],
              places: np.ndarray) -> np.ndarray | None:
    """D3: re-close TPM per sample over the study's own genes when outside tolerance."""
    out = values.copy()
    for j, sample in enumerate(samples):
        total = column_total(values[:, j])
        tolerance, evidence = d3_printed_precision_tolerance(values[:, j], places[:, j], total)
        entry = {"sample": sample, "original_sum": total, "residual": total - TPM_TOTAL,
                 "tolerance": tolerance, "precision_evidence": evidence}
        if total > TPM_TOTAL + tolerance:
            _exclude_study(run, "R-05", Outcome.NEED_FACT,
                           f"sample {sample} sums to {total!r} > 1e6 beyond printed-precision "
                           f"tolerance {tolerance!r}: not consistent with TPM (D3)",
                           "state how these values were produced (TPM, or another representation)",
                           {"sample": sample, "sum": total, "residual": total - TPM_TOTAL,
                            "tolerance": tolerance, "precision_evidence": evidence})
            return None
        if abs(total - TPM_TOTAL) <= tolerance:
            entry.update(factor=1.0, action="unchanged: sum within printed-precision tolerance",
                         retained_fraction=1.0)
        elif upload_filtered := getattr(run.upload, "filtered_tpm_universe", False):
            # Confirmed filtered TPM matrix (column sum < 1e6 due to gene filtering / restricted
            # feature universe): preserve uploaded values verbatim without silent re-normalization
            # or spurious T-02 re-closure limitations (AMEND-V1-J02-0.3).
            _ = upload_filtered
            entry.update(
                factor=1.0,
                action="unchanged: confirmed filtered TPM universe preserved without re-closure",
                retained_fraction=total / TPM_TOTAL,
            )
        else:
            factor = TPM_TOTAL / total
            out[:, j] = close_column(values[:, j], total, TPM_TOTAL)
            entry.update(factor=factor, action="re-closed over the study's uploaded genes (D3)",
                         retained_fraction=total / TPM_TOTAL)
            run.limitations.append(
                f"Q limitation: {run.study_id}:{sample} TPM re-closed over the uploaded genes; "
                f"retained fraction {total / TPM_TOTAL:.6g} of the original TPM total (R-05, D3)")
        run.closure.append(entry)
    return out


def _t02_version_at_least(minimum: tuple[int, ...]) -> bool:
    current = tuple(int(x) for x in rule_versions.rule_version("T-02").split("."))
    return current >= minimum


def _t02(run: StudyRun, values: np.ndarray, samples: list[str]) -> np.ndarray:
    out = np.empty_like(values)
    for j, sample in enumerate(samples):
        total = column_total(values[:, j])
        run.closure.append({"sample": sample, "original_sum": total,
                            "factor": TPM_TOTAL / total,
                            "action": "T-02 per-sample closure over the uploaded universe"})
        out[:, j] = close_column(values[:, j], total, TPM_TOTAL)
    return out


def _n03_ladder(run: StudyRun, upload: StudyUpload, canonical: str, labels: list[str],
                rows: np.ndarray, *, additive: bool = True,
                unit: str = "TPM") -> np.ndarray | None:
    """N-03 v0.2: steps 1–4 in order; first match wins. Returns the gene row or None."""
    nonzero = [bool(np.any(r != 0)) for r in rows]
    decision = {"gene": canonical, "source_rows": labels}
    if all(np.array_equal(rows[0], r) for r in rows[1:]) and nonzero[0]:
        decision.update(step=1, kept_row=labels[0], action="identical non-zero rows; kept one")
        result = rows[0].copy()
    elif sum(nonzero) <= 1:
        keep = nonzero.index(True) if any(nonzero) else 0
        decision.update(step=2, kept_row=labels[keep],
                        action="all rows but the kept row are zero in every sample")
        result = rows[keep].copy()
    elif (additive and upload.read_assignment in {"exclusive", "fractional"}
          and upload.read_assignment_citation and upload.read_assignment_citation.strip()):
        decision.update(step=3, action=f"summed: additive {unit} with {upload.read_assignment} "
                                       "read assignment")
        result = sum_rows(rows)
        if upload.read_assignment == "exclusive":
            note = (f"{run.study_id}: ambiguous reads dropped by source quantifier "
                    "(N-03 step 3, exclusive assignment)")
            if note not in run.limitations:
                run.limitations.append(note)
    else:
        decision.update(step=4, action=("excluded for this study: no exclusive/fractional "
                                        "read-assignment evidence") if additive else
                        ("excluded for this study: representation is not additive "
                         "(N-03 step 3 lists R1, R2, R4, R5 after T-02)"))
        run.exclusions.append(Exclusion(
            "gene", run.study_id, canonical, "N-03", Outcome.NEED_FACT.value,
            f"{len(labels)} source rows map to this gene and cannot be combined exactly",
            "state the counting tool and its multi-assignment mode"))
        result = None
    run.n03_decisions.append(decision)
    return result


def prepare_spt_study(upload: StudyUpload, annotation: PinnedAnnotation) -> StudyRun:
    sid = upload.study_id
    run = StudyRun(study_id=sid, status="admitted", matrix_sha256=None, metadata_sha256=None,
                   representation=upload.declared_representation,
                   representation_class=SPT_REPRESENTATIONS.get(upload.declared_representation),
                   annotation=annotation, upload=upload)
    try:
        run.matrix_sha256 = sha256_file(upload.matrix_path)
        if upload.metadata_path is not None:
            run.metadata_sha256 = sha256_file(upload.metadata_path)
    except OSError as exc:
        return _exclude_study(run, "G-04", Outcome.BLOCKED, f"input unreadable: {exc}",
                              "upload a readable file")
    run.records.append(_record("G-04.input_hash", "G-04", sid, Outcome.PASS,
                               {"matrix_sha256": run.matrix_sha256,
                                "metadata_sha256": run.metadata_sha256},
                               "input hashes recorded"))

    # Representation admissibility for SP-T (design §4; T-07; R-02).
    if upload.declared_representation not in SPT_REPRESENTATIONS:
        return _exclude_study(
            run, "T-07", Outcome.NOT_ASSESSABLE,
            f"declared representation '{upload.declared_representation}' is not admissible to SP-T",
            "counts/CPM enter SP-P or SP-C (stage S4); logged data need an R6-A record (S5); "
            "or upload a TPM/RPKM/FPKM matrix")
    if (upload.declared_representation in T02_V02_REPRESENTATIONS
            and not _t02_version_at_least((0, 2))):
        return _exclude_study(
            run, "T-02", Outcome.NOT_ASSESSABLE,
            f"{upload.declared_representation} needs T-02 v0.2; the rule register records "
            f"T-02 v{rule_versions.rule_version('T-02')}",
            "the register moves T-02 to v0.2 by an Owner-visible change (Rule Cards amendment)")
    if run.representation_class == "R_UNK":
        run.records.append(_record(
            "R-02.unknown_scale",
            "R-02",
            sid,
            Outcome.LIMITATION,
            {
                "representation": "unknown",
                "verification_layer": upload.representation_verification_layer or "unavailable",
                "exploratory_only": True,
            },
            "expression scale is unknown/unavailable; preserved verbatim without scale assumption for default Exploratory Analysis & Pattern Discovery purpose",
            limitations=(
                f"{sid}: expression scale is unknown/unavailable; values are preserved verbatim without re-scaling for Exploratory Analysis & Pattern Discovery.",
            ),
        ))
        run.limitations.append(
            f"{sid}: expression scale is unknown/unavailable; values are preserved verbatim without scale assumption (Exploratory Analysis & Pattern Discovery only)."
        )
    elif not (upload.representation_citation or "").strip():
        return _exclude_study(run, "R-02", Outcome.NEED_FACT,
                              "representation is declared without documentation",
                              "cite where the representation is documented")
    if run.representation_class == "R5" and not (upload.quantifier_family or "").strip():
        return _exclude_study(run, "T-02", Outcome.NEED_FACT,
                              "T-02 requires one identified quantifier family",
                              "name the quantification software that produced the RPKM/FPKM/FPKM-UQ")
    if upload.id_namespace not in NAMESPACES:
        return _exclude_study(run, "N-01", Outcome.NOT_ASSESSABLE,
                              f"gene identifier namespace '{upload.id_namespace}' is not supported",
                              "provide Ensembl gene IDs, HGNC symbols or Entrez GeneIDs (custom IDs: N-04 deferred)")
    if upload.read_assignment not in READ_ASSIGNMENT:
        raise ValueError(f"read_assignment must be one of {sorted(READ_ASSIGNMENT)}")

    try:
        parsed = read_matrix(upload.matrix_path)
    except ParseError as exc:
        return _exclude_study(run, "G-02", Outcome.BLOCKED, str(exc), "upload a well-formed matrix")
    run.source_row_count = len(parsed.row_labels)

    summary_rows = [label for label in parsed.row_labels if label.startswith("__")]
    if summary_rows:
        # Quantifier summary rows (e.g. __no_feature) are not features; they would enter
        # closure denominators. X-02 forbids automatic filtering, so ask.
        return _exclude_study(run, "R-05", Outcome.NEED_FACT,
                              f"{len(summary_rows)} row(s) look like quantifier summary rows "
                              f"({', '.join(summary_rows[:3])}); they would enter the closure "
                              "denominator",
                              "confirm whether these rows are genes, or upload the matrix without them",
                              {"summary_rows": summary_rows})

    finite = parsed.values[~np.isnan(parsed.values)]
    if finite.size and (finite < 0).any():
        return _exclude_study(run, "T-07", Outcome.BLOCKED,
                              "negative values: not a linear TPM/RPKM/FPKM matrix",
                              "if the matrix is logged, declare it as R6-A with base and offset (S5)")
    if finite.size and np.all(finite == np.floor(finite)) and run.representation_class != "R_UNK":
        outcome = Outcome.BLOCKED if run.representation_class == "R5" else Outcome.NEED_FACT
        return _exclude_study(run, "T-07", outcome,
                              f"every value is an integer: possible counts declared as "
                              f"{upload.declared_representation}",
                              "confirm the representation; counts enter SP-P/SP-C (S4)")

    # Sample ledger (metadata), then R-06 over retained samples.
    kept = _sample_ledger(run, upload, parsed.sample_ids)
    for lim in upload.metadata_limitations:
        run.limitations.append(f"M-03 tissue evidence ({sid}, approved metadata decision): {lim}")
    col_index = [parsed.sample_ids.index(s) for s in parsed.sample_ids if s in kept]
    samples = [parsed.sample_ids[i] for i in col_index]
    values = parsed.values[:, col_index]
    places = parsed.last_places[:, col_index]

    all_na = [j for j in range(len(samples)) if np.isnan(values[:, j]).all()]
    for j in all_na:
        reason = "every value is NA (R-06)"
        run.exclusions.append(Exclusion("sample", sid, samples[j], "R-06", Outcome.NEED_FACT.value,
                                        reason, "upload values for this sample"))
        _mark_ledger(run, samples[j], reason)
    keep_cols = [j for j in range(len(samples)) if j not in all_na]
    samples = [samples[j] for j in keep_cols]
    values = values[:, keep_cols]
    places = places[:, keep_cols]
    if not samples:
        return _exclude_study(run, "M-03", Outcome.NEED_FACT,
                              "no sample remains after metadata and NA checks",
                              "provide metadata (sample_id, tissue) and values for the samples")

    labels = list(parsed.row_labels)
    na_rows = np.isnan(values).any(axis=1)
    for i in np.flatnonzero(na_rows):
        run.exclusions.append(Exclusion("gene", sid, labels[i], "R-06", Outcome.NOTE.value,
                                        "NA in at least one retained sample; excluded, not imputed",
                                        "upload a value for every retained sample"))
    if na_rows.any():
        run.limitations.append(f"{sid}: {int(na_rows.sum())} row(s) with NA excluded before "
                               "closure; denominators use the remaining rows (R-06, R-05)")
    run.na_row_positions = [int(i) for i in np.flatnonzero(na_rows)]
    labels = [label for label, drop in zip(labels, na_rows) if not drop]
    values = values[~na_rows]
    places = places[~na_rows]
    run.records.append(_record("R-06.na", "R-06", sid,
                               Outcome.LIMITATION if na_rows.any() else Outcome.PASS,
                               {"na_rows": int(na_rows.sum()), "na_samples": len(all_na)},
                               "NA rows excluded and listed; no imputation"))

    zero = [j for j in range(len(samples)) if float(values[:, j].sum()) <= 0.0]
    for j in zero:
        reason = "sample total is zero; closure undefined"
        run.exclusions.append(Exclusion("sample", sid, samples[j], "R-05", Outcome.NEED_FACT.value,
                                        reason, "check this sample's values"))
        _mark_ledger(run, samples[j], reason)
    if zero:
        keep = [j for j in range(len(samples)) if j not in zero]
        samples = [samples[j] for j in keep]
        values = values[:, keep]
        places = places[:, keep]
    if not samples:
        return _exclude_study(run, "R-05", Outcome.NEED_FACT, "every sample sums to zero",
                              "check the matrix values")

    if run.representation_class == "R4":
        closed = _close_r4(run, values, samples, places)
        if closed is None:
            return run
        rule = "R-05"
        closure_outcome = Outcome.PASS
        closure_basis = "per-sample closure over the study's own uploaded universe"
    elif run.representation_class == "R_UNK":
        closed = values.copy()
        for j, sample in enumerate(samples):
            total = column_total(values[:, j])
            run.closure.append({
                "sample": sample,
                "original_sum": total,
                "factor": 1.0,
                "action": "unchanged: expression scale unknown/unavailable; preserved verbatim without scale assumption (exploratory only)",
            })
        rule = "R-05"
        closure_outcome = Outcome.LIMITATION
        closure_basis = "expression scale unknown/unavailable; values preserved verbatim without re-closure under default exploratory purpose"
    else:
        closed = _t02(run, values, samples)
        rule = "T-02"
        closure_outcome = Outcome.PASS
        closure_basis = "per-sample closure over the study's own uploaded universe"
        if not (upload.universe_citation or "").strip():
            run.limitations.append(f"Q limitation: {sid} quantification universe not documented "
                                   "complete; TPM denominator uses the uploaded universe (R-05)")
    run.records.append(_record(f"{rule}.closure", rule, sid, closure_outcome,
                               {"closure": run.closure, "representation": upload.declared_representation},
                               closure_basis))

    # Gene identity on the pinned annotation (N-01 / N-02).
    try:
        mapping = map_ids(labels, annotation, upload.id_namespace)
    except ValueError as exc:
        return _exclude_study(run, "N-02", Outcome.NOT_ASSESSABLE,
                              f"gene mapping refused: {exc}",
                              "pin an annotation that supports this identifier namespace")
    rule_map = "N-01" if upload.id_namespace == "ensembl_gene" else "N-02"
    for label, reason in mapping.unresolved.items():
        run.exclusions.append(Exclusion("gene", sid, label, rule_map, Outcome.NOTE.value,
                                        f"unmapped: {reason}", "provide a mappable identifier"))
    groups: dict[str, list[int]] = {}
    for i, label in enumerate(labels):
        target = mapping.mapping.get(label)
        if target is not None:
            groups.setdefault(target, []).append(i)
    run.mapped_row_count = sum(len(v) for v in groups.values())
    run.records.append(_record(f"{rule_map}.mapping", rule_map, sid, Outcome.PASS,
                               {"annotation_release": annotation.release,
                                "annotation_sha256": annotation.sha256,
                                "mapped_rows": run.mapped_row_count,
                                "unresolved_rows": len(mapping.unresolved)},
                               "exact identifiers mapped on the pinned annotation; unresolved listed"))

    genes: list[str] = []
    rows: list[np.ndarray] = []
    for canonical in sorted(groups):
        idx = groups[canonical]
        if len(idx) == 1:
            row = closed[idx[0]]
        else:
            row = _n03_ladder(run, upload, canonical, [labels[i] for i in idx], closed[idx])
            if row is None:
                continue
        genes.append(canonical)
        rows.append(row)
    if run.n03_decisions:
        steps = [d["step"] for d in run.n03_decisions]
        run.records.append(_record("N-03.ladder", "N-03", sid,
                                   Outcome.NEED_FACT if 4 in steps else Outcome.PASS,
                                   {"decisions": run.n03_decisions},
                                   "N-03 v0.2 ladder applied to many-to-one rows"))
        if 4 in steps:
            run.questions.append({"study": sid, "level": "gene", "rule_id": "N-03",
                                  "question": "State the counting tool and its multi-assignment "
                                              "mode (exclusive, fractional or overlap)",
                                  "genes_unlocked": steps.count(4)})
    if not genes:
        return _exclude_study(run, "N-05", Outcome.NOT_ASSESSABLE,
                              "no gene maps to the pinned annotation",
                              "provide Ensembl IDs, HGNC symbols or Entrez GeneIDs from the pinned release")
    run.linear_tpm = pd.DataFrame(np.vstack(rows), index=genes, columns=samples)
    run.sample_info = pd.DataFrame([kept[s] for s in samples], index=samples)
    return run


def _mark_ledger(run: StudyRun, sample: str, reason: str) -> None:
    for entry in run.sample_ledger:
        if entry["sample"] == sample:
            entry["status"], entry["reason"] = "excluded", reason
