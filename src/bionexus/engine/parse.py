"""Single parser contract for matrices (engine and V-01 use the same reader).

Values are read as text and converted with Python ``float`` (correctly rounded),
so a value written with ``repr`` round-trips bit-for-bit. NA tokens become NaN
and are handled by R-06; any other non-numeric or non-finite token is refused.

Before conversion, the place value of each token's last displayed digit is kept
(``last_places``) so D3 can bound printed-precision rounding error per value
(Owner-approved clarification, 2026-12-06). The values themselves are not changed.
"""

from __future__ import annotations

import csv
import gzip
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

MAX_DECOMPRESSED_BYTES = 4 * 1024 ** 3  # resource guard only; no scientific meaning
NA_TOKENS = frozenset({"", "NA", "NaN", "nan", "N/A", "null", "NULL"})


class ParseError(ValueError):
    """G-02: the file cannot be read under the parser contract."""


@dataclass(frozen=True)
class ParsedMatrix:
    values: np.ndarray          # float64, NaN for NA tokens
    row_labels: tuple[str, ...]
    sample_ids: tuple[str, ...]
    decimals: tuple[int, ...]   # maximum printed decimals per column (descriptive)
    # Exponent of each token's last displayed digit ("0.001189" → -6, "1.44e+04" → 2);
    # PLACE_NA where the token is NA. Used by D3's printed-precision bound.
    last_places: np.ndarray | None = None

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.values, index=list(self.row_labels),
                            columns=list(self.sample_ids))


def _delimiter(path: Path) -> str:
    name = path.name.lower()
    if name.endswith(".gz"):
        name = name[:-3]
    if name.endswith((".tsv", ".txt", ".tab")):
        return "	"
    if name.endswith(".csv"):
        return ","
    raise ParseError(f"unsupported matrix file extension: {path.name}")


def _read_text(path: Path) -> str:
    if path.name.lower().endswith(".gz"):
        with gzip.open(path, "rb") as stream:
            data = stream.read(MAX_DECOMPRESSED_BYTES + 1)
        if len(data) > MAX_DECOMPRESSED_BYTES:
            raise ParseError("decompressed matrix exceeds the size limit")
        return data.decode("utf-8-sig")
    return path.read_text(encoding="utf-8-sig")


PLACE_NA = np.iinfo(np.int32).min


def last_displayed_place(token: str) -> int:
    """Exponent of the last displayed digit of a numeric token accepted by ``float``:
    exponent − number of fraction digits. '1.' → 0, '.5' → -1, '+1.5e3' → 2."""
    mantissa, _, exponent = token.replace("_", "").lower().partition("e")
    frac = mantissa.partition(".")[2]
    return (int(exponent) if exponent else 0) - len(frac)


def _printed_decimals(token: str) -> int:
    mantissa, _, exponent = token.lower().partition("e")
    frac = mantissa.partition(".")[2]
    exp = int(exponent) if exponent else 0
    return max(0, len(frac) - exp)


def read_matrix(path: Path) -> ParsedMatrix:
    path = Path(path)
    delimiter = _delimiter(path)
    try:
        text = _read_text(path)
    except (OSError, UnicodeDecodeError, EOFError, gzip.BadGzipFile) as exc:
        raise ParseError(f"unreadable matrix: {type(exc).__name__}") from None
    rows = list(csv.reader(text.splitlines(), delimiter=delimiter))
    rows = [r for r in rows if r]
    if len(rows) < 2:
        raise ParseError("matrix needs a header and at least one gene row")
    header = rows[0]
    sample_ids = tuple(h.strip() for h in header[1:])
    if not sample_ids or any(not s for s in sample_ids):
        raise ParseError("matrix header must name every sample column")
    if len(set(sample_ids)) != len(sample_ids):
        raise ParseError("duplicate sample identifiers in matrix header")
    n = len(sample_ids)
    labels: list[str] = []
    values = np.empty((len(rows) - 1, n), dtype=np.float64)
    decimals = [0] * n
    places = np.full((len(rows) - 1, n), PLACE_NA, dtype=np.int32)
    for i, row in enumerate(rows[1:]):
        if len(row) != n + 1:
            raise ParseError(f"ragged row {i + 2}: expected {n + 1} fields, found {len(row)}")
        labels.append(row[0].strip())
        for j, raw in enumerate(row[1:]):
            token = raw.strip()
            if token in NA_TOKENS:
                values[i, j] = np.nan
                continue
            try:
                number = float(token)
            except ValueError:
                raise ParseError(f"non-numeric value at row {i + 2}, column {j + 2}") from None
            if not math.isfinite(number):
                raise ParseError(f"non-finite value at row {i + 2}, column {j + 2}")
            values[i, j] = number
            decimals[j] = max(decimals[j], _printed_decimals(token))
            places[i, j] = last_displayed_place(token)
    return ParsedMatrix(values, tuple(labels), sample_ids, tuple(decimals), places)


def write_matrix(frame: pd.DataFrame, path: Path) -> None:
    """Write with ``repr`` floats so ``read_matrix`` round-trips exactly."""
    lines = ["\t".join(["gene_id", *[str(c) for c in frame.columns]])]
    arr = frame.to_numpy(dtype=np.float64)
    for label, row in zip(frame.index, arr):
        lines.append("\t".join([str(label), *[repr(float(v)) for v in row]]))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
