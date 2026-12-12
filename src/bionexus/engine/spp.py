"""Per-study preparation into linear CPM on canonical genes (SP-P, stage S4).

T-01 (count proportions): x / Σx over the study's own uploaded universe × 1e6, per
sample. The log step, log2(CPM + c_P), is applied per group at integration (T-03, D4:
one c per group). Accepted inputs (design §4, D6):

- R1 ``counts``            integer counts; a non-integer value → NEED_FACT (T-07)
- R2 ``estimated_counts``  fractional estimated counts; never rounded (T-01, T-07)
- R3 ``CPM``/``TMM``/``DESeq2``/``UQ``  one scalar per sample times counts only (D6);
  the integer-lattice check is supporting evidence, a contradiction → NEED_FACT.
  SP-P output equals CPM; the source's composition correction is not carried over.

Refused: TPM/RPKM/FPKM (SP-T), gene-specific factors, quantile, RUV/ComBat, VST/rlog
and anything undeclared. Order as in SP-T (plan §2.6): parse → sample ledger → T-07
linear checks → R-06 NA → per-sample closure → N-01/N-02 mapping → N-03 v0.2 ladder.
Nothing here zero-fills, imputes, rounds, or infers a representation.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..provenance import sha256_file
from ..records import Outcome
from .mapping import map_ids
from .model import (NAMESPACES, READ_ASSIGNMENT, SPP_REFUSED_METHODS, SPP_REPRESENTATIONS,
                    SPT_REPRESENTATIONS, Exclusion, PinnedAnnotation, StudyRun, StudyUpload)
from ._num import close_column, column_total
from .parse import ParseError, read_matrix
from .spt import _exclude_study, _mark_ledger, _n03_ladder, _record, _sample_ledger

CPM_TOTAL = 1_000_000.0
# Lattice check (D6 supporting evidence): a value is testable when its printed precision
# bounds k = x / min_nonzero to better than this; at least LATTICE_MIN_TESTABLE testable
# values are needed for the check to be informative; LATTICE_FRACTION on the lattice
# counts as supported (same criterion as the s3i TPM lattice evidence).
LATTICE_TESTABLE_TOL = 0.1
LATTICE_MIN_TESTABLE = 20
LATTICE_FRACTION = 0.99
D6_NOTE = ("SP-P output equals CPM; the source's {method} composition correction is not "
           "carried over (D6)")


def r3_lattice(col: np.ndarray, places: np.ndarray) -> dict:
    """Integer-lattice evidence for one R3 sample: values ÷ the smallest non-zero value
    ≈ integers within each value's printed precision. Reads values; changes nothing."""
    nz = col > 0
    if nz.sum() == 0:
        return {"testable": 0, "on_lattice": 0, "fraction": None, "informative": False}
    v = col[nz]
    p = places[nz].astype(np.float64)
    i_min = int(np.argmin(v))
    m = float(v[i_min])
    k = v / m
    tol = 0.5 * 10.0 ** p / m + k * (0.5 * 10.0 ** p[i_min]) / m
    tol = tol + 8 * np.finfo(np.float64).eps * k
    testable = tol < LATTICE_TESTABLE_TOL
    on = np.abs(k - np.round(k)) <= tol
    n_t = int(testable.sum())
    n_on = int((on & testable).sum())
    frac = (n_on / n_t) if n_t else None
    return {"testable": n_t, "on_lattice": n_on, "fraction": frac,
            "smallest_nonzero": m, "informative": n_t >= LATTICE_MIN_TESTABLE}


