"""Gated R-04 (log base/offset documentation) and T-04 (log inversion) logic.

Both rules have status ACCEPT_GATED in rules_register.json and remain disabled
by default. Every public entrypoint calls RuleRegistry.require_enabled(...) and
raises RuleDisabled unless explicitly authorized.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import rule_versions
from .records import AssessmentRecord, Outcome
from .rules import RuleRegistry

_DEFAULT_ZERO_TOL = 1e-12


def _extract_numeric_matrix(matrix: pd.DataFrame) -> tuple[np.ndarray | None, str | None]:
    if not isinstance(matrix, pd.DataFrame):
        return None, "input must be a pandas DataFrame"
    if matrix.shape[0] == 0 or matrix.shape[1] == 0:
        return None, "matrix must have at least one gene row and one sample column"
    if any(dt == np.bool_ for dt in matrix.dtypes):
        return None, "boolean columns are not valid log-scale expression values"
    arr = matrix.to_numpy(copy=True)
    if arr.dtype == object:
        out = np.empty(arr.shape, dtype=np.float64)
        for i in range(arr.shape[0]):
            for j in range(arr.shape[1]):
                cell = arr[i, j]
                if isinstance(cell, (bool, np.bool_)):
                    return None, "boolean cells are not valid log-scale expression values"
                if cell is None or cell is pd.NA:
                    out[i, j] = np.nan
                    continue
                if isinstance(cell, (int, float, np.integer, np.floating)):
                    fval = float(cell)
                    if math.isnan(fval):
                        out[i, j] = np.nan
                    elif not math.isfinite(fval):
                        return None, "non-finite value (inf/-inf) is not permitted"
                    else:
                        out[i, j] = fval
                else:
                    return None, f"non-numeric cell {cell!r} at ({i}, {j})"
        return out, None
    if not (np.issubdtype(arr.dtype, np.floating) or np.issubdtype(arr.dtype, np.integer)):
        return None, f"unsupported dtype {arr.dtype}"
    out = arr.astype(np.float64, copy=True)
    na_mask = np.isnan(out)
    finite = out[~na_mask]
    if finite.size and not np.isfinite(finite).all():
        return None, "non-finite value (inf/-inf) is not permitted"
    return out, None


def _is_valid_number(value: object) -> bool:
    return (
        not isinstance(value, (bool, np.bool_))
        and isinstance(value, (int, float, np.integer, np.floating))
        and math.isfinite(float(value))
    )


def _min_tie_supporting_evidence(finite: np.ndarray) -> dict:
    min_val = float(np.min(finite))
    max_val = float(np.max(finite))
    tie_tol = 1e-12 * max(1.0, abs(min_val))
    tie_count = int((np.abs(finite - min_val) <= tie_tol).sum())
    return {
        "n_finite": int(finite.size),
        "observed_min": min_val,
        "observed_max": max_val,
        "min_tie_count": tie_count,
        "min_tie_fraction": float(tie_count / finite.size),
        "supporting_evidence_only": True,
    }


def assess_r04_log_evidence(
    matrix: pd.DataFrame,
    *,
    scope: str,
    documented_base: float | None,
    documented_offset: float | None,
    documentation_citation: str | None,
    registry: RuleRegistry | None = None,
) -> AssessmentRecord:
    """R-04 (ACCEPT_GATED): verify documented log base and offset with min-tie supporting evidence.

    Minimum-value ties are computed strictly as supporting evidence and never infer
    or replace missing base or offset documentation.
    """
    reg = registry if registry is not None else RuleRegistry()
    reg.require_enabled("R-04")
    r_ver = rule_versions.rule_version("R-04")

    values, parse_err = _extract_numeric_matrix(matrix)
    if parse_err is not None or values is None:
        return AssessmentRecord(
            check_id="R-04.log_scale_evidence",
            rule_id="R-04",
            rule_version=r_ver,
            scope=scope,
            outcome=Outcome.NOT_ASSESSABLE,
            evidence={"error": parse_err},
            confidence=None,
            limitations=(),
            decision_basis=f"R-04 matrix not assessable: {parse_err}",
        )

    na_mask = np.isnan(values)
    finite = values[~na_mask]
    if finite.size == 0:
        return AssessmentRecord(
            check_id="R-04.log_scale_evidence",
            rule_id="R-04",
            rule_version=r_ver,
            scope=scope,
            outcome=Outcome.NOT_ASSESSABLE,
            evidence={"n_finite": 0, "n_na": int(na_mask.sum())},
            confidence=None,
            limitations=(),
            decision_basis="R-04 matrix contains no finite values",
        )

    tie_ev = _min_tie_supporting_evidence(finite)
    has_citation = isinstance(documentation_citation, str) and bool(documentation_citation.strip())
    if documented_base is None or documented_offset is None or not has_citation:
        missing = []
        if documented_base is None:
            missing.append("documented_base")
        if documented_offset is None:
            missing.append("documented_offset")
        if not has_citation:
            missing.append("documentation_citation")
        return AssessmentRecord(
            check_id="R-04.log_scale_evidence",
            rule_id="R-04",
            rule_version=r_ver,
            scope=scope,
            outcome=Outcome.NEED_FACT,
            evidence={
                "missing": missing,
                "supporting_min_ties": tie_ev,
            },
            confidence=None,
            limitations=(),
            decision_basis=(
                f"R-04 requires documented log base, offset, and citation ({', '.join(missing)} missing); "
                "minimum-value ties cannot substitute for documentation"
            ),
        )

    if not _is_valid_number(documented_base) or float(documented_base) <= 1.0:
        return AssessmentRecord(
            check_id="R-04.log_scale_evidence",
            rule_id="R-04",
            rule_version=r_ver,
            scope=scope,
            outcome=Outcome.BLOCKED,
            evidence={"documented_base": documented_base, "supporting_min_ties": tie_ev},
            confidence=None,
            limitations=(),
            decision_basis="R-04 invalid documented log base (must be finite > 1.0)",
        )
    if not _is_valid_number(documented_offset) or float(documented_offset) < 0.0:
        return AssessmentRecord(
            check_id="R-04.log_scale_evidence",
            rule_id="R-04",
            rule_version=r_ver,
            scope=scope,
            outcome=Outcome.BLOCKED,
            evidence={"documented_offset": documented_offset, "supporting_min_ties": tie_ev},
            confidence=None,
            limitations=(),
            decision_basis="R-04 invalid documented log offset (must be finite >= 0.0)",
        )

    base = float(documented_base)
    offset = float(documented_offset)
    min_val = tie_ev["observed_min"]
    max_val = tie_ev["observed_max"]

    if offset == 0.0:
        with np.errstate(over="ignore", under="ignore", invalid="ignore"):
            lin_min = float(np.power(base, min_val))
            lin_max = float(np.power(base, max_val))
        if not (math.isfinite(lin_min) and math.isfinite(lin_max)) or lin_min <= 0.0:
            return AssessmentRecord(
                check_id="R-04.log_scale_evidence",
                rule_id="R-04",
                rule_version=r_ver,
                scope=scope,
                outcome=Outcome.BLOCKED,
                evidence={
                    "offset_regime": "zero_offset_strictly_positive",
                    "documented_base": base,
                    "documented_offset": offset,
                    "inverted_min": lin_min,
                    "inverted_max": lin_max,
                    "supporting_min_ties": tie_ev,
                },
                confidence=None,
                limitations=(),
                decision_basis=(
                    "R-04 with c = 0 requires strictly positive finite inverted values (x > 0); "
                    "observed log values underflow to <= 0 or overflow"
                ),
            )
        return AssessmentRecord(
            check_id="R-04.log_scale_evidence",
            rule_id="R-04",
            rule_version=r_ver,
            scope=scope,
            outcome=Outcome.PASS,
            evidence={
                "offset_regime": "zero_offset_strictly_positive",
                "strictly_positive_required": True,
                "documented_base": base,
                "documented_offset": offset,
                "documentation_citation": documentation_citation.strip(),
                "expected_min_at_zero": None,
                "supporting_min_ties": tie_ev,
            },
            confidence=None,
            limitations=("c = 0 log scale requires strictly positive linear values (x > 0); log(0) undefined",),
            decision_basis=(
                f"R-04 documented log base={base}, offset=0.0 (strictly positive x > 0) "
                f"with citation; {tie_ev['min_tie_count']} minimum tie(s) recorded as supporting evidence"
            ),
        )

    expected_min_at_zero = math.log(offset, base)
    contradiction_tol = 1e-9 * max(1.0, abs(expected_min_at_zero))
    if min_val < expected_min_at_zero - contradiction_tol:
        return AssessmentRecord(
            check_id="R-04.log_scale_evidence",
            rule_id="R-04",
            rule_version=r_ver,
            scope=scope,
            outcome=Outcome.NEED_FACT,
            evidence={
                "offset_regime": "positive_offset",
                "documented_base": base,
                "documented_offset": offset,
                "expected_min_at_zero": expected_min_at_zero,
                "observed_min": min_val,
                "delta_below_expected_zero": float(expected_min_at_zero - min_val),
                "supporting_min_ties": tie_ev,
            },
            confidence=None,
            limitations=(),
            decision_basis=(
                f"observed minimum {min_val} is below documented log_{base}({offset})={expected_min_at_zero:.6g}, "
                "which contradicts non-negative linear counts/expression"
            ),
        )

    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        lin_max = float(np.power(base, max_val) - offset)
    if not math.isfinite(lin_max):
        return AssessmentRecord(
            check_id="R-04.log_scale_evidence",
            rule_id="R-04",
            rule_version=r_ver,
            scope=scope,
            outcome=Outcome.BLOCKED,
            evidence={
                "offset_regime": "positive_offset",
                "documented_base": base,
                "documented_offset": offset,
                "observed_max": max_val,
                "supporting_min_ties": tie_ev,
            },
            confidence=None,
            limitations=(),
            decision_basis="R-04 log values overflow float64 upon inversion",
        )

    return AssessmentRecord(
        check_id="R-04.log_scale_evidence",
        rule_id="R-04",
        rule_version=r_ver,
        scope=scope,
        outcome=Outcome.PASS,
        evidence={
            "offset_regime": "positive_offset",
            "strictly_positive_required": False,
            "documented_base": base,
            "documented_offset": offset,
            "documentation_citation": documentation_citation.strip(),
            "expected_min_at_zero": expected_min_at_zero,
            "abs_delta_min_from_expected_zero": float(abs(min_val - expected_min_at_zero)),
            "supporting_min_ties": tie_ev,
        },
        confidence=None,
        limitations=(),
        decision_basis=(
            f"R-04 documented log base={base}, offset={offset} verified against documentation; "
            f"min ties ({tie_ev['min_tie_count']}/{tie_ev['n_finite']}) recorded as supporting evidence"
        ),
    )


def invert_t04_log_matrix(
    matrix: pd.DataFrame,
    *,
    scope: str,
    documented_base: float | None,
    documented_offset: float | None,
    documentation_citation: str | None,
    r04_record: AssessmentRecord | None = None,
    registry: RuleRegistry | None = None,
) -> tuple[pd.DataFrame | None, AssessmentRecord]:
    """T-04 (ACCEPT_GATED): invert y = log_b(x + c) -> x = b^y - c with documented base and c."""
    reg = registry if registry is not None else RuleRegistry()
    reg.require_enabled("R-04")
    reg.require_enabled("T-04")
    t_ver = rule_versions.rule_version("T-04")

    if r04_record is not None and r04_record.outcome is not Outcome.PASS:
        return None, AssessmentRecord(
            check_id="T-04.invert_log",
            rule_id="T-04",
            rule_version=t_ver,
            scope=scope,
            outcome=r04_record.outcome,
            evidence={"r04_check_id": r04_record.check_id, "r04_outcome": r04_record.outcome.value},
            confidence=None,
            limitations=(),
            decision_basis=f"T-04 inversion refused: R-04 record outcome is {r04_record.outcome.value}",
        )

    values, parse_err = _extract_numeric_matrix(matrix)
    if parse_err is not None or values is None:
        return None, AssessmentRecord(
            check_id="T-04.invert_log",
            rule_id="T-04",
            rule_version=t_ver,
            scope=scope,
            outcome=Outcome.NOT_ASSESSABLE,
            evidence={"error": parse_err},
            confidence=None,
            limitations=(),
            decision_basis=f"T-04 matrix not assessable: {parse_err}",
        )

    has_citation = isinstance(documentation_citation, str) and bool(documentation_citation.strip())
    if documented_base is None or documented_offset is None or not has_citation:
        return None, AssessmentRecord(
            check_id="T-04.invert_log",
            rule_id="T-04",
            rule_version=t_ver,
            scope=scope,
            outcome=Outcome.NEED_FACT,
            evidence={
                "has_base": documented_base is not None,
                "has_offset": documented_offset is not None,
                "has_citation": has_citation,
            },
            confidence=None,
            limitations=(),
            decision_basis="T-04 cannot invert log-scale data without documented base, offset c, and citation",
        )

    if (
        not _is_valid_number(documented_base)
        or float(documented_base) <= 1.0
        or not _is_valid_number(documented_offset)
        or float(documented_offset) < 0.0
    ):
        return None, AssessmentRecord(
            check_id="T-04.invert_log",
            rule_id="T-04",
            rule_version=t_ver,
            scope=scope,
            outcome=Outcome.BLOCKED,
            evidence={"documented_base": documented_base, "documented_offset": documented_offset},
            confidence=None,
            limitations=(),
            decision_basis="T-04 invalid log base (must be > 1) or offset (must be >= 0)",
        )

    base = float(documented_base)
    offset = float(documented_offset)
    na_mask = np.isnan(values)
    finite_y = values[~na_mask]
    if finite_y.size == 0:
        return None, AssessmentRecord(
            check_id="T-04.invert_log",
            rule_id="T-04",
            rule_version=t_ver,
            scope=scope,
            outcome=Outcome.NOT_ASSESSABLE,
            evidence={"n_finite": 0, "n_na": int(na_mask.sum())},
            confidence=None,
            limitations=(),
            decision_basis="T-04 matrix contains no finite log values to invert",
        )

    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        powered = np.power(base, finite_y)
        linear_vals = powered - offset

    if not np.isfinite(linear_vals).all():
        return None, AssessmentRecord(
            check_id="T-04.invert_log",
            rule_id="T-04",
            rule_version=t_ver,
            scope=scope,
            outcome=Outcome.BLOCKED,
            evidence={"base": base, "offset": offset, "reason": "non_finite_inversion"},
            confidence=None,
            limitations=(),
            decision_basis="T-04 log inversion produced non-finite values (overflow or NaN)",
        )

    clamped_count = 0
    if offset == 0.0:
        non_pos = int((linear_vals <= 0.0).sum())
        if non_pos > 0:
            return None, AssessmentRecord(
                check_id="T-04.invert_log",
                rule_id="T-04",
                rule_version=t_ver,
                scope=scope,
                outcome=Outcome.BLOCKED,
                evidence={
                    "offset_regime": "zero_offset_strictly_positive",
                    "non_positive_inverted_count": non_pos,
                    "min_inverted": float(np.min(linear_vals)),
                },
                confidence=None,
                limitations=(),
                decision_basis=(
                    f"T-04 c = 0 requires strictly positive inverted values (x > 0); "
                    f"{non_pos} value(s) <= 0.0 rejected"
                ),
            )
    else:
        cancel_tol = _DEFAULT_ZERO_TOL * max(1.0, offset)
        true_neg = int((linear_vals < -cancel_tol).sum())
        if true_neg > 0:
            return None, AssessmentRecord(
                check_id="T-04.invert_log",
                rule_id="T-04",
                rule_version=t_ver,
                scope=scope,
                outcome=Outcome.BLOCKED,
                evidence={
                    "offset_regime": "positive_offset",
                    "negative_inverted_count": true_neg,
                    "min_inverted": float(np.min(linear_vals)),
                },
                confidence=None,
                limitations=(),
                decision_basis=(
                    f"T-04 inversion produced {true_neg} negative value(s) below -{cancel_tol:.3e}"
                ),
            )
        near_zero_neg = (linear_vals < 0.0) & (linear_vals >= -cancel_tol)
        clamped_count = int(near_zero_neg.sum())
        if clamped_count:
            linear_vals = np.where(near_zero_neg, 0.0, linear_vals)

    out_arr = np.full(values.shape, np.nan, dtype=np.float64)
    out_arr[~na_mask] = linear_vals
    out_frame = pd.DataFrame(out_arr, index=matrix.index.copy(), columns=matrix.columns.copy())

    return out_frame, AssessmentRecord(
        check_id="T-04.invert_log",
        rule_id="T-04",
        rule_version=t_ver,
        scope=scope,
        outcome=Outcome.PASS,
        evidence={
            "base": base,
            "offset": offset,
            "offset_regime": "zero_offset_strictly_positive" if offset == 0.0 else "positive_offset",
            "documentation_citation": documentation_citation.strip(),
            "n_inverted": int(linear_vals.size),
            "n_na_preserved": int(na_mask.sum()),
            "cancellation_clamped_count": clamped_count,
            "inverted_min": float(np.min(linear_vals)),
            "inverted_max": float(np.max(linear_vals)),
        },
        confidence=None,
        limitations=(
            ("c = 0: strictly positive x > 0 verified for all finite cells",) if offset == 0.0 else ()
        ),
        decision_basis=f"T-04 inverted log_{base}(x + {offset}) to linear scale deterministically",
    )
