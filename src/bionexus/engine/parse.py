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


import csv as _csv
import re as _re
from dataclasses import dataclass as _dataclass

INT64_MAX = (1 << 63) - 1
_NONNEG_INT_TOKEN_RE = _re.compile(r"^[0-9]+$")


@_dataclass(frozen=True)
class ParsedIntegerMatrix:
    frame: pd.DataFrame
    sha256: str
    delimiter: str
    n_genes: int
    n_samples: int
    na_mask: np.ndarray | None = None


def exact_int64_sum(values) -> int:
    """Sum exact non-negative integers using Python int, failing on overflow above int64 max."""
    total = 0
    for raw in values:
        if isinstance(raw, bool):
            raise ParseError("Boolean values are not permitted in SP-C exact integer summation")
        if isinstance(raw, np.integer):
            val = int(raw)
        elif isinstance(raw, int):
            val = raw
        else:
            raise ParseError(
                f"Non-integer value {raw!r} ({type(raw).__name__}) is not permitted in SP-C integer summation"
            )
        if val < 0 or val > INT64_MAX:
            raise ParseError(f"Integer value {val} is out of valid int64 non-negative range [0, {INT64_MAX}]")
        total += val
        if total > INT64_MAX:
            raise ParseError(f"Integer summation overflow: sum exceeds int64 max ({INT64_MAX})")
    return total


def _parse_exact_nonneg_int_token(raw_token: str, *, gene_id: str, sample_id: str) -> int:
    tok = raw_token.strip()
    if tok == "" or tok in NA_TOKENS:
        raise ParseError(f"Missing or NA token {raw_token!r} at ({gene_id}, {sample_id}) in SP-C raw counts")
    if tok.startswith("-"):
        raise ParseError(f"Negative value {tok!r} at ({gene_id}, {sample_id}) is not permitted in SP-C raw counts")
    if not _NONNEG_INT_TOKEN_RE.fullmatch(tok):
        raise ParseError(
            f"Malformed or non-integer token {tok!r} at ({gene_id}, {sample_id}) in SP-C raw counts; "
            "expected non-negative exact integer token without decimal or exponent formatting"
        )
    val = int(tok)
    if val < 0 or val > INT64_MAX:
        raise ParseError(
            f"Integer count {tok!r} at ({gene_id}, {sample_id}) exceeds int64 maximum ({INT64_MAX})"
        )
    return val


def read_integer_matrix(path: Path, *, allow_na: bool = False) -> ParsedIntegerMatrix:
    """Parse an SP-C matrix directly from text integer tokens to int64 without float64 coercion."""
    import hashlib
    p = Path(path)
    raw_bytes = p.read_bytes()
    sha = hashlib.sha256(raw_bytes).hexdigest()
    text = _read_text(p)
    sep = _delimiter(p)
    nonempty_lines = [line for line in text.splitlines() if line.strip() != ""]
    if not nonempty_lines:
        raise ParseError(f"Matrix file is empty: {p}")
    rows_raw = list(_csv.reader(nonempty_lines, delimiter=sep))
    header = [h.strip() for h in rows_raw[0]]
    if len(header) < 2:
        raise ParseError(f"Matrix {p} must have a gene ID column and at least one sample column")
    sample_ids = header[1:]
    if any(s == "" for s in sample_ids):
        raise ParseError(f"Empty sample column header in {p}")
    if len(set(sample_ids)) != len(sample_ids):
        seen: set[str] = set()
        dups = [s for s in sample_ids if s in seen or seen.add(s)]
        raise ParseError(f"Duplicate sample columns in {p}: {dups[:5]}")
    gene_ids: list[str] = []
    seen_genes: set[str] = set()
    parsed_rows: list[list[int]] = []
    na_rows_bool: list[list[bool]] = []
    expected_cols = len(header)
    for row_idx, cells in enumerate(rows_raw[1:], start=2):
        if len(cells) != expected_cols:
            raise ParseError(
                f"Ragged row {row_idx} in {p}: expected {expected_cols} columns, got {len(cells)}"
            )
        gene_id = cells[0].strip()
        if gene_id == "" or gene_id in NA_TOKENS:
            raise ParseError(f"Empty or NA gene_id at row {row_idx} in {p}")
        if gene_id in seen_genes:
            raise ParseError(f"Duplicate gene_id {gene_id!r} at row {row_idx} in {p}")
        seen_genes.add(gene_id)
        gene_ids.append(gene_id)
        row_vals: list[int] = []
        row_na: list[bool] = []
        for sample_id, raw_tok in zip(sample_ids, cells[1:]):
            tok = raw_tok.strip()
            if allow_na and tok != "" and tok in NA_TOKENS:
                row_vals.append(0)
                row_na.append(True)
            else:
                row_vals.append(_parse_exact_nonneg_int_token(raw_tok, gene_id=gene_id, sample_id=sample_id))
                row_na.append(False)
        parsed_rows.append(row_vals)
        na_rows_bool.append(row_na)
    if not gene_ids:
        raise ParseError(f"Matrix {p} contains header only and zero gene rows")
    arr = np.array(parsed_rows, dtype=np.int64)
    na_mask = np.array(na_rows_bool, dtype=bool)
    frame = pd.DataFrame(arr, index=gene_ids, columns=sample_ids, dtype=np.int64)
    return ParsedIntegerMatrix(
        frame=frame,
        sha256=sha,
        delimiter=sep,
        n_genes=len(gene_ids),
        n_samples=len(sample_ids),
        na_mask=na_mask,
    )


def write_integer_matrix(frame: pd.DataFrame, path: Path) -> None:
    """Validate exact int64 non-negative integers and serialize without float conversion."""
    if not isinstance(frame, pd.DataFrame):
        raise ParseError("write_integer_matrix requires a pandas DataFrame")
    if frame.dtypes.apply(lambda dt: dt == np.bool_).any():
        raise ParseError("Boolean columns are not permitted in write_integer_matrix")
    lines = ["\t".join(["gene_id", *[str(c) for c in frame.columns]])]
    for label, (_, row) in zip(frame.index, frame.iterrows()):
        tokens: list[str] = [str(label)]
        for col, raw in zip(frame.columns, row.tolist()):
            if isinstance(raw, bool):
                raise ParseError(f"Boolean value {raw!r} at ({label}, {col}) is not permitted in write_integer_matrix")
            if not isinstance(raw, (int, np.integer)):
                raise ParseError(
                    f"Non-integer value {raw!r} ({type(raw).__name__}) at ({label}, {col}) "
                    "is not permitted in write_integer_matrix"
                )
            val = int(raw)
            if val < 0 or val > INT64_MAX:
                raise ParseError(
                    f"Integer value {val} at ({label}, {col}) out of valid int64 range [0, {INT64_MAX}]"
                )
            tokens.append(str(val))
        lines.append("\t".join(tokens))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
