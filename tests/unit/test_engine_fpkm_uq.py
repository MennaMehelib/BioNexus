"""S6: FPKM-UQ admitted by T-02 v0.2 only (Rule Cards amendment 2026-12-06).

The register still records T-02 v0.1, so FPKM-UQ is refused today. With T-02 at v0.2
(simulated here; the register itself is not changed), the T-02 per-sample closure gives
exactly the TPM of the same counts.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
import pytest

from bionexus import rule_versions
from bionexus.engine import prepare_spt_study
from bionexus.engine import spt as spt_module
from bionexus.engine.synthetic import build_fixture, gene_id, model, true_tpm

GENES = list(range(1, 37))


def _fpkm_uq_upload(tmp_path: Path, **overrides):
    fx = build_fixture(tmp_path / "inputs")
    s1 = next(u for u in fx["uploads"] if u.study_id == "S1")
    lengths, counts = model()
    c = counts[[g - 1 for g in GENES]][:, 0:3]
    uq = np.quantile(c, 0.75, axis=0)                 # one scalar per sample
    vals = c * 1e9 / (uq[None, :] * lengths[[g - 1 for g in GENES], None])
    lines = ["gene_id\ts1a\ts1b\ts1c"] + [
        gene_id(g) + "\t" + "\t".join(repr(float(v)) for v in vals[i])
        for i, g in enumerate(GENES)]
    path = tmp_path / "S1_fpkm_uq.tsv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    up = dataclasses.replace(s1, study_id="U1", matrix_path=path, declared_representation="FPKM-UQ",
                             representation_citation="synthetic methods: FPKM-UQ",
                             quantifier_family="tool A",
                             universe_citation="synthetic: complete")
    up = dataclasses.replace(up, **overrides)
    expected = true_tpm(counts[:, 0:3], lengths, GENES)
    return fx, up, expected


@pytest.fixture()
def t02_v02(monkeypatch):
    real = rule_versions.rule_version
    monkeypatch.setattr(spt_module.rule_versions, "rule_version",
                        lambda rid: "0.2" if rid == "T-02" else real(rid))


def test_register_still_records_t02_v01():
    assert rule_versions.rule_version("T-02") == "0.1"


def test_fpkm_uq_refused_while_t02_is_v01(tmp_path):
    fx, up, _ = _fpkm_uq_upload(tmp_path)
    run = prepare_spt_study(up, fx["annotation"])
    assert run.status == "excluded"
    ex = run.exclusions[-1]
    assert ex.rule_id == "T-02" and "v0.2" in ex.reason and ex.outcome == "not_assessable"


def test_fpkm_uq_gives_exact_tpm_of_same_counts_under_t02_v02(tmp_path, t02_v02):
    fx, up, expected = _fpkm_uq_upload(tmp_path)
    run = prepare_spt_study(up, fx["annotation"])
    assert run.status == "admitted", [e.reason for e in run.exclusions]
    assert run.representation_class == "R5"
    got = run.linear_tpm.loc[[gene_id(g) for g in GENES]].to_numpy()
    np.testing.assert_allclose(got, expected, rtol=1e-12, atol=0)
    assert any(r.rule_id == "T-02" and r.rule_version == "0.2" for r in run.records)


def test_fpkm_uq_without_quantifier_is_refused(tmp_path, t02_v02):
    fx, up, _ = _fpkm_uq_upload(tmp_path, quantifier_family=None)
    run = prepare_spt_study(up, fx["annotation"])
    assert run.status == "excluded" and run.exclusions[-1].outcome == "need_fact"


def test_fpkm_uq_without_declaration_citation_is_refused(tmp_path, t02_v02):
    fx, up, _ = _fpkm_uq_upload(tmp_path, representation_citation=None)
    run = prepare_spt_study(up, fx["annotation"])
    assert run.status == "excluded" and run.exclusions[-1].rule_id == "R-02"
