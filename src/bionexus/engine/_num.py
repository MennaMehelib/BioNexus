"""Shared numeric kernels so the engine and the V-01 verifier perform identical
floating-point operations (same order of summation, same operand order)."""

from __future__ import annotations

import numpy as np


def column_total(col: np.ndarray) -> float:
    """Sum of one sample's values; sequential order over rows."""
    total = 0.0
    for v in np.asarray(col, dtype=np.float64).tolist():
        total += v
    return total


def sum_rows(rows: np.ndarray) -> np.ndarray:
    """Element-wise sequential sum of k rows (N-03 step 3)."""
    rows = np.asarray(rows, dtype=np.float64)
    acc = rows[0].copy()
    for r in rows[1:]:
        acc = acc + r
    return acc


def close_column(col: np.ndarray, total: float, total_target: float) -> np.ndarray:
    """(x / total) * target, element-wise."""
    return np.asarray(col, dtype=np.float64) / total * total_target


def log2_offset(matrix: np.ndarray, offset: float) -> np.ndarray:
    return np.log2(np.ascontiguousarray(matrix, dtype=np.float64) + offset)
