"""Per-study preparation for uncorrected raw integer counts on canonical genes (SP-C).

Accepted inputs:
- R1 ``counts``: exact non-negative int64 integer counts parsed directly from text
  integer tokens without float64 coercion, scaling, library-size closure, or logging.

Refused:
- Length-normalized formats (TPM/RPKM/FPKM/FPKM-UQ -> SP-T)
- Fractional estimated_counts (R2 -> SP-P)
- Normalized/scaled counts (CPM/TMM/DESeq2/UQ -> SP-P)
- Non-per-sample / disabled methods (quantile, gene_specific, RUV, ComBat, ComBat-seq, VST, rlog)
- Negative values, -0, fractional/decimal values (even .0), scientific notation, malformed
  tokens, missing representation citations, or values / N-03 / sample sums exceeding int64 max.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..provenance import sha256_file
from ..records import Outcome
from .mapping import map_ids
from .model import (
    NAMESPACES,
    READ_ASSIGNMENT,
    SPC_REPRESENTATIONS,
    SPP_REFUSED_METHODS,
    SPT_REPRESENTATIONS,
    Exclusion,
    PinnedAnnotation,
    StudyRun,
    StudyUpload,
)
from .parse import INT64_MAX, ParseError, exact_int64_sum, read_integer_matrix
from .spt import _exclude_study, _mark_ledger, _record, _sample_ledger


def _n03_int64_ladder(
    run: StudyRun,
    upload: StudyUpload,
    canonical: str,
    labels: list[str],
    rows: np.ndarray,
) -> tuple[np.ndarray | None, str | None]:
    """N-03 v0.2 ladder over exact int64 rows without float conversion."""
    nonzero = [bool(np.any(r != 0)) for r in rows]
    decision: dict[str, object] = {"gene": canonical, "source_rows": labels}
    if all(np.array_equal(rows[0], r) for r in rows[1:]) and nonzero[0]:
        decision.update(step=1, kept_row=labels[0], action="identical non-zero rows; kept one")
        result: np.ndarray | None = rows[0].astype(np.int64, copy=True)
    elif sum(nonzero) <= 1:
        keep = nonzero.index(True) if any(nonzero) else 0
        decision.update(
            step=2,
            kept_row=labels[keep],
            action="all rows but the kept row are zero in every sample",
        )
        result = rows[keep].astype(np.int64, copy=True)
    elif (
        upload.read_assignment in {"exclusive", "fractional"}
        and upload.read_assignment_citation
        and upload.read_assignment_citation.strip()
    ):
        col_sums: list[int] = []
        for j in range(rows.shape[1]):
            try:
                col_sums.append(exact_int64_sum(rows[:, j]))
            except ParseError as exc:
                return None, f"N-03 step 3 sum for {canonical} overflows int64: {exc}"
        decision.update(
            step=3,
            action=f"summed: additive exact raw counts with {upload.read_assignment} read assignment",
        )
        result = np.array(col_sums, dtype=np.int64)
        if upload.read_assignment == "exclusive":
            note = (
                f"{run.study_id}: ambiguous reads dropped by source quantifier "
                "(N-03 step 3, exclusive assignment)"
            )
            if note not in run.limitations:
                run.limitations.append(note)
    else:
        decision.update(
            step=4,
            action="excluded for this study: no exclusive/fractional read-assignment evidence",
        )
        run.exclusions.append(
            Exclusion(
                "gene",
                run.study_id,
                canonical,
                "N-03",
                Outcome.NEED_FACT.value,
                f"{len(labels)} source rows map to this gene and cannot be combined exactly",
                "state the counting tool and its multi-assignment mode",
            )
        )
        result = None
    run.n03_decisions.append(decision)
    return result, None


def prepare_spc_study(upload: StudyUpload, annotation: PinnedAnnotation) -> StudyRun:
    sid = upload.study_id
    rep = upload.declared_representation
    run = StudyRun(
        study_id=sid,
        status="admitted",
        matrix_sha256=None,
        metadata_sha256=None,
        representation=rep,
        representation_class=SPC_REPRESENTATIONS.get(rep),
        annotation=annotation,
        upload=upload,
        space="SP-C",
    )
    try:
        run.matrix_sha256 = sha256_file(upload.matrix_path)
        if upload.metadata_path is not None:
            run.metadata_sha256 = sha256_file(upload.metadata_path)
    except OSError as exc:
        return _exclude_study(
            run,
            "G-04",
            Outcome.BLOCKED,
            f"input unreadable: {exc}",
            "upload a readable file",
        )
    run.records.append(
        _record(
            "G-04.input_hash",
            "G-04",
            sid,
            Outcome.PASS,
            {"matrix_sha256": run.matrix_sha256, "metadata_sha256": run.metadata_sha256},
            "input hashes recorded",
        )
    )

    if rep == "unknown":
        return _exclude_study(
            run,
            "T-07",
            Outcome.NOT_ASSESSABLE,
            "declared representation 'unknown' is unverified/unavailable: not admissible to SP-C",
            "verify uncorrected raw integer counts (R1) for SP-C; unverified unknown matrices enter exploratory SP-T",
        )
    if rep in SPT_REPRESENTATIONS:
        return _exclude_study(
            run,
            "T-07",
            Outcome.NOT_ASSESSABLE,
            f"declared representation '{rep}' is length-normalized (R4/R5): not admissible to SP-C",
            "TPM/RPKM/FPKM enter SP-T; upload uncorrected raw integer counts (R1) for SP-C",
        )
    if rep in SPP_REFUSED_METHODS:
        return _exclude_study(
            run,
            "T-07",
            Outcome.NOT_ASSESSABLE,
            f"'{rep}' is not uncorrected raw integer counts (D6, T-07); disabled/refused in SP-C",
            "upload uncorrected raw integer counts (R1); ComBat-seq remains disabled in V1",
        )
    if rep == "estimated_counts":
        return _exclude_study(
            run,
            "T-07",
            Outcome.NOT_ASSESSABLE,
            "declared representation 'estimated_counts' (R2) is not raw integer counts: not admissible to SP-C",
            "estimated_counts enters SP-P; SP-C requires uncorrected raw integer counts (R1)",
        )
    if rep in {"CPM", "TMM", "DESeq2", "UQ"}:
        return _exclude_study(
            run,
            "T-07",
            Outcome.NOT_ASSESSABLE,
            f"declared representation '{rep}' (R3) is normalized and not admissible to SP-C",
            "scaled/normalized counts enter SP-P; SP-C requires uncorrected raw integer counts (R1)",
        )
    if rep not in SPC_REPRESENTATIONS:
        return _exclude_study(
            run,
            "T-07",
            Outcome.NOT_ASSESSABLE,
            f"declared representation '{rep}' is not admissible to SP-C",
            "declare counts (R1) containing exact non-negative integer counts",
        )
    if not (upload.representation_citation or "").strip():
        return _exclude_study(
            run,
            "R-02",
            Outcome.NEED_FACT,
            "representation is declared without documentation",
            "cite where the representation is documented",
        )
    if upload.id_namespace not in NAMESPACES:
        return _exclude_study(
            run,
            "N-01",
            Outcome.NOT_ASSESSABLE,
            f"gene identifier namespace '{upload.id_namespace}' is not supported",
            "provide Ensembl gene IDs, HGNC symbols or Entrez GeneIDs",
        )
    if upload.read_assignment not in READ_ASSIGNMENT:
        raise ValueError(f"read_assignment must be one of {sorted(READ_ASSIGNMENT)}")

    try:
        parsed = read_integer_matrix(upload.matrix_path, allow_na=True)
    except ParseError as exc:
        msg = str(exc)
        rule = (
            "T-07"
            if any(
                k in msg
                for k in ("Negative value", "Non-integer", "non-integer", "Malformed", "exceeds int64")
            )
            else "G-02"
        )
        return _exclude_study(
            run,
            rule,
            Outcome.BLOCKED,
            msg,
            "upload a well-formed non-negative exact int64 raw count matrix without rounding or decimals",
        )

    row_labels = [str(g) for g in parsed.frame.index]
    sample_ids = [str(s) for s in parsed.frame.columns]
    raw_arr = parsed.frame.to_numpy(dtype=np.int64, copy=False)
    na_mask = parsed.na_mask if parsed.na_mask is not None else np.zeros(raw_arr.shape, dtype=bool)
    run.source_row_count = len(row_labels)

    summary_rows = [label for label in row_labels if label.startswith("__")]
    if summary_rows:
        return _exclude_study(
            run,
            "R-05",
            Outcome.NEED_FACT,
            f"{len(summary_rows)} row(s) look like quantifier summary rows "
            f"({', '.join(summary_rows[:3])}); they cannot enter canonical count matrices",
            "confirm whether these rows are genes, or upload the matrix without them",
            {"summary_rows": summary_rows},
        )

    kept = _sample_ledger(run, upload, tuple(sample_ids))
    for lim in upload.metadata_limitations:
        run.limitations.append(f"M-03 tissue evidence ({sid}, approved metadata decision): {lim}")
    col_index = [sample_ids.index(s) for s in sample_ids if s in kept]
    samples = [sample_ids[i] for i in col_index]
    values = raw_arr[:, col_index]
    values_na = na_mask[:, col_index]

    all_na = [j for j in range(len(samples)) if bool(values_na[:, j].all())]
    for j in all_na:
        reason = "every value is NA (R-06)"
        run.exclusions.append(
            Exclusion("sample", sid, samples[j], "R-06", Outcome.NEED_FACT.value, reason, "upload values for this sample")
        )
        _mark_ledger(run, samples[j], reason)
    keep_cols = [j for j in range(len(samples)) if j not in all_na]
    samples = [samples[j] for j in keep_cols]
    values = values[:, keep_cols]
    values_na = values_na[:, keep_cols]
    if not samples:
        return _exclude_study(
            run,
            "M-03",
            Outcome.NEED_FACT,
            "no sample remains after metadata and NA checks",
            "provide metadata (sample_id, tissue) and values for the samples",
        )

    na_rows = values_na.any(axis=1)
    for i in np.flatnonzero(na_rows):
        run.exclusions.append(
            Exclusion(
                "gene",
                sid,
                row_labels[i],
                "R-06",
                Outcome.NOTE.value,
                "NA in at least one retained sample; excluded, not imputed",
                "upload an exact integer value for every retained sample",
            )
        )
    if na_rows.any():
        run.limitations.append(
            f"{sid}: {int(na_rows.sum())} row(s) with NA excluded without imputation (R-06)"
        )
    run.na_row_positions = [int(i) for i in np.flatnonzero(na_rows)]
    labels = [label for label, drop in zip(row_labels, na_rows) if not drop]
    values = values[~na_rows]
    run.records.append(
        _record(
            "R-06.na",
            "R-06",
            sid,
            Outcome.LIMITATION if na_rows.any() else Outcome.PASS,
            {"na_rows": int(na_rows.sum()), "na_samples": len(all_na)},
            "NA rows excluded and listed; no imputation",
        )
    )
    if not labels:
        return _exclude_study(
            run,
            "R-06",
            Outcome.NEED_FACT,
            "every row contains NA in at least one retained sample",
            "upload complete integer counts without NA across retained samples",
        )

    zero_cols: list[int] = []
    sample_totals: dict[str, int] = {}
    for j, sample in enumerate(samples):
        try:
            col_total = exact_int64_sum(values[:, j])
        except ParseError as exc:
            return _exclude_study(
                run,
                "T-07",
                Outcome.BLOCKED,
                str(exc),
                f"reduce/verify sample {sample!r} counts so sample total does not exceed int64 max ({INT64_MAX})",
            )
        if col_total == 0:
            zero_cols.append(j)
            reason = "sample total is zero; zero-count sample excluded"
            run.exclusions.append(
                Exclusion("sample", sid, sample, "T-07", Outcome.NEED_FACT.value, reason, "check this sample's values")
            )
            _mark_ledger(run, sample, reason)
        else:
            sample_totals[sample] = col_total

    if zero_cols:
        keep = [j for j in range(len(samples)) if j not in zero_cols]
        samples = [samples[j] for j in keep]
        values = values[:, keep]
    if not samples:
        return _exclude_study(
            run,
            "T-07",
            Outcome.NEED_FACT,
            "every sample sums to zero",
            "check the matrix values",
        )

    run.records.append(
        _record(
            "T-07.linear",
            "T-07",
            sid,
            Outcome.PASS,
            {
                "representation": rep,
                "class": "R1",
                "integer_valued": True,
                "exact_int64": True,
                "non_integer_values": 0,
            },
            "exact non-negative int64 counts validated without float64 coercion or rounding",
        )
    )

    for sample in samples:
        run.closure.append(
            {
                "sample": sample,
                "original_sum": sample_totals[sample],
                "factor": 1,
                "action": "unchanged raw integer counts preserved without closure or normalization (SP-C)",
            }
        )
    if not (upload.universe_citation or "").strip():
        run.limitations.append(
            f"Q limitation: {sid} quantification universe not documented complete; "
            "SP-C outputs uncorrected raw counts over the uploaded universe (R-05)"
        )
    run.records.append(
        _record(
            "T-07.uncorrected_counts",
            "T-07",
            sid,
            Outcome.PASS,
            {"sample_sums": sample_totals, "representation": rep, "class": "R1"},
            "uncorrected raw integer counts preserved unmodified without normalization, closure, or log transform",
        )
    )

    try:
        mapping = map_ids(labels, annotation, upload.id_namespace)
    except ValueError as exc:
        return _exclude_study(
            run,
            "N-02",
            Outcome.NOT_ASSESSABLE,
            f"gene mapping refused: {exc}",
            "pin an annotation that supports this identifier namespace",
        )
    rule_map = "N-01" if upload.id_namespace == "ensembl_gene" else "N-02"
    for label, reason in mapping.unresolved.items():
        run.exclusions.append(
            Exclusion("gene", sid, label, rule_map, Outcome.NOTE.value, f"unmapped: {reason}", "provide a mappable identifier")
        )
    groups: dict[str, list[int]] = {}
    for i, label in enumerate(labels):
        target = mapping.mapping.get(label)
        if target is not None:
            groups.setdefault(target, []).append(i)
    run.mapped_row_count = sum(len(v) for v in groups.values())
    run.records.append(
        _record(
            f"{rule_map}.mapping",
            rule_map,
            sid,
            Outcome.PASS,
            {
                "annotation_release": annotation.release,
                "annotation_sha256": annotation.sha256,
                "mapped_rows": run.mapped_row_count,
                "unresolved_rows": len(mapping.unresolved),
            },
            "exact identifiers mapped on the pinned annotation; unresolved listed",
        )
    )

    genes: list[str] = []
    rows: list[np.ndarray] = []
    for canonical in sorted(groups):
        idx = groups[canonical]
        if len(idx) == 1:
            row = values[idx[0]].astype(np.int64, copy=True)
        else:
            row, overflow_err = _n03_int64_ladder(run, upload, canonical, [labels[i] for i in idx], values[idx])
            if overflow_err is not None:
                return _exclude_study(
                    run,
                    "T-07",
                    Outcome.BLOCKED,
                    overflow_err,
                    f"summed gene counts must fit within int64 range [0, {INT64_MAX}]",
                )
            if row is None:
                continue
        genes.append(canonical)
        rows.append(row)

    if run.n03_decisions:
        steps = [d["step"] for d in run.n03_decisions]
        run.records.append(
            _record(
                "N-03.ladder",
                "N-03",
                sid,
                Outcome.NEED_FACT if 4 in steps else Outcome.PASS,
                {"decisions": run.n03_decisions},
                "N-03 v0.2 exact-int64 ladder applied to many-to-one rows",
            )
        )
        if 4 in steps:
            run.questions.append(
                {
                    "study": sid,
                    "level": "gene",
                    "rule_id": "N-03",
                    "question": "State the counting tool and its multi-assignment mode (exclusive, fractional or overlap)",
                    "genes_unlocked": steps.count(4),
                }
            )
    if not genes:
        return _exclude_study(
            run,
            "N-05",
            Outcome.NOT_ASSESSABLE,
            "no gene maps to the pinned annotation",
            "provide Ensembl IDs, HGNC symbols or Entrez GeneIDs from the pinned release",
        )

    # Exact int64 matrix stored directly without float64 coercion.
    run.linear_tpm = pd.DataFrame(np.vstack(rows).astype(np.int64, copy=False), index=genes, columns=samples, dtype=np.int64)
    run.sample_info = pd.DataFrame([kept[s] for s in samples], index=samples)
    return run
