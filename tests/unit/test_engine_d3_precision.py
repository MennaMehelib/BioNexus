"""D3 printed-precision tolerance: per-value bound (Owner-approved clarification 2026-12-06).

Approved: adopt the per-value bound; within the bound keep the sample unchanged (no
re-closure); keep the approved shortfall re-closure with the R-05 Q limitation; keep a
sum above 1e6 beyond the bound at NEED_FACT; keep zero-sum samples excluded.
"""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

from bionexus.engine import prepare_spt_study
from bionexus.engine.parse import PLACE_NA, last_displayed_place, read_matrix
from bionexus.engine.spt import d3_printed_precision_tolerance
from bionexus.engine.synthetic import build_fixture, gene_id

GENES = list(range(1, 37))
EPS = float(np.finfo(np.float64).eps)


def _tokens(fmt: str = "{:.4g}") -> list[list[str]]:
    """Three exactly closed TPM columns over genes 1-36 (one gene near 0.001, the rest large),
    printed to 4 significant digits, so tokens range from '0.001235' to '1.1e+05'."""
    rng = np.random.default_rng(20261206)
    cols = []
    for _ in range(3):
        w = rng.lognormal(0.0, 0.6, size=36)
        w[0] = 0.0
        x = w / w.sum() * (1e6 - 0.001234567)
        x[0] = 0.001234567
        cols.append(x)
    return [[fmt.format(v) for v in row] for row in np.array(cols).T]


def _upload(tmp_path: Path, rows: list[list[str]], genes=GENES, name="S1_sig4.tsv"):
    fx = build_fixture(tmp_path / "inputs")
    s1 = next(u for u in fx["uploads"] if u.study_id == "S1")
    lines = ["gene_id\ts1a\ts1b\ts1c"] + [gene_id(g) + "\t" + "\t".join(r)
                                          for g, r in zip(genes, rows)]
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return fx, dataclasses.replace(s1, study_id="P1", matrix_path=path)


def _old_formula(tokens: list[str]) -> float:
    d = max(max(0, len(t.lower().partition("e")[0].partition(".")[2])
                - (int(t.lower().partition("e")[2]) if "e" in t.lower() else 0)) for t in tokens)
    total = sum(float(t) for t in tokens)
    return len(tokens) * 0.5 * 10.0 ** (-d) + len(tokens) * EPS * abs(total)


@pytest.mark.parametrize("token,place", [
    ("0.001189", -6), ("1680", 0), ("21", 0), ("1.44e+04", 2), ("1.332E+04", 1),
    ("1e+05", 5), ("1.2e-05", -6), ("0", 0), ("0.000", -3), ("1.", 0), (".5", -1),
    ("+1.5e3", 2), ("1_000.25", -2)])
def test_last_displayed_place(token, place):
    assert last_displayed_place(token) == place


def test_parser_keeps_places_and_values_unchanged(tmp_path):
    p = tmp_path / "m.tsv"
    p.write_text("g\ta\tb\nx\t1.44e+04\tNA\ny\t0.001189\t5\n", encoding="utf-8")
    m = read_matrix(p)
    assert m.values[0, 0] == 14400.0 and m.values[1, 0] == 0.001189
    assert m.last_places.tolist() == [[2, PLACE_NA], [-6, 0]]


def test_tolerance_is_sum_of_half_units_plus_zero_and_fp_terms():
    col = np.array([14400.0, 13320.0, 1680.0, 0.001189, 0.5, 0.0])
    places = np.array([2, 1, 0, -6, -1, 0])
    total = float(col.sum())
    tol, ev = d3_printed_precision_tolerance(col, places, total)
    rounding = math.fsum([50, 5, 0.5, 0.5e-6, 0.05])
    assert ev["rounding_term"] == rounding
    assert ev["zero_term"] == 0.5e-6 and ev["finest_place"] == -6 and ev["coarsest_place"] == 2
    assert ev["fp_term"] == 6 * EPS * abs(total)
    assert tol == rounding + 0.5e-6 + 6 * EPS * abs(total)


def test_significant_digit_tpm_within_bound_is_unchanged(tmp_path):
    rows = _tokens()
    assert any("e+04" in t for r in rows for t in r)                 # mixed forms present
    fx, up = _upload(tmp_path, rows)
    run = prepare_spt_study(up, fx["annotation"])
    assert run.status == "admitted", [e.reason for e in run.exclusions]
    cols = list(zip(*rows))
    for j, entry in enumerate(run.closure):
        resid = abs(entry["original_sum"] - 1e6)
        # The previous formula would not have accepted this sample; the per-value bound does.
        assert resid > _old_formula(list(cols[j])), entry
        assert resid <= entry["tolerance"]
        assert entry["factor"] == 1.0 and entry["action"].startswith("unchanged")
        assert entry["residual"] == entry["original_sum"] - 1e6
        assert entry["precision_evidence"]["values"] == 36
    assert not any("re-closed" in lim for lim in run.limitations)
    # values preserved exactly as printed (no re-closure, no rounding)
    got = run.linear_tpm.loc[[gene_id(g) for g in GENES]].to_numpy()
    np.testing.assert_array_equal(got, np.array([[float(t) for t in r] for r in rows]))


def test_sum_above_bound_stays_need_fact(tmp_path):
    rows = _tokens()
    rows[0][1] = "{:.4g}".format(float(rows[0][1]) + 2000)           # +2000 TPM in s1b
    fx, up = _upload(tmp_path, rows)
    run = prepare_spt_study(up, fx["annotation"])
    assert run.status == "excluded"
    ex = run.exclusions[-1]
    assert ex.rule_id == "R-05" and ex.outcome == "need_fact" and "s1b" in ex.reason


def test_shortfall_beyond_bound_keeps_approved_reclosure_and_limitation(tmp_path):
    rows = _tokens()
    big = max(range(36), key=lambda i: float(rows[i][0]))
    keep = [i for i in range(36) if i != big]
    fx, up = _upload(tmp_path, [rows[i] for i in keep], genes=[GENES[i] for i in keep])
    run = prepare_spt_study(up, fx["annotation"])
    assert run.status == "admitted"
    for entry in run.closure:
        assert entry["action"].startswith("re-closed") and entry["factor"] > 1.0
        assert 1e6 - entry["original_sum"] > entry["tolerance"]
    assert sum("R-05, D3" in lim and "retained fraction" in lim for lim in run.limitations) == 3


def test_zero_sum_sample_still_excluded(tmp_path):
    rows = _tokens()
    for r in rows:
        r[2] = "0"
    fx, up = _upload(tmp_path, rows)
    run = prepare_spt_study(up, fx["annotation"])
    assert any(e.item == "s1c" and e.rule_id == "R-05" and "zero" in e.reason
               for e in run.exclusions if e.level == "sample")
    assert [c["sample"] for c in run.closure] == ["s1a", "s1b"]


def test_na_rows_are_removed_from_the_bound(tmp_path):
    rows = _tokens()
    rows[5][1] = "NA"
    fx, up = _upload(tmp_path, rows)
    run = prepare_spt_study(up, fx["annotation"])
    assert all(c["precision_evidence"]["values"] == 35 for c in run.closure)