def prepare_spp_study(upload: StudyUpload, annotation: PinnedAnnotation) -> StudyRun:
    sid = upload.study_id
    rep = upload.declared_representation
    run = StudyRun(study_id=sid, status="admitted", matrix_sha256=None, metadata_sha256=None,
                   representation=rep, representation_class=SPP_REPRESENTATIONS.get(rep),
                   annotation=annotation, upload=upload, space="SP-P")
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

    # Representation admissibility for SP-P (T-01 eligibility; D6; T-07; R-02).
    if rep == "unknown":
        return _exclude_study(run, "T-07", Outcome.NOT_ASSESSABLE,
                              "declared representation 'unknown' is unverified/unavailable: not admissible to SP-P",
                              "verify or declare counts (R1), estimated_counts (R2), or per-sample CPM/TMM/DESeq2/UQ (R3); unverified unknown matrices enter exploratory SP-T")
    if rep in SPT_REPRESENTATIONS:
        return _exclude_study(run, "T-01", Outcome.NOT_ASSESSABLE,
                              f"declared representation '{rep}' is length-normalized (R4/R5): "
                              "not admissible to SP-P",
                              "TPM/RPKM/FPKM enter SP-T; or upload counts")
    if rep in SPP_REFUSED_METHODS:
        return _exclude_study(run, "T-07", Outcome.NOT_ASSESSABLE,
                              f"'{rep}' is not one scalar per sample times counts (D6)",
                              "upload counts or a less-processed file (CPM/TMM/DESeq2/UQ)")
    if rep not in SPP_REPRESENTATIONS:
        return _exclude_study(run, "T-07", Outcome.NOT_ASSESSABLE,
                              f"declared representation '{rep}' is not admissible to SP-P",
                              "declare counts, estimated_counts, or a per-sample-scaled "
                              "normalization (CPM, TMM, DESeq2, UQ)")
    if not (upload.representation_citation or "").strip():
        return _exclude_study(run, "R-02", Outcome.NEED_FACT,
                              "representation is declared without documentation",
                              "cite where the representation is documented")
    if upload.id_namespace not in NAMESPACES:
        return _exclude_study(run, "N-01", Outcome.NOT_ASSESSABLE,
                              f"gene identifier namespace '{upload.id_namespace}' is not supported",
                              "provide Ensembl gene IDs, HGNC symbols or Entrez GeneIDs")
    if upload.read_assignment not in READ_ASSIGNMENT:
        raise ValueError(f"read_assignment must be one of {sorted(READ_ASSIGNMENT)}")

    try:
        parsed = read_matrix(upload.matrix_path)
    except ParseError as exc:
        return _exclude_study(run, "G-02", Outcome.BLOCKED, str(exc), "upload a well-formed matrix")
    run.source_row_count = len(parsed.row_labels)

    summary_rows = [label for label in parsed.row_labels if label.startswith("__")]
    if summary_rows:
        return _exclude_study(run, "R-05", Outcome.NEED_FACT,
                              f"{len(summary_rows)} row(s) look like quantifier summary rows "
                              f"({', '.join(summary_rows[:3])}); they would enter the closure "
                              "denominator",
                              "confirm whether these rows are genes, or upload the matrix without them",
                              {"summary_rows": summary_rows})

    finite = parsed.values[~np.isnan(parsed.values)]
    if finite.size and (finite < 0).any():
        return _exclude_study(run, "T-07", Outcome.BLOCKED,
                              "negative values: not a linear count/CPM matrix",
                              "if the matrix is logged, declare it as R6-A with base and offset (S5)")
    integer_valued = bool(finite.size and np.all(finite == np.floor(finite)))
    cls = run.representation_class
    if cls == "R1" and not integer_valued:
        n_frac = int((finite != np.floor(finite)).sum())
        return _exclude_study(run, "T-07", Outcome.NEED_FACT,
                              f"{n_frac} non-integer value(s) in a matrix declared as counts (R1)",
                              "confirm the representation; fractional estimated counts are "
                              "declared as estimated_counts (R2) and are never rounded",
                              {"non_integer_values": n_frac})
    run.records.append(_record("T-07.linear", "T-07", sid, Outcome.PASS,
                               {"representation": rep, "class": cls,
                                "integer_valued": integer_valued,
                                "non_integer_values": int((finite != np.floor(finite)).sum())},
                               "linear, non-negative values; no rounding applied"
                               + (" (R2 fractional values kept as uploaded)" if cls == "R2" else "")))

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
        run.exclusions.append(Exclusion("sample", sid, samples[j], "T-01", Outcome.NEED_FACT.value,
                                        reason, "check this sample's values"))
        _mark_ledger(run, samples[j], reason)
    if zero:
        keep = [j for j in range(len(samples)) if j not in zero]
        samples = [samples[j] for j in keep]
        values = values[:, keep]
        places = places[:, keep]
    if not samples:
        return _exclude_study(run, "T-01", Outcome.NEED_FACT, "every sample sums to zero",
                              "check the matrix values")

    if cls == "R3":
        lattice = {s: r3_lattice(values[:, j], places[:, j]) for j, s in enumerate(samples)}
        bad = [s for s, ev in lattice.items()
               if ev["informative"] and ev["fraction"] < LATTICE_FRACTION]
        if bad:
            return _exclude_study(run, "T-01", Outcome.NEED_FACT,
                                  f"{len(bad)} sample(s) contradict the declared per-sample "
                                  f"scaling ({rep}): values ÷ smallest non-zero value are not "
                                  "integers (D6 lattice check)",
                                  "confirm the normalization method, or upload counts",
                                  {"samples": bad, "lattice": {s: lattice[s] for s in bad}})
        run.records.append(_record("T-01.r3_lattice", "T-01", sid, Outcome.PASS,
                                   {"method": rep, "lattice": lattice,
                                    "not_informative": [s for s, ev in lattice.items()
                                                        if not ev["informative"]]},
                                   "D6 supporting evidence: no contradiction of per-sample scaling"))
        run.limitations.append(f"{sid}: " + D6_NOTE.format(method=rep))

    # T-01 closure over the study's own uploaded universe.
    closed = np.empty_like(values)
    for j, sample in enumerate(samples):
        total = column_total(values[:, j])
        run.closure.append({"sample": sample, "original_sum": total,
                            "factor": CPM_TOTAL / total,
                            "action": "T-01 per-sample closure to CPM over the uploaded universe"})
        closed[:, j] = close_column(values[:, j], total, CPM_TOTAL)
    if not (upload.universe_citation or "").strip():
        run.limitations.append(f"Q limitation: {sid} quantification universe not documented "
                               "complete; CPM denominator uses the uploaded universe (R-05)")
    run.records.append(_record("T-01.closure", "T-01", sid, Outcome.PASS,
                               {"closure": run.closure, "representation": rep, "class": cls},
                               "per-sample closure to CPM over the study's own uploaded universe"))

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

    additive = cls in {"R1", "R2"}
    genes: list[str] = []
    rows: list[np.ndarray] = []
    for canonical in sorted(groups):
        idx = groups[canonical]
        if len(idx) == 1:
            row = closed[idx[0]]
        else:
            row = _n03_ladder(run, upload, canonical, [labels[i] for i in idx], closed[idx],
                              additive=additive, unit="CPM")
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
    # Linear values in the run's space (CPM here); field name kept for the shared pipeline.
    run.linear_tpm = pd.DataFrame(np.vstack(rows), index=genes, columns=samples)
    run.sample_info = pd.DataFrame([kept[s] for s in samples], index=samples)
    return run
