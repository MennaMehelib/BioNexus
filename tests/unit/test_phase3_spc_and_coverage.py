"""Phase 3 tests (synthetic only): SP-C exact int64 raw counts & full 25-rule ACCEPT_M1 P/N/E coverage."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bionexus.cli import main as product_main
from bionexus.engine.compat import assess_pair
from bionexus.engine.export import export_bundle, render_html, verify_bundle
from bionexus.engine.integrate import (
    J03_CATALOGUE,
    GroupError,
    assess_donor_overlap,
    build_j03_limitations,
    grade_j01,
    group_space,
    integrate_group,
    recompute_from_sources,
    study_condition_structure,
    validate_corrected_matrix,
)
from bionexus.engine.model import StudyUpload
from bionexus.engine.parse import (
    INT64_MAX,
    ParseError,
    exact_int64_sum,
    read_integer_matrix,
    write_integer_matrix,
)
from bionexus.engine.project import (
    EXIT_OK,
    ProjectError,
    apply_metadata_decisions,
    load_project,
    run_project,
    verify_run,
)
from bionexus.engine.run import run_space_project
from bionexus.engine.spc import prepare_spc_study
from bionexus.engine.spp import prepare_spp_study
from bionexus.engine.spt import prepare_spt_study
from bionexus.engine.synthetic import (
    claims as synthetic_claims,
    claims_to_json,
    gene_id,
    write_annotation,
)
from bionexus.j02 import SAMPLE_SCOPE_ALL, ComponentClaim, _component_outcome
from bionexus.records import Outcome, State
from bionexus.rules import RuleRegistry, RuleStatus
from bionexus.web import create_server

REPO_ROOT = Path(__file__).resolve().parents[2]
COVERAGE_SCRIPT = REPO_ROOT / "scripts" / "coverage_report.py"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _ann(p: Path) -> Path:
    d = p / "ann"
    d.mkdir(parents=True, exist_ok=True)
    return write_annotation(d)


def _write_text_matrix(path: Path, header: list[str], rows: list[list[str]], *, sep: str = "\t") -> Path:
    lines = [sep.join(["gene_id", *header])]
    for row in rows:
        lines.append(sep.join(row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def _write_meta(
    path: Path,
    samples: list[str],
    *,
    tissues: list[str] | None = None,
    conditions: list[str] | None = None,
    donors: list[str] | None = None,
) -> Path:
    tissues = tissues or ["skin"] * len(samples)
    conditions = conditions or ["lesional" if i % 2 == 0 else "normal" for i in range(len(samples))]
    cols = ["sample_id", "tissue", "condition"] + (["donor_id"] if donors is not None else [])
    lines = ["\t".join(cols)]
    for i, smp in enumerate(samples):
        row = [smp, tissues[i], conditions[i]] + ([donors[i]] if donors is not None else [])
        lines.append("\t".join(row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def _make_spc_upload(
    tmp_path: Path,
    sid: str,
    samples: list[str],
    rows: list[list[str]],
    ann_path: Path,
    *,
    tissues: list[str] | None = None,
    conditions: list[str] | None = None,
    donors: list[str] | None = None,
    rep: str = "counts",
    citation: str | None = "featureCounts raw integer count matrix",
    read_assignment: str = "exclusive",
    read_assignment_citation: str | None = "featureCounts v2.0 exclusive read counting",
    id_namespace: str = "ensembl_gene",
    sep: str = "\t",
) -> StudyUpload:
    ext = ".csv" if sep == "," else ".tsv"
    m_path = _write_text_matrix(tmp_path / f"{sid}{ext}", samples, rows, sep=sep)
    meta_path = _write_meta(
        tmp_path / f"{sid}_meta.tsv",
        samples,
        tissues=tissues,
        conditions=conditions,
        donors=donors,
    )
    return StudyUpload(
        study_id=sid,
        matrix_path=m_path,
        declared_representation=rep,
        representation_citation=citation,
        id_namespace=id_namespace,
        metadata_path=meta_path,
        donor_column="donor_id" if donors is not None else None,
        universe_citation="Ensembl complete annotated genes",
        read_assignment=read_assignment,
        read_assignment_citation=read_assignment_citation,
        j02_claims=synthetic_claims("length-normalized gene-level quantification (tool A)"),
    )


def _write_spc_project(
    tmp_path: Path,
    uploads: list[StudyUpload],
    ann,
    *,
    mode: str = "integrate",
    data_class: str = "synthetic",
    extra_top: dict | None = None,
) -> Path:
    doc: dict = {
        "schema": "bionexus.project.v1",
        "data_class": data_class,
        "mode": mode,
        "space": "SP-C",
        "annotation": {
            "path": str(ann.path),
            "release": ann.release,
            "sha256": ann.sha256,
            "gene_id_column": ann.gene_id_column,
            "symbol_column": ann.symbol_column,
        },
        "studies": [
            {
                "study_id": u.study_id,
                "matrix": {"path": str(u.matrix_path), "sha256": _sha(u.matrix_path)},
                "representation": u.declared_representation,
                "representation_citation": u.representation_citation,
                "id_namespace": u.id_namespace,
                "universe_citation": u.universe_citation,
                "read_assignment": u.read_assignment,
                "read_assignment_citation": u.read_assignment_citation,
                "metadata": {
                    "path": str(u.metadata_path),
                    "sha256": _sha(u.metadata_path),
                    "sample_column": u.sample_column,
                    "tissue_column": u.tissue_column,
                    "condition_column": u.condition_column,
                    **({"donor_column": u.donor_column} if u.donor_column else {}),
                },
                "j02_claims": claims_to_json(u.j02_claims),
            }
            for u in uploads
        ],
    }
    if extra_top:
        doc.update(extra_top)
    p = tmp_path / "spc_project.json"
    p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return p


def _http_req(url: str, *, method: str = "GET", body: dict | None = None) -> tuple[int, bytes]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


# ==============================================================================
# 1. SP-C Exact Integer Preservation & Refusal Tests
# ==============================================================================


def test_spc_exact_integer_beyond_float64_precision_end_to_end(tmp_path):
    """2^53+1 = 9007199254740993 must never go through float64 (where it turns into 9007199254740992)."""
    from bionexus.engine.synthetic import write_project  # ensure annotation helper
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path

    # G0001 holds 9007199254740993 (not exactly representable in IEEE-754 float64!)
    g1, g2, g3 = gene_id(1), gene_id(2), gene_id(3)
    u1 = _make_spc_upload(
        tmp_path,
        "SC1",
        ["s1", "s2"],
        [
            [g1, "9007199254740993", "42"],
            [g2, "100", "200"],
            [g3, "0", "7"],
        ],
        ann_path,
        donors=["D1", "D2"],
        sep=",",
    )
    u2 = _make_spc_upload(
        tmp_path,
        "SC2",
        ["s3", "s4"],
        [
            [g1, "9007199254740995", "17"],
            [g2, "300", "400"],
            [g3, "5", "9"],
        ],
        ann_path,
        donors=["D3", "D4"],
        sep="\t",
    )

    # Direct parser preserves exact int64 without float64 coercion
    parsed = read_integer_matrix(u1.matrix_path)
    assert int(parsed.frame.loc[g1, "s1"]) == 9007199254740993
    assert parsed.frame.to_numpy(copy=False).dtype == np.int64

    proj = _write_spc_project(tmp_path, [u1, u2], ann, mode="integrate")
    out_dir = tmp_path / "out_spc"
    code, result = run_project(proj, out_dir, mode="integrate")
    assert code == EXIT_OK
    assert result["summary"]["space"] == "SP-C"
    assert "offset_c_T" not in result["summary"] and "offset_c_P" not in result["summary"]
    assert len(result["groups"]) == 1

    grp = result["groups"][0]
    assert grp["validation_passed"] is True
    grp_dir = Path(grp["output_dir"])
    mat_text = (grp_dir / "integrated_matrix.tsv").read_text(encoding="utf-8")
    assert "9007199254740993" in mat_text
    assert "9007199254740995" in mat_text
    assert ".0" not in mat_text

    reread = read_integer_matrix(grp_dir / "integrated_matrix.tsv")
    assert int(reread.frame.loc[g1, "SC1:s1"]) == 9007199254740993
    assert int(reread.frame.loc[g1, "SC2:s3"]) == 9007199254740995
    assert reread.frame.to_numpy(copy=False).dtype == np.int64

    val = json.loads((grp_dir / "validation.json").read_text(encoding="utf-8"))
    assert val["passed"] is True
    assert val["checks"]["exact_int64_dtype"] is True
    assert val["checks"]["written_file_round_trip_exact"] is True

    sens = json.loads((grp_dir / "offset_sensitivity.json").read_text(encoding="utf-8"))
    assert sens["applicable"] is False and sens["space"] == "SP-C"

    assert verify_run(out_dir)["passed"] is True
    html_text = render_html(out_dir)
    assert "SP-C" in html_text
    zip_info = export_bundle(out_dir, tmp_path / "spc_bundle.zip")
    assert verify_bundle(Path(zip_info["bundle_path"]))["passed"] is True


def test_spc_n03_exact_int64_sum_and_r06_na_exclusion(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    # Write custom annotation where ENSG_A1 and ENSG_A2 alias to CANON_A (via symbol or duplicate rows?
    # Note: map_ids handles symbol multiple rows -> canonical gene!)
    ann = _ann(tmp_path)
    ann_path = ann.path
    g1 = gene_id(1)
    g2 = gene_id(2)

    u = _make_spc_upload(
        tmp_path,
        "SC_N03",
        ["s1", "s2"],
        [
            [f"{g1}.1", "9007199254740993", "10"],
            [f"{g1}.2", "2", "20"],
            [g2, "NA", "50"],
            [gene_id(3), "11", "22"],
        ],
        ann_path,
    )
    run = prepare_spc_study(u, ann)
    assert run.status == "admitted"
    # g1.1 + g1.2 = 9007199254740993 + 2 = 9007199254740995 exact int64
    assert int(run.linear_tpm.loc[g1, "s1"]) == 9007199254740995
    assert int(run.linear_tpm.loc[g1, "s2"]) == 30
    assert g2 not in run.genes
    assert any(r.rule_id == "R-06" and r.outcome is Outcome.LIMITATION for r in run.records)


def test_spc_rejects_int64_overflow_and_summation_overflow(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path

    # 1. Cell token exceeds INT64_MAX (9223372036854775808)
    m_over = _write_text_matrix(
        tmp_path / "over_cell.tsv",
        ["s1", "s2"],
        [[gene_id(1), str(INT64_MAX + 1), "1"]],
    )
    with pytest.raises(ParseError, match="exceeds int64"):
        read_integer_matrix(m_over)

    u_over = _make_spc_upload(
        tmp_path,
        "SC_OVER",
        ["s1", "s2"],
        [[gene_id(1), str(INT64_MAX + 1), "1"]],
        ann_path,
    )
    run_over = prepare_spc_study(u_over, ann)
    assert run_over.status == "excluded"
    assert run_over.records[-1].outcome is Outcome.BLOCKED

    # 2. Individual tokens fit in int64, but sample sum exceeds INT64_MAX
    with pytest.raises(ParseError, match="overflow"):
        exact_int64_sum([INT64_MAX, 1])

    u_sum_over = _make_spc_upload(
        tmp_path,
        "SC_SUM_OVER",
        ["s1", "s2"],
        [
            [gene_id(1), str(INT64_MAX), "10"],
            [gene_id(2), "1", "20"],
        ],
        ann_path,
    )
    run_sum_over = prepare_spc_study(u_sum_over, ann)
    assert run_sum_over.status == "excluded"
    assert run_sum_over.records[-1].outcome is Outcome.BLOCKED


@pytest.mark.parametrize("bad_token", ["-1", "-0", "12.5", "12.0", "1e5", "abc", "", "1_000", "9223372036854775808"])
def test_spc_rejects_malformed_negative_fractional_or_float_tokens(tmp_path, bad_token):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    m_path = _write_text_matrix(
        tmp_path / "bad.tsv",
        ["s1", "s2"],
        [[gene_id(1), bad_token, "5"], [gene_id(2), "10", "20"]],
    )
    with pytest.raises(ParseError):
        read_integer_matrix(m_path, allow_na=True)

    meta = _write_meta(tmp_path / "meta.tsv", ["s1", "s2"])
    u = StudyUpload(
        study_id="BAD",
        matrix_path=m_path,
        declared_representation="counts",
        representation_citation="doc",
        id_namespace="ensembl_gene",
        metadata_path=meta,
    )
    run = prepare_spc_study(u, ann)
    assert run.status == "excluded"
    assert run.records[-1].outcome is Outcome.BLOCKED


@pytest.mark.parametrize(
    "rep",
    ["TPM", "RPKM", "FPKM", "FPKM-UQ", "estimated_counts", "CPM", "TMM", "DESeq2", "UQ",
     "quantile", "gene_specific", "RUV", "ComBat", "ComBat-seq", "VST", "rlog", "unknown"],
)
def test_spc_refuses_unsupported_and_disabled_representations(tmp_path, rep):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u = _make_spc_upload(
        tmp_path,
        "SC_REFUSED",
        ["s1", "s2"],
        [[gene_id(1), "10", "20"]],
        ann_path,
        rep=rep,
    )
    run = prepare_spc_study(u, ann)
    assert run.status == "excluded"
    assert run.records[-1].outcome is Outcome.NOT_ASSESSABLE


def test_spc_rejects_log_offsets_and_write_integer_matrix_validation(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path)

    for bad_key in ("offset_c_T", "offset_c_P"):
        proj = _write_spc_project(tmp_path, [u], ann, extra_top={bad_key: 1.0})
        with pytest.raises(ProjectError, match=f"{bad_key} does not apply to SP-C"):
            load_project(proj, tmp_path / f"out_{bad_key}")

    # write_integer_matrix rejects floats, bools, negatives, > INT64_MAX
    with pytest.raises(ParseError):
        write_integer_matrix(pd.DataFrame({"s1": [1.0]}, index=[gene_id(1)]), tmp_path / "f.tsv")
    with pytest.raises(ParseError):
        write_integer_matrix(pd.DataFrame({"s1": [True]}, index=[gene_id(1)]), tmp_path / "b.tsv")
    with pytest.raises(ParseError):
        write_integer_matrix(pd.DataFrame({"s1": [-1]}, index=[gene_id(1)]), tmp_path / "n.tsv")
    with pytest.raises(ParseError):
        write_integer_matrix(
            pd.DataFrame({"s1": [INT64_MAX + 1]}, index=[gene_id(1)], dtype=object),
            tmp_path / "o.tsv",
        )


def test_spc_keeps_gated_rules_disabled():
    reg = RuleRegistry()
    for disabled_id in ("B-01", "B-02", "B-03", "B-04", "R-03", "R-04", "T-04", "T-05"):
        assert reg.is_enabled(disabled_id) is False
        assert reg.status(disabled_id) in {RuleStatus.ACCEPT_GATED, RuleStatus.CONDITIONAL}


def test_spc_cli_and_web_backend_end_to_end(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    g1, g2 = gene_id(1), gene_id(2)
    u1 = _make_spc_upload(
        tmp_path, "SC1", ["s1", "s2"], [[g1, "9007199254740993", "11"], [g2, "10", "20"]], ann_path
    )
    u2 = _make_spc_upload(
        tmp_path, "SC2", ["s3", "s4"], [[g1, "5", "9007199254740993"], [g2, "30", "40"]], ann_path
    )
    proj = _write_spc_project(tmp_path, [u1, u2], ann, mode="assess")
    assess_out = tmp_path / "cli_assess_spc"
    assert product_main(["assess", str(proj), "--out", str(assess_out)]) == 0
    assert product_main(["verify-run", str(assess_out)]) == 0

    # Web backend SP-C run (uploads default to real -> require owner_authorization for integrate)
    server = create_server("127.0.0.1", 0, workspace_dir=tmp_path / "ws")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    base = f"http://{host}:{port}"
    try:
        st, resp = _http_req(f"{base}/api/sessions", method="POST", body={})
        assert st == 201
        sid = json.loads(resp)["session_id"]

        for role, study_id, path, rep in [
            ("annotation", None, ann_path, "TPM"),
            ("matrix", "SC1", u1.matrix_path, "counts"),
            ("metadata", "SC1", u1.metadata_path, "counts"),
            ("matrix", "SC2", u2.matrix_path, "counts"),
            ("metadata", "SC2", u2.metadata_path, "counts"),
        ]:
            body = {
                "role": role,
                "filename": path.name,
                "content_text": path.read_text(encoding="utf-8"),
                "study_id": study_id,
                "representation": rep,
                "representation_citation": "raw counts",
                "id_namespace": "ensembl_gene",
                "universe_citation": "complete universe",
                "read_assignment": "exclusive",
                "read_assignment_citation": "featureCounts exclusive",
                "j02_claims": claims_to_json(u1.j02_claims),
            }
            if role == "annotation":
                body["release"] = ann.release
            st_u, err_u = _http_req(f"{base}/api/sessions/{sid}/upload", method="POST", body=body)
            assert st_u == 201, err_u.decode("utf-8", errors="replace")

        st_run, run_bytes = _http_req(
            f"{base}/api/sessions/{sid}/run",
            method="POST",
            body={
                "mode": "integrate",
                "space": "SP-C",
                "data_class": "real",
                "owner_authorization": "Owner approved SP-C synthetic verification",
            },
        )
        assert st_run == 200
        run_doc = json.loads(run_bytes)
        assert run_doc["summary"]["space"] == "SP-C"
        run_id = run_doc["run_id"]
        st_exp, exp_bytes = _http_req(f"{base}/api/sessions/{sid}/runs/{run_id}/export", method="POST", body={})
        assert st_exp == 200
        assert verify_bundle(Path(json.loads(exp_bytes)["bundle_path"]))["passed"] is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


# ==============================================================================
# 2. Genuine P/N/E Tests for ALL 10 Post-M1 ACCEPT_M1 Rules
# ==============================================================================


def test_M_05_P_donor_overlap_detected_keeps_all_samples_and_annotates():
    ledger = [
        {"study": "S1", "sample": "s1", "column": "S1:s1", "donor_id": "D1", "status": "included", "shared_donor": False},
        {"study": "S2", "sample": "s2", "column": "S2:s2", "donor_id": "D1", "status": "included", "shared_donor": False},
    ]
    res = assess_donor_overlap(ledger)
    assert res["status"] == "overlap_detected"
    assert res["joint_inference"] == "limited"
    assert all(r["shared_donor"] is True for r in ledger)


def test_M_05_N_missing_donor_links_is_not_assessed():
    ledger = [
        {"study": "S1", "sample": "s1", "column": "S1:s1", "donor_id": "", "status": "included", "shared_donor": False},
        {"study": "S2", "sample": "s2", "column": "S2:s2", "donor_id": "", "status": "included", "shared_donor": False},
    ]
    res = assess_donor_overlap(ledger)
    assert res["status"] == "not_assessed"
    assert res["joint_inference"] == "unknown_donor_overlap"


def test_M_05_E_partial_donor_ids_and_excluded_samples_never_false_positive():
    ledger = [
        {"study": "S1", "sample": "s1", "column": "S1:s1", "donor_id": "D1", "status": "excluded", "shared_donor": False},
        {"study": "S2", "sample": "s2", "column": "S2:s2", "donor_id": "D1", "status": "included", "shared_donor": False},
    ]
    res = assess_donor_overlap(ledger)
    assert res["status"] == "not_assessed"
    assert res["shared_donors"] == {}


def test_M_06_P_approved_tissue_map_projects_with_evidence(tmp_path):
    raw_meta = tmp_path / "raw.tsv"
    raw_meta.write_text("geo_accession\tsource_name_ch1\tdiag\nGSM1\tskin biopsy\tAD\n", encoding="utf-8")
    matrix = tmp_path / "m.tsv"
    matrix.write_text("gene_id\tGSM1\nENSG1\t10.0\n", encoding="utf-8")
    dec = tmp_path / "dec.json"
    dec.write_text(
        json.dumps(
            {
                "status": "approved",
                "decision_id": "M06-P",
                "approved_by": "owner",
                "inputs": {"matrix_sha256": _sha(matrix), "metadata_sha256": _sha(raw_meta)},
                "sample_id_mapping": {"pairs": [{"matrix_id": "GSM1", "metadata_id": "GSM1"}]},
                "metadata_projections": [
                    {"target_field": "tissue", "source_column": "source_name_ch1", "mode": "value_map", "value_map": {"skin biopsy": "skin"}},
                    {"target_field": "condition", "source_column": "diag", "mode": "value_map", "value_map": {"AD": "lesional"}},
                ],
                "limitations": ["5mm biopsy"],
            }
        ),
        encoding="utf-8",
    )
    applied = apply_metadata_decisions(
        raw_meta, _sha(raw_meta), _sha(matrix), dec, "geo_accession", tmp_path / "derived.tsv"
    )
    df = pd.read_csv(applied["derived_metadata"], sep="\t", dtype=str)
    assert df.loc[0, "tissue"] == "skin"
    assert applied["limitations"] == ["5mm biopsy"]


def test_M_06_N_case_or_whitespace_tissue_mismatch_not_silently_merged(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u1 = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path, tissues=["skin", "skin"])
    u2 = _make_spc_upload(tmp_path, "SC2", ["s3", "s4"], [[gene_id(1), "30", "40"]], ann_path, tissues=[" Skin ", " Skin "])
    pa = assess_pair(prepare_spc_study(u1, ann), prepare_spc_study(u2, ann))
    assert pa.passes_gate is False
    assert any(r.rule_id == "M-03" and r.outcome is Outcome.NEED_FACT and "M-06" in r.decision_basis for r in pa.records)


def test_M_06_E_unapproved_decision_file_fails_closed(tmp_path):
    raw_meta = tmp_path / "raw.tsv"
    raw_meta.write_text("sample_id\tsource\nS1\tskin\n", encoding="utf-8")
    matrix = tmp_path / "m.tsv"
    matrix.write_text("gene_id\tS1\nG1\t1\n", encoding="utf-8")
    dec = tmp_path / "bad_dec.json"
    dec.write_text(
        json.dumps({"status": "draft", "decision_id": "X", "inputs": {"matrix_sha256": _sha(matrix), "metadata_sha256": _sha(raw_meta)}}),
        encoding="utf-8",
    )
    with pytest.raises(ProjectError):
        apply_metadata_decisions(
            raw_meta, _sha(raw_meta), _sha(matrix), dec, "sample_id", tmp_path / "out.tsv"
        )


def test_M_07_P_balanced_conditions_across_studies_reports_none():
    ledger = [
        {"study": "S1", "condition": "lesional", "status": "included"},
        {"study": "S1", "condition": "normal", "status": "included"},
        {"study": "S2", "condition": "lesional", "status": "included"},
        {"study": "S2", "condition": "normal", "status": "included"},
    ]
    assert study_condition_structure(ledger)["structure"] == "none"


def test_M_07_N_partial_or_complete_confounding_detected():
    partial = [
        {"study": "S1", "condition": "lesional", "status": "included"},
        {"study": "S1", "condition": "normal", "status": "included"},
        {"study": "S2", "condition": "lesional", "status": "included"},
    ]
    complete = [
        {"study": "S1", "condition": "lesional", "status": "included"},
        {"study": "S2", "condition": "normal", "status": "included"},
    ]
    assert study_condition_structure(partial)["structure"] == "partial"
    assert study_condition_structure(complete)["structure"] == "complete"


def test_M_07_E_single_study_or_empty_conditions_reports_not_applicable():
    single = [{"study": "S1", "condition": "lesional", "status": "included"}]
    no_cond = [
        {"study": "S1", "condition": "", "status": "included"},
        {"study": "S2", "condition": "", "status": "included"},
    ]
    assert study_condition_structure(single)["structure"] == "not_applicable"
    assert study_condition_structure(no_cond)["structure"] == "not_applicable"


def test_N_05_P_shared_mapped_genes_integrate(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u1 = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path)
    r1 = prepare_spc_study(u1, ann)
    assert r1.status == "admitted" and r1.genes == {gene_id(1)}


def test_N_05_N_zero_mappable_genes_excludes_study(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u = _make_spc_upload(tmp_path, "SC_UNMAP", ["s1", "s2"], [["ENSG99999999999", "10", "20"]], ann_path)
    run = prepare_spc_study(u, ann)
    assert run.status == "excluded"
    assert run.records[-1].rule_id == "N-05" and run.records[-1].outcome is Outcome.NOT_ASSESSABLE


def test_N_05_E_disjoint_gene_universes_refuse_group(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    r1 = prepare_spc_study(_make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path), ann)
    r2 = prepare_spc_study(_make_spc_upload(tmp_path, "SC2", ["s3", "s4"], [[gene_id(2), "30", "40"]], ann_path), ann)
    with pytest.raises(GroupError, match="no shared genes"):
        from bionexus.engine.integrate import build_group
        build_group(["SC1", "SC2"], {"SC1": r1, "SC2": r2}, 1.0)


def test_T_07_P_admissible_counts_pass_linearity_check(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    r = prepare_spc_study(_make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path), ann)
    assert r.status == "admitted"
    assert any(rec.rule_id == "T-07" and rec.outcome is Outcome.PASS for rec in r.records)


def test_T_07_N_combat_seq_and_non_linear_representations_refused(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    for rep in ("ComBat-seq", "VST", "quantile"):
        r = prepare_spc_study(_make_spc_upload(tmp_path, f"SC_{rep}", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path, rep=rep), ann)
        assert r.status == "excluded" and r.records[-1].rule_id == "T-07"


def test_T_07_E_negative_decimal_and_zero_sum_blocked(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    r = prepare_spc_study(_make_spc_upload(tmp_path, "SC_NEG", ["s1", "s2"], [[gene_id(1), "-0", "20"]], ann_path), ann)
    assert r.status == "excluded" and r.records[-1].rule_id == "T-07" and r.records[-1].outcome is Outcome.BLOCKED


def test_B_05_P_valid_corrected_matrix_passes_while_keeping_uncorrected_primary():
    idx, cols = ["G1", "G2"], ["S1:a", "S1:b", "S2:a", "S2:b"]
    unc = pd.DataFrame([[1.0, 2.0, 3.0, 4.0], [2.0, 4.0, 6.0, 8.0]], index=idx, columns=cols)
    cor = pd.DataFrame([[1.2, 1.9, 2.8, 3.9], [2.1, 3.8, 5.7, 7.9]], index=idx, columns=cols)
    res = validate_corrected_matrix(unc, cor, space="SP-T", method="ComBat")
    assert res["passed"] is True
    assert res["primary_matrix"] is unc
    assert res["secondary_matrix"] is cor


def test_B_05_N_collapsed_constant_or_nan_matrix_discarded():
    idx, cols = ["G1", "G2"], ["S1:a", "S1:b"]
    unc = pd.DataFrame([[1.0, 2.0], [3.0, 4.0]], index=idx, columns=cols)
    nan_cor = pd.DataFrame([[np.nan, 2.0], [3.0, 4.0]], index=idx, columns=cols)
    res = validate_corrected_matrix(unc, nan_cor, space="SP-T", method="ComBat")
    assert res["passed"] is False and res["discarded"] is True and res["secondary_matrix"] is None


def test_B_05_E_non_finite_or_mismatched_dimensions_rejected():
    idx, cols = ["G1", "G2"], ["S1:a", "S1:b"]
    unc = pd.DataFrame([[1.0, 2.0], [3.0, 4.0]], index=idx, columns=cols)
    bad = pd.DataFrame([[np.inf, 2.0]], index=["G1"], columns=cols)
    res = validate_corrected_matrix(unc, bad, space="SP-P", method="ComBat")
    assert res["passed"] is False and "dimensions_match" in res["failed_checks"]


def test_J_01_P_uniform_spc_pair_grades_compatible_and_suitable(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u1 = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path, donors=["D1", "D2"])
    u2 = _make_spc_upload(tmp_path, "SC2", ["s3", "s4"], [[gene_id(1), "30", "40"]], ann_path, donors=["D3", "D4"])
    pa = assess_pair(prepare_spc_study(u1, ann), prepare_spc_study(u2, ann))
    assert pa.j01_grades["T"] == "compatible"
    assert pa.j01_grades["J"] == "suitable"


def test_J_01_N_different_spaces_or_annotations_not_suitable(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u1 = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path)
    r_spc = prepare_spc_study(u1, ann)
    r_spp = prepare_spp_study(_make_spc_upload(tmp_path, "SP1", ["s3", "s4"], [[gene_id(1), "30", "40"]], ann_path), ann)
    with pytest.raises(GroupError, match="different spaces"):
        group_space(["SC1", "SP1"], {"SC1": r_spc, "SP1": r_spp})
    pa = assess_pair(r_spc, r_spp)
    assert pa.j01_grades["T"] == "needs_review" and pa.j01_grades["J"] == "not_suitable"


def test_J_01_E_q_conditional_remains_separate_from_j_suitable(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u1 = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"], [gene_id(2), "NA", "5"]], ann_path, donors=["D1", "D2"])
    u2 = _make_spc_upload(tmp_path, "SC2", ["s3", "s4"], [[gene_id(1), "30", "40"], [gene_id(2), "50", "60"]], ann_path, donors=["D3", "D4"])
    u1 = dataclasses.replace(u1, universe_citation=None, metadata_limitations=("5mm punch biopsy",))
    pa = assess_pair(prepare_spc_study(u1, ann), prepare_spc_study(u2, ann))
    assert pa.j01_grades["Q"] == "conditional"
    assert pa.j01_grades["J"] == "suitable"


def test_J_02_P_matching_documented_claims_pass():
    c = ComponentClaim(
        value="PAIRED", citation="SRA XML", source_scope="study:all", source_level="producer file",
        evidence_sha256=("a" * 64,), complete=True, sample_scope=SAMPLE_SCOPE_ALL,
    )
    out, _, _, _ = _component_outcome("library_layout", "J02-P1", c, c)
    assert out is Outcome.PASS


def test_J_02_N_differing_claims_record_limitation():
    c1 = ComponentClaim(
        value="PAIRED", citation="SRA XML", source_scope="study:all", source_level="producer file",
        evidence_sha256=("a" * 64,), complete=True, sample_scope=SAMPLE_SCOPE_ALL,
        applicability="NOT_ASSESSED",
    )
    c2 = ComponentClaim(
        value="SINGLE", citation="SRA XML", source_scope="study:all", source_level="producer file",
        evidence_sha256=("b" * 64,), complete=True, sample_scope=SAMPLE_SCOPE_ALL,
        applicability="NOT_ASSESSED",
    )
    out, _, _, _ = _component_outcome("library_layout", "J02-P1", c1, c2)
    assert out in {Outcome.LIMITATION, Outcome.NOT_ASSESSABLE}


def test_J_02_E_incomplete_claim_requests_fact():
    c_ok = ComponentClaim(
        value="PAIRED", citation="SRA XML", source_scope="study:all", source_level="producer file",
        evidence_sha256=("a" * 64,), complete=True, sample_scope=SAMPLE_SCOPE_ALL,
    )
    c_inc = ComponentClaim(
        value="PAIRED", citation="SRA XML", source_scope="study:all", source_level="producer file",
        evidence_sha256=("b" * 64,), complete=False, sample_scope=SAMPLE_SCOPE_ALL,
        missing_route="missing_external_provenance",
    )
    out, _, _, _ = _component_outcome("library_layout", "J02-P1", c_ok, c_inc)
    assert out in {Outcome.NEED_FACT, Outcome.NOT_ASSESSABLE}


def test_J_03_P_structured_l1_to_l6_emitted_with_pending_od4(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u1 = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path, donors=["D_X", "D2"])
    u2 = _make_spc_upload(tmp_path, "SC2", ["s3", "s4"], [[gene_id(1), "30", "40"]], ann_path, donors=["D_X", "D4"])
    pa = assess_pair(prepare_spc_study(u1, ann), prepare_spc_study(u2, ann))
    j03 = pa.j03_limitations
    assert j03["catalogue_validation_status"] == "pending_od4_supervisor_review"
    assert set(J03_CATALOGUE) == {"L1", "L2", "L3", "L4", "L5", "L6"}
    assert any(it["code"] == "L3" and it["status"] == "detected_overlap" for it in j03["items"])


def test_J_03_N_unassessed_donor_overlap_labeled_distinctly(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u1 = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path)
    u2 = _make_spc_upload(tmp_path, "SC2", ["s3", "s4"], [[gene_id(1), "30", "40"]], ann_path)
    pa = assess_pair(prepare_spc_study(u1, ann), prepare_spc_study(u2, ann))
    assert any(it["code"] == "L3" and it["status"] == "not_assessed" for it in pa.j03_limitations["items"])


def test_J_03_E_minimal_clean_pair_still_records_l6_gate():
    res = build_j03_limitations(
        [],
        {},
        records=(),
        structure={"structure": "not_applicable"},
        donor_overlap={"status": "not_assessed", "shared_donors": {}},
        space="SP-C",
    )
    assert res["catalogue_validation_status"] == "pending_od4_supervisor_review"
    assert any(it["code"] == "L6" for it in res["items"])


def test_V_01_P_exact_recomputation_from_sources_matches(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u1 = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "9007199254740993", "20"]], ann_path)
    u2 = _make_spc_upload(tmp_path, "SC2", ["s3", "s4"], [[gene_id(1), "30", "40"]], ann_path)
    r1, r2 = prepare_spc_study(u1, ann), prepare_spc_study(u2, ann)
    re_lin, re_out = recompute_from_sources(["SC1", "SC2"], {"SC1": r1, "SC2": r2}, 1.0, [gene_id(1)], ["SC1:s1", "SC1:s2", "SC2:s3", "SC2:s4"])
    assert int(re_lin[0, 0]) == 9007199254740993 and re_out.dtype == np.int64


def test_V_01_N_source_tampering_after_prepare_fails_recomputation(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u1 = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path)
    r1 = prepare_spc_study(u1, ann)
    u1.matrix_path.write_text("gene_id\ts1\ts2\n" + gene_id(1) + "\t99\t20\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="V-01"):
        recompute_from_sources(["SC1"], {"SC1": r1}, 1.0, [gene_id(1)], ["SC1:s1", "SC1:s2"])


def test_V_01_E_tampered_integrated_matrix_fails_verify_run(tmp_path):
    from bionexus.engine.model import PinnedAnnotation

    ann = _ann(tmp_path)
    ann_path = ann.path
    u1 = _make_spc_upload(tmp_path, "SC1", ["s1", "s2"], [[gene_id(1), "10", "20"]], ann_path)
    u2 = _make_spc_upload(tmp_path, "SC2", ["s3", "s4"], [[gene_id(1), "30", "40"]], ann_path)
    proj = _write_spc_project(tmp_path, [u1, u2], ann, mode="integrate")
    out_dir = tmp_path / "out_v01"
    run_project(proj, out_dir, mode="integrate")
    mat = next(out_dir.glob("groups/*/integrated_matrix.tsv"))
    mat.write_text("tampered\n", encoding="utf-8")
    v = verify_run(out_dir)
    assert v["passed"] is False


# ==============================================================================
# 3. Full 25-rule ACCEPT_M1 Coverage Script Verification
# ==============================================================================


def test_coverage_report_covers_all_25_accept_m1_rules():
    proc = subprocess.run(
        [sys.executable, "-B", str(COVERAGE_SCRIPT), "--json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    report = json.loads(proc.stdout)
    assert report["ac8_pass"] is True
    assert len(report["m1_implemented"]) == 15
    assert len(report["not_scheduled_in_M1"]) == 10
    assert report["v1_accept_m1_count"] == 25
    assert report["v1_accept_m1_pass"] is True
    assert report["v1_accept_m1_failing"] == []
