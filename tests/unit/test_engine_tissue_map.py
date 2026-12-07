"""Approved tissue label map through metadata decisions (Owner approval 2026-12-06).

M-03 compares canonical tissue only; condition stays a separate field; original labels
are kept beside canonical ones; unmapped conditions stay unresolved (E-8); evidence
limitations stay visible; no sample is excluded and no value changes because of the map.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from bionexus.engine import assess_pair, prepare_spt_study
from bionexus.engine.project import ProjectError, apply_metadata_decisions
from bionexus.engine.synthetic import build_fixture
from bionexus.records import Outcome, State

TISSUE_MAP = {"skin biopsy": "skin", "lesional skin": "skin", "non-lesional skin": "skin"}
LIMITS = ["anatomical body site not stated", "biopsy: 5 mm punch"]


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _raw(tmp_path: Path, name: str, rows: list[tuple[str, str, str]]) -> Path:
    p = tmp_path / name
    p.write_text("geo_accession\tsource_name_ch1\tskin_type\tdiagnosis\n"
                 + "".join(f"{a}\t{b}\t{c}\tAD\n" for a, b, c in rows), encoding="utf-8")
    return p


def _decision(tmp_path, name, raw, matrix, pairs, cond_source, cond_map, limitations=LIMITS):
    doc = {"status": "approved", "decision_id": f"T-{name}", "approved_by": "test",
           "inputs": {"matrix_sha256": sha(matrix), "metadata_sha256": sha(raw)},
           "sample_id_mapping": {"pairs": [{"matrix_id": m, "metadata_id": g} for m, g in pairs]},
           "metadata_projections": [
               {"target_field": "tissue", "source_column": "source_name_ch1",
                "mode": "value_map", "value_map": TISSUE_MAP},
               {"target_field": "condition", "source_column": cond_source,
                "mode": "value_map", "value_map": cond_map}],
           "limitations": limitations}
    path = tmp_path / f"{name}_decisions.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


@pytest.fixture()
def studies(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    s1 = next(u for u in fx["uploads"] if u.study_id == "S1")
    pairs = [("s1a", "s1a"), ("s1b", "s1b"), ("s1c", "s1c")]
    raw_a = _raw(tmp_path, "A_raw.tsv", [("s1a", "skin biopsy", "lesional"),
                                         ("s1b", "skin biopsy", "healthy"),
                                         ("s1c", "skin biopsy", "chronic_lesion")])
    raw_b = _raw(tmp_path, "B_raw.tsv", [("s1a", "lesional skin", ""),
                                         ("s1b", "non-lesional skin", ""),
                                         ("s1c", "lesional skin", "")])
    dec_a = _decision(tmp_path, "A", raw_a, s1.matrix_path, pairs, "skin_type",
                      {"lesional": "lesional", "non-lesional": "non-lesional",
                       "healthy": "healthy"})                    # chronic_lesion left unmapped
    dec_b = _decision(tmp_path, "B", raw_b, s1.matrix_path, pairs, "source_name_ch1",
                      {"lesional skin": "lesional", "non-lesional skin": "non-lesional"})
    out = {}
    for sid, raw, dec in (("A", raw_a, dec_a), ("B", raw_b, dec_b)):
        applied = apply_metadata_decisions(raw, sha(raw), sha(s1.matrix_path), dec,
                                           "geo_accession", tmp_path / f"{sid}_derived.tsv")
        up = dataclasses.replace(s1, study_id=sid, metadata_path=Path(applied["derived_metadata"]),
                                 sample_column="sample_id", tissue_column="tissue",
                                 condition_column="condition",
                                 metadata_limitations=tuple(applied["limitations"]))
        verbatim = dataclasses.replace(s1, study_id=sid, metadata_path=raw,
                                       sample_column="geo_accession",
                                       tissue_column="source_name_ch1",
                                       condition_column="skin_type")
        out[sid] = {"applied": applied, "mapped": up, "verbatim": verbatim, "raw": raw}
    return fx, s1, out


def test_derived_metadata_keeps_original_labels_beside_canonical(studies):
    _, _, st = studies
    a = pd.read_csv(st["A"]["applied"]["derived_metadata"], sep="\t", keep_default_na=False)
    assert list(a.columns) == ["sample_id", "metadata_id", "tissue", "condition",
                               "tissue_original", "condition_original"]
    assert a.tissue.tolist() == ["skin"] * 3
    assert a.tissue_original.tolist() == ["skin biopsy"] * 3
    assert a.condition.tolist() == ["lesional", "healthy", ""]
    assert a.condition_original.tolist() == ["lesional", "healthy", "chronic_lesion"]
    b = pd.read_csv(st["B"]["applied"]["derived_metadata"], sep="\t", keep_default_na=False)
    assert b.tissue_original.tolist() == ["lesional skin", "non-lesional skin", "lesional skin"]
    assert b.condition.tolist() == ["lesional", "non-lesional", "lesional"]
    assert st["A"]["applied"]["limitations"] == LIMITS
    assert st["A"]["applied"]["projection_sources"] == {"tissue": "source_name_ch1",
                                                         "condition": "skin_type"}


def test_conditions_stay_distinct_and_chronic_lesion_unresolved(studies):
    fx, _, st = studies
    run = prepare_spt_study(st["A"]["mapped"], fx["annotation"])
    assert run.status == "admitted"
    led = {e["sample"]: e for e in run.sample_ledger}
    assert {e["status"] for e in led.values()} == {"included"}          # nobody excluded
    assert led["s1b"]["condition"] == "healthy"                          # not non-lesional
    assert led["s1c"]["condition"] == "" and led["s1c"]["condition_original"] == "chronic_lesion"
    e8 = [r for r in run.records if r.check_id == "M-03.condition"]
    assert [r.scope for r in e8] == ["A:s1c"] and e8[0].outcome == Outcome.NEED_FACT
    assert any("anatomical body site not stated" in lim for lim in run.limitations)


def test_map_changes_no_values_and_excludes_no_samples(studies):
    fx, s1, st = studies
    mapped = prepare_spt_study(st["A"]["mapped"], fx["annotation"])
    plain = prepare_spt_study(s1, fx["annotation"])
    assert mapped.samples == plain.samples == ["s1a", "s1b", "s1c"]
    pd.testing.assert_frame_equal(mapped.linear_tpm, plain.linear_tpm)


def test_m03_compares_canonical_tissue_only_and_keeps_limitations_visible(studies):
    fx, _, st = studies
    ann = fx["annotation"]
    va, vb = (prepare_spt_study(st[s]["verbatim"], ann) for s in ("A", "B"))
    before = assess_pair(va, vb)
    tissue = next(r for r in before.records if r.check_id == "M-03.common_tissue")
    assert tissue.outcome == Outcome.BLOCKED and before.state == State.INCOMPATIBLE
    ma, mb = (prepare_spt_study(st[s]["mapped"], ann) for s in ("A", "B"))
    after = assess_pair(ma, mb)
    tissue = next(r for r in after.records if r.check_id == "M-03.common_tissue")
    assert tissue.outcome == Outcome.PASS and tissue.evidence["common_tissues"] == ["skin"]
    ev = next(r for r in after.records if r.check_id == "M-03.tissue_evidence")
    assert ev.outcome == Outcome.LIMITATION
    assert ev.evidence["limitations_by_study"] == {"A": LIMITS, "B": LIMITS}
    # different conditions (healthy / chronic_lesion only in A) do not block tissue matching,
    # and a limitation can never yield plain 'compatible'
    assert after.state != State.COMPATIBLE
    assert set(ma.sample_info.condition) == {"lesional", "healthy", ""}
    assert set(mb.sample_info.condition) == {"lesional", "non-lesional"}


def test_without_limitations_no_tissue_evidence_record(studies, tmp_path):
    fx, s1, st = studies
    pairs = [("s1a", "s1a"), ("s1b", "s1b"), ("s1c", "s1c")]
    dec = _decision(tmp_path, "C", st["B"]["raw"], s1.matrix_path, pairs, "source_name_ch1",
                    {"lesional skin": "lesional", "non-lesional skin": "non-lesional"},
                    limitations=[])
    applied = apply_metadata_decisions(st["B"]["raw"], sha(st["B"]["raw"]), sha(s1.matrix_path),
                                       dec, "geo_accession", tmp_path / "C_derived.tsv")
    up = dataclasses.replace(st["B"]["mapped"], study_id="C",
                             metadata_path=Path(applied["derived_metadata"]),
                             metadata_limitations=())
    a = prepare_spt_study(dataclasses.replace(up, study_id="C1"), fx["annotation"])
    b = prepare_spt_study(up, fx["annotation"])
    assert not any(r.check_id == "M-03.tissue_evidence" for r in assess_pair(a, b).records)


@pytest.mark.parametrize("bad", ["text", [""], [1]])
def test_limitations_must_be_list_of_strings(studies, tmp_path, bad):
    _, s1, st = studies
    dec = _decision(tmp_path, "D", st["A"]["raw"], s1.matrix_path, [("s1a", "s1a")],
                    "skin_type", {"lesional": "lesional"}, limitations=bad)
    with pytest.raises(ProjectError, match="limitations"):
        apply_metadata_decisions(st["A"]["raw"], sha(st["A"]["raw"]), sha(s1.matrix_path), dec,
                                 "geo_accession", tmp_path / "D_derived.tsv")


def test_diagnosis_projection_is_refused(studies, tmp_path):
    _, s1, st = studies
    dec = _decision(tmp_path, "E", st["A"]["raw"], s1.matrix_path, [("s1a", "s1a")],
                    "skin_type", {"lesional": "lesional"})
    doc = json.loads(dec.read_text())
    doc["metadata_projections"].append({"target_field": "diagnosis", "source_column": "diagnosis",
                                        "mode": "value_map", "value_map": {"AD": "atopic eczema"}})
    dec.write_text(json.dumps(doc))
    with pytest.raises(ProjectError, match="unsupported projection 'diagnosis'"):
        apply_metadata_decisions(st["A"]["raw"], sha(st["A"]["raw"]), sha(s1.matrix_path), dec,
                                 "geo_accession", tmp_path / "E_derived.tsv")
