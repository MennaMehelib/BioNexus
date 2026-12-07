"""entrez_gene namespace: N-02 Entrez → Ensembl, one-to-one only (engine + V-01)."""

from __future__ import annotations

import dataclasses
import hashlib
from pathlib import Path

import pytest

from bionexus.engine import prepare_spt_study, run_spt_project
from bionexus.engine.mapping import map_entrez_ids
from bionexus.engine.model import PinnedAnnotation
from bionexus.engine.synthetic import build_fixture, gene_id


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def entrez(k: int) -> str:
    return str(1000 + k)


def _annotation(fx, root: Path, *, extra_rows: bool = False) -> PinnedAnnotation:
    """Fixture annotation + an entrez_id column.
    Gene 37: no Entrez. Entrez 9001 → genes 38 and 39 (one-to-many).
    With extra_rows (mapping-only table): Entrez 9036 → gene 36 as well (many-to-one) and
    a multi-valued Entrez cell, which is skipped, never split."""
    src = fx["annotation"].path.read_text(encoding="utf-8").splitlines()
    out = [src[0] + "\tentrez_id"]
    for line in src[1:]:
        k = int(line.split("\t")[0].split(".")[0][4:])
        ent = {37: "", 38: "9001", 39: "9001"}.get(k, entrez(k))
        out.append(f"{line}\t{ent}")
    if extra_rows:
        out.append(f"{gene_id(36)}\tGENE36\t\t9036")
        out.append(f"{gene_id(77)}\tGENE77\t\t1077;1078")
        out.append("\tGENE1999\t\t1999")                    # GeneID without Ensembl
    path = root / ("annotation_entrez_extra.tsv" if extra_rows else "annotation_entrez.tsv")
    path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    return PinnedAnnotation(path, "synthetic-r1+entrez", _sha(path), entrez_column="entrez_id")


@pytest.fixture()
def setup(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    ann = _annotation(fx, tmp_path)
    s1 = next(u for u in fx["uploads"] if u.study_id == "S1")
    lines = s1.matrix_path.read_text(encoding="utf-8").splitlines()
    rows = [lines[0]]
    for line in lines[1:]:
        label, rest = line.split("\t", 1)
        rows.append(f"{entrez(int(label.split('.')[0][4:]))}\t{rest}")
    path = tmp_path / "E1_tpm_entrez.tsv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    e1 = dataclasses.replace(s1, study_id="E1", matrix_path=path, id_namespace="entrez_gene")
    return fx, ann, s1, e1


def test_entrez_mapping_rules(setup, tmp_path):
    fx = setup[0]
    ann = _annotation(fx, tmp_path, extra_rows=True)
    res = map_entrez_ids(["1001", "1037", "9001", "1036", "9036", "ENSG00000000001",
                          "01001", "1077", "1001.1", "1999"], ann)
    assert res.mapping["1001"] == gene_id(1)
    assert res.mapping["1036"] == res.mapping["9036"] == gene_id(36)       # many-to-one
    assert res.unresolved["9001"] == "one_to_many_not_merged"
    assert res.one_to_many["9001"] == (gene_id(38), gene_id(39))
    assert res.unresolved["1037"] == "absent_in_pinned_annotation"     # no Entrez for gene 37
    assert res.unresolved["1999"] == "no_ensembl_cross_reference"
    assert res.unresolved["1077"] == "absent_in_pinned_annotation"         # multi-valued cell
    for bad in ("ENSG00000000001", "01001", "1001.1"):
        assert res.unresolved[bad] == "not_a_bare_entrez_gene_id"
    assert res.annotation_rows_skipped >= 2


def test_entrez_requires_pinned_cross_reference(setup, tmp_path):
    _, ann, _, e1 = setup
    no_col = dataclasses.replace(ann, entrez_column=None)
    run = prepare_spt_study(e1, no_col)
    assert run.status == "excluded"
    assert any("entrez_column" in x.reason for x in run.exclusions)
    bad_hash = dataclasses.replace(ann, sha256="0" * 64)
    assert prepare_spt_study(e1, bad_hash).status == "excluded"


def test_entrez_study_matches_ensembl_study_exactly(setup):
    _, ann, s1, e1 = setup
    a = prepare_spt_study(s1, ann)
    b = prepare_spt_study(e1, ann)
    assert a.status == b.status == "admitted"
    assert list(a.linear_tpm.index) == list(b.linear_tpm.index)
    assert (a.linear_tpm.to_numpy() == b.linear_tpm.to_numpy()).all()
    assert any(r.rule_id == "N-02" for r in b.records)


def test_entrez_and_ensembl_studies_integrate_and_pass_v01(setup, tmp_path):
    _, ann, s1, e1 = setup
    res = run_spt_project([s1, e1], ann, tmp_path / "out")
    assert res["groups"], res["summary"]
    g = res["groups"][0]
    assert g["validation_passed"] is True
    assert set(g["studies"]) == {"S1", "E1"}
