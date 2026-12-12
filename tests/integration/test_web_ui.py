"""Integration tests for the BioNexus V1 Web UI & JSON API against the real backend."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest

from bionexus.engine.export import verify_bundle
from bionexus.engine.xlsx_export import verify_xlsx
from bionexus.web import create_server


def _req(url: str, *, method: str = "GET", body: dict | None = None) -> tuple[int, bytes]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


@pytest.fixture()
def web_url(tmp_path):
    server = create_server("127.0.0.1", 0, workspace_dir=tmp_path / "ui_ws")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_workbook_download_is_excel_package_and_regenerates_pinned_legacy_cache(web_url, tmp_path):
    _, session = _req(f"{web_url}/api/sessions", method="POST", body={})
    sid = json.loads(session)["session_id"]
    base = f"{web_url}/api/sessions/{sid}"
    assert _req(f"{base}/load-demo", method="POST", body={})[0] == 200
    code, run = _req(
        f"{base}/run", method="POST", body={"mode": "integrate", "space": "SP-T", "data_class": "synthetic"},
    )
    assert code == 200
    rid = json.loads(run)["run_id"]
    generate = f"{base}/runs/{rid}/export-xlsx"
    code, payload = _req(generate, method="POST", body={})
    assert code == 200
    details = json.loads(payload)
    url = web_url + details["download_url"]
    with urllib.request.urlopen(url, timeout=20) as response:
        assert response.status == 200
        assert response.headers.get_content_type() == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        assert response.headers["Content-Disposition"] == f'attachment; filename="bionexus_{rid}.xlsx"'
        data = response.read()
        assert int(response.headers["Content-Length"]) == len(data)
    assert hashlib.sha256(data).hexdigest() == details["xlsx_sha256"]
    assert len(data) == details["bytes"]

    correct = b"application/vnd.openxmlformats-package.relationships+xml"
    legacy = b"application/vnd.openxmlformats-officedocument.relationships+xml"
    original_cache = Path(details["xlsx_path"])
    with zipfile.ZipFile(io.BytesIO(data)) as original, zipfile.ZipFile(original_cache, "w") as old:
        assert original.testzip() is None
        assert correct in original.read("[Content_Types].xml")
        for name in original.namelist():
            part = original.read(name)
            old.writestr(name, part.replace(correct, legacy) if name == "[Content_Types].xml" else part)
    assert not verify_xlsx(original_cache)["passed"]

    state_path = tmp_path / "ui_ws" / sid / "session.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["xlsx_exports"][rid] = hashlib.sha256(original_cache.read_bytes()).hexdigest()
    state_path.write_text(json.dumps(state), encoding="utf-8")
    code, error = _req(url)
    assert code == 409 and "Generate" in json.loads(error)["error"]
    code, rebuilt = _req(generate, method="POST", body={})
    assert code == 200
    code, repaired = _req(url)
    assert code == 200
    assert json.loads(rebuilt)["xlsx_sha256"] == hashlib.sha256(repaired).hexdigest()
    with zipfile.ZipFile(io.BytesIO(repaired)) as recovered, zipfile.ZipFile(io.BytesIO(data)) as original:
        assert recovered.testzip() is None
        assert correct in recovered.read("[Content_Types].xml")
        assert recovered.read("xl/worksheets/sheet2.xml") == original.read("xl/worksheets/sheet2.xml")

    try:
        from openpyxl import load_workbook
    except ImportError:
        return  # The HTTP/package assertions still run in the dependency-free suite.
    workbook = load_workbook(io.BytesIO(repaired), read_only=True, data_only=True)
    try:
        matrix = workbook["Integrated_Matrix"]
        assert (matrix.max_row, matrix.max_column) == (36, 10)
        assert matrix["A2"].value == "ENSG00000000001"
        assert matrix["B1"].value == "S1:s1a"
        assert matrix["B2"].value == pytest.approx(9.546057747346827)
    finally:
        workbook.close()


def test_web_ui_demo_all_four_outcomes_assess_integrate_verify_and_export(web_url, tmp_path):
    status, html_bytes = _req(f"{web_url}/")
    assert status == 200
    assert b"<title>BioNexus " in html_bytes

    status, health_bytes = _req(f"{web_url}/api/health")
    assert status == 200
    assert json.loads(health_bytes)["status"] == "ok"

    # Create session and load synthetic demo
    status, s_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid = json.loads(s_bytes)["session_id"]

    status, demo_bytes = _req(f"{web_url}/api/sessions/{sid}/load-demo", method="POST", body={})
    assert status == 200
    demo_state = json.loads(demo_bytes)
    assert {st["study_id"] for st in demo_state["studies"]} == {
        "S1", "S2", "S3_WARN", "S6", "S_BLOOD", "X1"
    }

    # Run real intake on S1
    status, intake_bytes = _req(
        f"{web_url}/api/sessions/{sid}/intake",
        method="POST",
        body={"study_id": "S1"},
    )
    assert status == 200
    intake_doc = json.loads(intake_bytes)
    assert intake_doc["study_id"] == "S1"
    assert intake_doc["record_count"] > 0
    assert isinstance(intake_doc["records"], list)
    assert len(intake_doc["records"]) == intake_doc["record_count"]

    # Assess compatibility only (no matrix built)
    status, assess_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "assess", "space": "SP-T", "data_class": "synthetic"},
    )
    assert status == 200
    assess = json.loads(assess_bytes)
    assert assess["summary"]["mode"] == "assess"
    assert assess["summary"]["groups"] == []
    observed_states = set(assess["summary"]["pair_states"].values())
    assert observed_states == {
        "compatible",
        "compatible_with_warnings",
        "requires_manual_review",
        "incompatible",
    }

    # Real-data integrate without Owner authorization must fail closed (HTTP 403)
    status, refused_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T", "data_class": "real"},
    )
    assert status == 403
    assert json.loads(refused_bytes)["code"] == "UNAUTHORIZED_REAL_DATA"

    # Permitted integration on synthetic demo
    status, integ_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T", "data_class": "synthetic"},
    )
    assert status == 200
    integ = json.loads(integ_bytes)
    run_id = integ["run_id"]
    assert integ["verification"]["passed"] is True
    assert len(integ["summary"]["groups"]) >= 1
    assert all(g["validation_passed"] for g in integ["summary"]["groups"])

    # Verify run endpoint
    status, ver_bytes = _req(f"{web_url}/api/sessions/{sid}/runs/{run_id}/verify")
    assert status == 200
    assert json.loads(ver_bytes)["passed"] is True

    # HTML report endpoint
    status, rep_bytes = _req(f"{web_url}/api/sessions/{sid}/runs/{run_id}/report.html")
    assert status == 200
    assert b"BioNexus Compatibility &amp; Integration Report" in rep_bytes

    # Export & download ZIP bundle, then verify archive
    status, exp_bytes = _req(
        f"{web_url}/api/sessions/{sid}/runs/{run_id}/export",
        method="POST",
        body={},
    )
    assert status == 200
    exp_doc = json.loads(exp_bytes)
    assert exp_doc["bundle_verification"]["passed"] is True

    status, zip_bytes = _req(f"{web_url}{exp_doc['download_url']}")
    assert status == 200
    dl_zip = tmp_path / "downloaded.zip"
    dl_zip.write_bytes(zip_bytes)
    assert verify_bundle(dl_zip)["passed"] is True


def test_web_ui_upload_and_path_traversal_refusal(web_url):
    status, s_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid = json.loads(s_bytes)["session_id"]

    # Unsafe filename rejected
    status, bad_bytes = _req(
        f"{web_url}/api/sessions/{sid}/upload",
        method="POST",
        body={
            "role": "matrix",
            "study_id": "U1",
            "filename": "../evil.tsv",
            "content_text": "gene_id\ts1\nENSG1\t10\n",
        },
    )
    assert status == 400
    assert json.loads(bad_bytes)["code"] == "UNSAFE_FILENAME"

    # Valid annotation, matrix, metadata upload & intake
    status, _ = _req(
        f"{web_url}/api/sessions/{sid}/upload",
        method="POST",
        body={
            "role": "annotation",
            "filename": "ann.tsv",
            "release": "synthetic-upload-r1",
            "content_text": "gene_id\tgene_name\nENSG00000000001\tG1\nENSG00000000002\tG2\n",
        },
    )
    assert status == 201

    status, _ = _req(
        f"{web_url}/api/sessions/{sid}/upload",
        method="POST",
        body={
            "role": "matrix",
            "study_id": "U1",
            "filename": "u1_tpm.tsv",
            "representation": "TPM",
            "id_namespace": "ensembl_gene",
            "content_text": "gene_id\ts1\ts2\nENSG00000000001\t500000.0\t400000.0\nENSG00000000002\t500000.0\t600000.0\n",
        },
    )
    assert status == 201

    status, _ = _req(
        f"{web_url}/api/sessions/{sid}/upload",
        method="POST",
        body={
            "role": "metadata",
            "study_id": "U1",
            "filename": "u1_meta.tsv",
            "content_text": "sample_id\ttissue\tcondition\ns1\tskin\tnormal\ns2\tskin\tlesional\n",
        },
    )
    assert status == 201

    status, intake_bytes = _req(
        f"{web_url}/api/sessions/{sid}/intake",
        method="POST",
        body={"study_id": "U1"},
    )
    assert status == 200
    assert json.loads(intake_bytes)["record_count"] > 0


def test_web_ui_cached_export_tampering_fails_closed(web_url, tmp_path):
    status, s_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid = json.loads(s_bytes)["session_id"]
    status, _ = _req(f"{web_url}/api/sessions/{sid}/load-demo", method="POST", body={})
    assert status == 200

    # Run 1: tamper cached ZIP bundle after first export
    status, r1_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T", "data_class": "synthetic"},
    )
    assert status == 200
    rid1 = json.loads(r1_bytes)["run_id"]
    status, _ = _req(f"{web_url}/api/sessions/{sid}/runs/{rid1}/export", method="POST", body={})
    assert status == 200

    cached_zip = tmp_path / "ui_ws" / sid / "exports" / f"{rid1}_bundle.zip"
    assert cached_zip.is_file()
    cached_zip.write_bytes(cached_zip.read_bytes() + b"tampered-bytes")

    status, bad_export = _req(f"{web_url}/api/sessions/{sid}/runs/{rid1}/export", method="POST", body={})
    assert status == 409
    assert json.loads(bad_export)["code"] == "BUNDLE_VERIFY_FAILED"

    status, bad_dl = _req(f"{web_url}/api/sessions/{sid}/runs/{rid1}/bundle.zip")
    assert status == 409
    assert json.loads(bad_dl)["code"] == "BUNDLE_VERIFY_FAILED"

    # Run 2: tamper run_dir artifact before repeated POST /export
    status, r2_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "assess", "space": "SP-T", "data_class": "synthetic"},
    )
    assert status == 200
    rid2 = json.loads(r2_bytes)["run_id"]
    status, _ = _req(f"{web_url}/api/sessions/{sid}/runs/{rid2}/export", method="POST", body={})
    assert status == 200

    (tmp_path / "ui_ws" / sid / "runs" / rid2 / "report.md").write_text("tampered", encoding="utf-8")
    status, bad_run_export = _req(f"{web_url}/api/sessions/{sid}/runs/{rid2}/export", method="POST", body={})
    assert status == 409
    assert json.loads(bad_run_export)["code"] == "RUN_VERIFY_FAILED"


def test_web_ui_prevents_synthetic_misclassification_bypass(web_url):
    status, s_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid = json.loads(s_bytes)["session_id"]

    # Upload pinned annotation + two compatible human bulk RNA-seq studies (35 genes, 4 samples each)
    genes = [f"ENSG000000000{i:02d}" for i in range(1, 36)]
    ann_lines = ["gene_id\tgene_name"] + [f"{g}\tG{i}" for i, g in enumerate(genes, 1)]
    status, _ = _req(
        f"{web_url}/api/sessions/{sid}/upload",
        method="POST",
        body={
            "role": "annotation",
            "filename": "ann.tsv",
            "release": "synthetic-upload-r1",
            "content_text": "\n".join(ann_lines) + "\n",
        },
    )
    assert status == 201

    for study_id, prefix, base_val in (("USR1", "u1", 25000.0), ("USR2", "u2", 26000.0)):
        samples = [f"{prefix}a", f"{prefix}b", f"{prefix}c", f"{prefix}d"]
        # Normalize each column cleanly to 1,000,000 TPM across 35 genes
        mat_lines = ["gene_id\t" + "\t".join(samples)]
        col_weights = [1.0 + 0.05 * idx for idx in range(4)]
        for g_idx, g in enumerate(genes):
            vals = []
            for s_idx in range(4):
                v = (1_000_000.0 / len(genes)) if g_idx < len(genes) - 1 else (
                    1_000_000.0 - (len(genes) - 1) * (1_000_000.0 / len(genes))
                )
                # Slight deterministic variation across genes preserving exact 1e6 sum
                if g_idx == 0:
                    v += 500.0 * col_weights[s_idx] + base_val * 0.01
                elif g_idx == 1:
                    v -= 500.0 * col_weights[s_idx] + base_val * 0.01
                vals.append(f"{v:.6f}")
            mat_lines.append(f"{g}\t" + "\t".join(vals))
        status, _ = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={
                "role": "matrix",
                "study_id": study_id,
                "filename": f"{prefix}_tpm.tsv",
                "representation": "TPM",
                "id_namespace": "ensembl_gene",
                "quantifier_family": "salmon",
                "universe_citation": "user upload human protein-coding GENCODE v45",
                "read_assignment": "exclusive",
                "read_assignment_citation": "user upload Salmon quant.sf",
                "content_text": "\n".join(mat_lines) + "\n",
            },
        )
        assert status == 201
        status, _ = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={
                "role": "metadata",
                "study_id": study_id,
                "filename": f"{prefix}_meta.tsv",
                "content_text": (
                    "sample_id\ttissue\tcondition\n"
                    f"{prefix}a\tskin\tnormal\n"
                    f"{prefix}b\tskin\tnormal\n"
                    f"{prefix}c\tskin\tlesional\n"
                    f"{prefix}d\tskin\tlesional\n"
                ),
            },
        )
        assert status == 201
        from bionexus.engine.synthetic import claims as synth_claims, claims_to_json
        claims_payload = json.dumps({
            "schema": "bionexus.j02_claims.v1",
            "claims": claims_to_json(synth_claims("length-normalized gene-level quantification (tool A)")),
        })
        status, _ = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={
                "role": "claims",
                "study_id": study_id,
                "filename": f"{prefix}_claims.json",
                "content_text": claims_payload,
            },
        )
        assert status == 201

    # 1. Misclassification attempt: claiming uploaded datasets are "synthetic" is refused (403)
    status, mis_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T", "data_class": "synthetic"},
    )
    assert status == 403
    assert json.loads(mis_bytes)["code"] == "DATA_CLASS_MISCLASSIFICATION"

    # 2. Assess mode works on ordinary user uploads without Owner authorization
    status, assess_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "assess", "space": "SP-T"},
    )
    assert status == 200
    assess_doc = json.loads(assess_bytes)
    assert assess_doc["run_manifest"]["project"]["data_class"] == "user"
    assert assess_doc["summary"]["groups"] == []

    # 3. Ordinary user uploads also integrate cleanly without over-blocking
    status, user_integ_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T"},
    )
    assert status == 200
    user_integ = json.loads(user_integ_bytes)
    assert user_integ["run_manifest"]["project"]["data_class"] == "user"
    assert len(user_integ["summary"]["groups"]) == 1

    # 4. Explicit data_class='real' or reserved accessions still require Owner authorization (HTTP 403)
    status, unauth_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T", "data_class": "real"},
    )
    assert status == 403
    assert json.loads(unauth_bytes)["code"] == "UNAUTHORIZED_REAL_DATA"

    # 5. Integrate with explicit Owner authorization succeeds and records real data_class + auth
    status, ok_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={
            "mode": "integrate",
            "space": "SP-T",
            "data_class": "real",
            "owner_authorization": "Owner approval ref-V1-upload",
        },
    )
    assert status == 200
    ok_doc = json.loads(ok_bytes)
    assert ok_doc["run_manifest"]["project"]["data_class"] == "real"
    assert ok_doc["run_manifest"]["owner_authorization"] == "Owner approval ref-V1-upload"

    # 6. Reserved project accession (e.g. GSE54456) uploaded by user is forced to 'real' and blocked without auth
    status, s_res_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid_res = json.loads(s_res_bytes)["session_id"]
    for role, study_id, fname, txt in (
        ("annotation", None, "ann.tsv", "gene_id\tgene_name\nENSG00000000001\tG1\n"),
        ("matrix", "GSE54456", "gse54456.tsv", "gene_id\ts1\nENSG00000000001\t1000000.0\n"),
        ("metadata", "GSE54456", "m.tsv", "sample_id\ttissue\tcondition\ns1\tskin\tnormal\n"),
    ):
        status, _ = _req(
            f"{web_url}/api/sessions/{sid_res}/upload",
            method="POST",
            body={"role": role, "study_id": study_id, "filename": fname, "content_text": txt},
        )
        assert status == 201
    status, res_blocked = _req(
        f"{web_url}/api/sessions/{sid_res}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T"},
    )
    assert status == 403
    assert json.loads(res_blocked)["code"] == "UNAUTHORIZED_REAL_DATA"

    # 5. Mixed session (server demo + uploaded study) cannot bypass via data_class="synthetic"
    status, s2_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid2 = json.loads(s2_bytes)["session_id"]
    status, _ = _req(f"{web_url}/api/sessions/{sid2}/load-demo", method="POST", body={})
    assert status == 200
    status, _ = _req(
        f"{web_url}/api/sessions/{sid2}/upload",
        method="POST",
        body={
            "role": "matrix",
            "study_id": "S1",
            "filename": "override_s1.tsv",
            "content_text": "gene_id\ts1\nENSG00000000001\t1000000.0\n",
        },
    )
    assert status == 201
    status, mix_bytes = _req(
        f"{web_url}/api/sessions/{sid2}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T", "data_class": "synthetic"},
    )
    assert status == 403
    assert json.loads(mix_bytes)["code"] == "DATA_CLASS_MISCLASSIFICATION"


def test_web_ui_reopen_and_verify_exported_bundle(web_url, tmp_path):
    _, html_bytes = _req(f"{web_url}/")
    html_text = html_bytes.decode("utf-8")
    assert "verifyUploadedBundle" in html_text
    assert "Inspect scientific findings" in html_text
    assert "Decision Basis" in html_text

    status, s_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid = json.loads(s_bytes)["session_id"]
    status, _ = _req(f"{web_url}/api/sessions/{sid}/load-demo", method="POST", body={})
    assert status == 200
    status, run_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T", "data_class": "synthetic"},
    )
    assert status == 200
    rid = json.loads(run_bytes)["run_id"]
    status, exp_bytes = _req(f"{web_url}/api/sessions/{sid}/runs/{rid}/export", method="POST", body={})
    assert status == 200
    status, zip_bytes = _req(f"{web_url}{json.loads(exp_bytes)['download_url']}")
    assert status == 200

    # Valid exported bundle reopens cleanly
    status, v_bytes = _req(
        f"{web_url}/api/verify-bundle",
        method="POST",
        body={"filename": "exported.zip", "content_base64": base64.b64encode(zip_bytes).decode("ascii")},
    )
    assert status == 200
    v_doc = json.loads(v_bytes)
    assert v_doc["verification"]["passed"] is True
    assert v_doc["verification"]["problems"] == []
    assert v_doc["report_html_available"] is True
    assert len(v_doc["run_summary"]["groups"]) >= 1

    # Tampered member is caught when reopened through POST /api/verify-bundle
    good_zip = tmp_path / "good.zip"
    bad_zip = tmp_path / "bad.zip"
    good_zip.write_bytes(zip_bytes)
    with zipfile.ZipFile(good_zip, "r") as src, zipfile.ZipFile(bad_zip, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "report.html":
                data += b"tampered"
            dst.writestr(item, data)
    status, bad_bytes = _req(
        f"{web_url}/api/verify-bundle",
        method="POST",
        body={"filename": "bad.zip", "content_base64": base64.b64encode(bad_zip.read_bytes()).decode("ascii")},
    )
    assert status == 200
    bad_doc = json.loads(bad_bytes)
    assert bad_doc["verification"]["passed"] is False
    assert any("report.html" in p for p in bad_doc["verification"]["problems"])


def test_web_ui_8_pages_preview_rules_results_and_xlsx_export(web_url, tmp_path):
    _, html_bytes = _req(f"{web_url}/")
    html_text = html_bytes.decode("utf-8")
    for pid in (
        "page-overview",
        "page-matrix",
        "page-metadata",
        "page-compatibility",
        "page-transform",
        "page-integrate",
        "page-results",
        "page-export",
    ):
        assert pid in html_text

    # Rules governance status endpoint
    status, rs_bytes = _req(f"{web_url}/api/rules-status")
    assert status == 200
    rules_by_id = {r["id"]: r for r in json.loads(rs_bytes)["rules"]}
    assert rules_by_id["B-03"]["enabled_by_default"] is False
    assert rules_by_id["B-04"]["enabled_by_default"] is False
    assert rules_by_id["T-07"]["enabled_by_default"] is True

    # New session + synthetic demo
    status, s_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid = json.loads(s_bytes)["session_id"]
    status, _ = _req(f"{web_url}/api/sessions/{sid}/load-demo", method="POST", body={})
    assert status == 200

    # Study preview endpoint (matrix dimensions, numeric facts, orientation, sample matching)
    status, prev_bytes = _req(f"{web_url}/api/sessions/{sid}/studies/S1/preview")
    assert status == 200
    prev = json.loads(prev_bytes)
    assert prev["matrix"]["rows"] > 0 and prev["matrix"]["cols"] == 3
    assert prev["matrix"]["numeric_facts"]["has_negatives"] is False
    assert prev["metadata"]["sample_matching"]["matched_count"] == 3

    # Integrate in SP-T and inspect full results endpoint
    status, run_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T", "data_class": "synthetic"},
    )
    assert status == 200
    rid = json.loads(run_bytes)["run_id"]

    status, res_bytes = _req(f"{web_url}/api/sessions/{sid}/runs/{rid}/results")
    assert status == 200
    res_doc = json.loads(res_bytes)
    assert res_doc["verify_run"]["passed"] is True
    assert res_doc["integrated_matrix_preview"]["total_rows"] == 35
    assert res_doc["integrated_matrix_preview"]["total_cols"] == 9
    assert len(res_doc["transformations_summary"]["performed"]) >= 2
    assert any("B-01..B-04" in line for line in res_doc["transformations_summary"]["not_performed"])
    assert any(d["name"] == "integrated_matrix.tsv" for d in res_doc["downloads"])

    # Direct artifact download (integrated_matrix.tsv)
    status, tsv_bytes = _req(f"{web_url}/api/sessions/{sid}/runs/{rid}/files/integrated_matrix.tsv")
    assert status == 200
    assert b"S1:s1a" in tsv_bytes.splitlines()[0]

    # Excel workbook export + download + verify_xlsx
    status, xl_bytes = _req(f"{web_url}/api/sessions/{sid}/runs/{rid}/export-xlsx", method="POST", body={})
    assert status == 200
    xl_meta = json.loads(xl_bytes)
    assert xl_meta["xlsx_verification"]["passed"] is True
    assert "Integrated_Matrix" in xl_meta["sheets"]

    status, wb_bytes = _req(f"{web_url}{xl_meta['download_url']}")
    assert status == 200
    wb_path = tmp_path / "downloaded.xlsx"
    wb_path.write_bytes(wb_bytes)
    tsv_path = tmp_path / "integrated.tsv"
    tsv_path.write_bytes(tsv_bytes)
    assert verify_xlsx(wb_path, expected_matrix_tsv=tsv_path)["passed"] is True

    # Cached Excel tamper must fail closed with HTTP 409
    cached_xlsx = tmp_path / "ui_ws" / sid / "exports" / f"{rid}_workbook.xlsx"
    cached_xlsx.write_bytes(wb_bytes + b"tamper")
    status, bad_xl = _req(f"{web_url}{xl_meta['download_url']}")
    assert status == 409
    assert json.loads(bad_xl)["code"] == "XLSX_VERIFY_FAILED"

    # Metadata column update endpoint + session persistence across simulated refresh
    status, up_col = _req(
        f"{web_url}/api/sessions/{sid}/studies",
        method="POST",
        body={"study_id": "S1", "sample_column": "sample_id", "tissue_column": "tissue", "condition_column": "condition"},
    )
    assert status == 200
    assert json.loads(up_col)["sample_column"] == "sample_id"

    status, sess_reload = _req(f"{web_url}/api/sessions/{sid}")
    assert status == 200
    reloaded = json.loads(sess_reload)
    assert reloaded["engine_runs"][-1]["run_id"] == rid

    # Assess-only run Excel export must omit Integrated_Matrix
    status, as_run = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "assess", "space": "SP-T", "data_class": "synthetic"},
    )
    assert status == 200
    as_rid = json.loads(as_run)["run_id"]
    status, as_xl = _req(f"{web_url}/api/sessions/{sid}/runs/{as_rid}/export-xlsx", method="POST", body={})
    assert status == 200
    assert "Integrated_Matrix" not in json.loads(as_xl)["sheets"]


def test_web_ui_entrez_column_and_j02_claims_upload_controls(web_url):
    # 1. Served HTML exposes the Entrez Column input and J-02 Claims upload controls
    status, html_bytes = _req(f"{web_url}/")
    assert status == 200
    html = html_bytes.decode("utf-8")
    for token in (
        'id="annEntrezCol"',
        'id="dzClaims"',
        'id="claimsFile"',
        "handleClaimsUpload",
        "body.entrez_column",
    ):
        assert token in html

    # 2. Ensembl/Symbol annotation upload without entrez_column preserves prior behavior
    status, s1_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid_plain = json.loads(s1_bytes)["session_id"]
    status, plain_ann = _req(
        f"{web_url}/api/sessions/{sid_plain}/upload",
        method="POST",
        body={
            "role": "annotation",
            "filename": "plain_ann.tsv",
            "release": "GRCh38-plain",
            "gene_id_column": "gene_id",
            "symbol_column": "gene_name",
            "content_text": "gene_id\tgene_name\nENSG00000000001\tG1\n",
        },
    )
    assert status == 201
    assert "entrez_column" not in json.loads(plain_ann)["annotation"]

    # 3. Annotation upload with entrez_column='GeneID' maps entrez_gene matrices + J-02 claims JSON
    status, s2_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid = json.loads(s2_bytes)["session_id"]

    genes = [(str(1000 + i), f"ENSG000000000{i:02d}", f"SYM{i}") for i in range(1, 36)]
    ann_lines = ["GeneID\tSymbol\tEnsemblGeneID"] + [f"{eid}\t{sym}\t{ens}" for eid, ens, sym in genes]
    status, ann_up = _req(
        f"{web_url}/api/sessions/{sid}/upload",
        method="POST",
        body={
            "role": "annotation",
            "filename": "entrez_ann.tsv",
            "release": "NCBI-GRCh38-test",
            "gene_id_column": "EnsemblGeneID",
            "symbol_column": "Symbol",
            "entrez_column": "GeneID",
            "content_text": "\n".join(ann_lines) + "\n",
        },
    )
    assert status == 201
    assert json.loads(ann_up)["annotation"]["entrez_column"] == "GeneID"

    status, sess_bytes = _req(f"{web_url}/api/sessions/{sid}")
    assert status == 200
    assert json.loads(sess_bytes)["annotation"]["entrez_column"] == "GeneID"

    from bionexus.engine.synthetic import claims as synth_claims, claims_to_json

    claims_payload = json.dumps({
        "schema": "bionexus.j02_claims.v1",
        "claims": claims_to_json(synth_claims("length-normalized gene-level quantification (tool A)")),
    })

    val_per_gene = f"{1_000_000.0 / len(genes):.6f}"
    for study_id, prefix in (("ENT1", "e1"), ("ENT2", "e2")):
        samples = [f"{prefix}a", f"{prefix}b", f"{prefix}c", f"{prefix}d"]
        mat_lines = ["GeneID\t" + "\t".join(samples)] + [
            f"{eid}\t" + "\t".join([val_per_gene] * 4) for eid, _, _ in genes
        ]
        status, _ = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={
                "role": "matrix",
                "study_id": study_id,
                "filename": f"{prefix}_tpm.tsv",
                "representation": "TPM",
                "id_namespace": "entrez_gene",
                "quantifier_family": "salmon",
                "universe_citation": "test 35 entrez protein-coding",
                "read_assignment": "exclusive",
                "read_assignment_citation": "test exclusive",
                "content_text": "\n".join(mat_lines) + "\n",
            },
        )
        assert status == 201
        status, _ = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={
                "role": "metadata",
                "study_id": study_id,
                "filename": f"{prefix}_meta.tsv",
                "content_text": (
                    "sample_id\ttissue\tcondition\n"
                    f"{prefix}a\tlung\tWT\n"
                    f"{prefix}b\tlung\tWT\n"
                    f"{prefix}c\tlung\tknockdown\n"
                    f"{prefix}d\tlung\tknockdown\n"
                ),
            },
        )
        assert status == 201
        status, cl_up = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={
                "role": "claims",
                "study_id": study_id,
                "filename": f"{prefix}_claims.json",
                "content_text": claims_payload,
            },
        )
        assert status == 201
        cl_study = json.loads(cl_up)["study"]
        assert cl_study["claims_path"]
        assert cl_study["claims_sha256"]

    status, integ_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T"},
    )
    assert status == 200
    integ_doc = json.loads(integ_bytes)
    assert integ_doc["exit_code"] == 0
    assert len(integ_doc["summary"]["groups"]) == 1
    assert integ_doc["summary"]["groups"][0]["shared_genes"] == 35

    # 5. Malformed claims JSON fails closed with HTTP 400 PROJECT_ERROR
    status, _ = _req(
        f"{web_url}/api/sessions/{sid}/upload",
        method="POST",
        body={
            "role": "claims",
            "study_id": "ENT1",
            "filename": "bad_claims.json",
            "content_text": json.dumps({"schema": "wrong", "claims": {}}),
        },
    )
    assert status == 201
    status, bad_run = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T"},
    )
    assert status == 400
    assert json.loads(bad_run)["code"] == "PROJECT_ERROR"


def test_web_ui_ordinary_user_minimal_upload_discover_additional_info_partial_integration(web_url, tmp_path):
    # 1. Verify pinned reference catalog endpoint responds cleanly
    status, refs_bytes = _req(f"{web_url}/api/references")
    assert status == 200
    refs_doc = json.loads(refs_bytes)
    assert isinstance(refs_doc.get("references"), list)

    status, s_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid = json.loads(s_bytes)["session_id"]

    # If a local pinned reference exists on this workstation, verify one-click select-reference works
    if refs_doc["references"]:
        ref_id = refs_doc["references"][0]["reference_id"]
        status, sel_bytes = _req(
            f"{web_url}/api/sessions/{sid}/select-reference",
            method="POST",
            body={"reference_id": ref_id},
        )
        assert status == 200
        assert json.loads(sel_bytes)["annotation"]["origin"] == "pinned_reference"

    # Upload 35-gene annotation for synthetic ordinary-user workflow
    genes = [f"ENSG00000001{i:03d}" for i in range(1, 36)]
    ann_lines = ["gene_id\tgene_name"] + [f"{g}\tG{i}" for i, g in enumerate(genes, 1)]
    status, _ = _req(
        f"{web_url}/api/sessions/{sid}/upload",
        method="POST",
        body={
            "role": "annotation",
            "filename": "user_ref.tsv",
            "release": "user-test-grch38",
            "content_text": "\n".join(ann_lines) + "\n",
        },
    )
    assert status == 201

    val_per_gene = f"{1_000_000.0 / len(genes):.6f}"
    # 2. Ordinary user uploads ONLY 1 matrix + 1 metadata per study (no J-02 JSON, no rep/ns supplied)
    study_specs = [
        ("USR_LUNG_A", "la", "lung", "cell line H1975", "WT", "knockdown"),
        ("USR_LUNG_B", "lb", "lung", "cell line H2009", "WT", "knockdown"),
        ("USR_BLOOD_C", "bc", "blood", "healthy donor PBMC", "healthy", "treated"),
    ]
    for study_id, pfx, tissue, model_note, cond1, cond2 in study_specs:
        samples = [f"{pfx}1", f"{pfx}2", f"{pfx}3", f"{pfx}4"]
        mat_lines = ["gene_id\t" + "\t".join(samples)] + [
            f"{g}\t" + "\t".join([val_per_gene] * 4) for g in genes
        ]
        status, up_mat = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={
                "role": "matrix",
                "study_id": study_id,
                "filename": f"{pfx}_matrix.tsv",
                "content_text": "\n".join(mat_lines) + "\n",
            },
        )
        assert status == 201
        mat_doc = json.loads(up_mat)
        assert mat_doc["study"]["id_namespace"] == "ensembl_gene"
        # Unknown representation is never silently guessed from numeric properties or filenames
        assert mat_doc["study"]["representation"] == "unknown"
        assert mat_doc["study"]["representation_verification_layer"] == "unavailable"

        status, up_meta = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={
                "role": "metadata",
                "study_id": study_id,
                "filename": f"{pfx}_meta.tsv",
                "content_text": (
                    "gsm_id\torgan\tgroup\tmodel\n"
                    f"{pfx}1\t{tissue}\t{cond1}\t{model_note}\n"
                    f"{pfx}2\t{tissue}\t{cond1}\t{model_note}\n"
                    f"{pfx}3\t{tissue}\t{cond2}\t{model_note}\n"
                    f"{pfx}4\t{tissue}\t{cond2}\t{model_note}\n"
                ),
            },
        )
        assert status == 201
        meta_doc = json.loads(up_meta)
        assert meta_doc["study"]["sample_column"] == "gsm_id"
        assert meta_doc["study"]["tissue_column"] == "organ"
        assert meta_doc["study"]["condition_column"] == "group"

    # 3. Run automated discovery (offline for fast deterministic UI test)
    status, disc_bytes = _req(
        f"{web_url}/api/sessions/{sid}/discover",
        method="POST",
        body={"allow_network": False},
    )
    assert status == 200
    disc_doc = json.loads(disc_bytes)
    assert disc_doc["default_purpose"]["id"] == "exploratory_analysis_and_pattern_discovery"
    assert disc_doc["default_purpose"]["user_confirmation_required"] is False
    # Zero mandatory technical confirmation questions when evidence is unavailable
    assert disc_doc["additional_info_requests"] == []

    # 4. Assess & integrate immediately without any user confirmation:
    # USR_LUNG_A + USR_LUNG_B integrate cleanly under default Exploratory Analysis & Pattern Discovery,
    # while USR_BLOOD_C is excluded as incompatible.
    status, pre_assess = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "assess", "space": "SP-T"},
    )
    assert status == 200
    pre_doc = json.loads(pre_assess)
    assert pre_doc["summary"]["pair_states"]["USR_LUNG_A|USR_LUNG_B"] == "compatible_with_warnings"
    assert pre_doc["summary"]["pair_states"]["USR_BLOOD_C|USR_LUNG_A"] == "incompatible"

    status, integ_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T"},
    )
    assert status == 200
    integ = json.loads(integ_bytes)
    assert integ["exit_code"] == 0
    assert integ["verification"]["passed"] is True
    assert integ["summary"]["pair_states"]["USR_LUNG_A|USR_LUNG_B"] == "compatible_with_warnings"
    assert integ["summary"]["pair_states"]["USR_BLOOD_C|USR_LUNG_A"] == "incompatible"
    assert len(integ["summary"]["groups"]) == 1
    grp = integ["summary"]["groups"][0]
    assert grp["studies"] == ["USR_LUNG_A", "USR_LUNG_B"]
    assert grp["integrated_samples"] == 8
    assert grp["shared_genes"] == 35
    assert grp["validation_passed"] is True

    # 7. Export & verify .xlsx and .zip
    run_id = integ["run_id"]
    status, xl_bytes = _req(f"{web_url}/api/sessions/{sid}/runs/{run_id}/export-xlsx", method="POST", body={})
    assert status == 200
    xl_doc = json.loads(xl_bytes)
    assert xl_doc["xlsx_verification"]["passed"] is True
    assert "Integrated_Matrix" in xl_doc["sheets"]
    status, xl_bin = _req(f"{web_url}{xl_doc['download_url']}")
    assert status == 200
    dl_xlsx = tmp_path / "ordinary_user.xlsx"
    dl_xlsx.write_bytes(xl_bin)
    assert verify_xlsx(dl_xlsx)["passed"] is True

    status, zp_bytes = _req(f"{web_url}/api/sessions/{sid}/runs/{run_id}/export", method="POST", body={})
    assert status == 200
    zp_doc = json.loads(zp_bytes)
    assert zp_doc["bundle_verification"]["passed"] is True
    status, zp_bin = _req(f"{web_url}{zp_doc['download_url']}")
    assert status == 200
    dl_zip = tmp_path / "ordinary_user.zip"
    dl_zip.write_bytes(zp_bin)
    assert verify_bundle(dl_zip)["passed"] is True


def test_web_ui_fresh_install_auto_verified_default_reference_zero_manual_ref_steps(tmp_path, monkeypatch):
    import gzip
    import hashlib
    import io
    import bionexus.engine.discovery.references as ref_mod

    genes = [f"ENSG00000002{i:03d}" for i in range(1, 36)]
    ann_tsv = "GeneID\tSymbol\tEnsemblGeneID\n" + "\n".join(
        f"{1000 + i}\tG{i}\t{g}" for i, g in enumerate(genes, 1)
    ) + "\n"
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        gz.write(ann_tsv.encode("utf-8"))
    ref_gz_bytes = buf.getvalue()
    ref_sha = hashlib.sha256(ref_gz_bytes).hexdigest()
    monkeypatch.setitem(ref_mod._KNOWN_REFERENCES[0], "expected_sha256", ref_sha)

    # 1. Fresh install (no local annotation file on disk) retrieves & SHA-256-verifies default reference automatically
    srv = create_server(
        "127.0.0.1",
        0,
        workspace_dir=tmp_path / "fresh_ws",
        default_reference_fetcher=lambda _url: ref_gz_bytes,
        include_default_reference_dirs=False,
        reference_search_dirs=[],
    )
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    host, port = srv.server_address[:2]
    base_url = f"http://{host}:{port}"
    try:
        status, s_bytes = _req(f"{base_url}/api/sessions", method="POST", body={})
        assert status == 201
        sess = json.loads(s_bytes)
        sid = sess["session_id"]
        assert sess["annotation"] is not None
        assert sess["annotation"]["origin"] == "verified_default_reference"
        assert sess["annotation"]["verification_status"] == "verified_sha256"
        assert sess["annotation"]["sha256"] == ref_sha
        assert sess["annotation"]["assembly"] == "GRCh38.p13"
        assert sess["default_purpose"]["id"] == "exploratory_analysis_and_pattern_discovery"
        assert sess["default_purpose"]["user_confirmation_required"] is False

        val_per_gene = f"{1_000_000.0 / len(genes):.6f}"
        # Upload ONLY 1 matrix + 1 metadata per study (no annotation upload, no select-reference!)
        for study_id, pfx in (("FRESH_A", "fa"), ("FRESH_B", "fb")):
            samples = [f"{pfx}1", f"{pfx}2", f"{pfx}3"]
            mat_lines = ["gene_id\t" + "\t".join(samples)] + [
                f"{g}\t" + "\t".join([val_per_gene] * 3) for g in genes
            ]
            status, _ = _req(
                f"{base_url}/api/sessions/{sid}/upload",
                method="POST",
                body={"role": "matrix", "study_id": study_id, "filename": f"{pfx}.tsv", "content_text": "\n".join(mat_lines) + "\n"},
            )
            assert status == 201
            status, _ = _req(
                f"{base_url}/api/sessions/{sid}/upload",
                method="POST",
                body={
                    "role": "metadata",
                    "study_id": study_id,
                    "filename": f"{pfx}_meta.tsv",
                    "content_text": f"sample_id\ttissue\tcondition\n{pfx}1\tlung\tWT\n{pfx}2\tlung\tWT\n{pfx}3\tlung\tKD\n",
                },
            )
            assert status == 201

        status, disc_bytes = _req(f"{base_url}/api/sessions/{sid}/discover", method="POST", body={"allow_network": False})
        assert status == 200
        assert json.loads(disc_bytes)["additional_info_requests"] == []

        status, integ_bytes = _req(f"{base_url}/api/sessions/{sid}/run", method="POST", body={"mode": "integrate", "space": "SP-T"})
        assert status == 200
        integ = json.loads(integ_bytes)
        assert integ["exit_code"] == 0
        assert integ["summary"]["groups"][0]["integrated_samples"] == 6
        assert integ["summary"]["groups"][0]["shared_genes"] == 35
    finally:
        srv.shutdown()
        srv.server_close()
        th.join(timeout=5)

    # 2. Tampered remote reference bytes fail safely (never silently use unverified reference)
    srv_bad = create_server(
        "127.0.0.1",
        0,
        workspace_dir=tmp_path / "bad_ws",
        default_reference_fetcher=lambda _url: b"\x1f\x8bnot-matching-sha",
        include_default_reference_dirs=False,
        reference_search_dirs=[],
    )
    th_bad = threading.Thread(target=srv_bad.serve_forever, daemon=True)
    th_bad.start()
    host2, port2 = srv_bad.server_address[:2]
    bad_url = f"http://{host2}:{port2}"
    try:
        status, s_bad = _req(f"{bad_url}/api/sessions", method="POST", body={})
        assert status == 201
        bad_doc = json.loads(s_bad)
        assert bad_doc["annotation"] is None
        assert "SHA-256 verification" in bad_doc["default_reference_error"]
        sid2 = bad_doc["session_id"]
        status, _ = _req(
            f"{bad_url}/api/sessions/{sid2}/upload",
            method="POST",
            body={"role": "matrix", "study_id": "S_BAD", "filename": "m.tsv", "content_text": f"gene_id\ts1\n{genes[0]}\t1000000\n"},
        )
        assert status == 201
        status, run_bad = _req(f"{bad_url}/api/sessions/{sid2}/run", method="POST", body={"mode": "assess"})
        assert status == 409
        assert json.loads(run_bad)["code"] == "REFERENCE_VERIFICATION_FAILED"
    finally:
        srv_bad.shutdown()
        srv_bad.server_close()
        th_bad.join(timeout=5)


def test_web_ui_material_contradiction_blocks_affected_study_while_eligible_subset_integrates(web_url):
    status, s_bytes = _req(f"{web_url}/api/sessions", method="POST", body={})
    assert status == 201
    sid = json.loads(s_bytes)["session_id"]

    genes = [f"ENSG00000003{i:03d}" for i in range(1, 36)]
    ann_lines = ["gene_id\tgene_name"] + [f"{g}\tG{i}" for i, g in enumerate(genes, 1)]
    status, _ = _req(
        f"{web_url}/api/sessions/{sid}/upload",
        method="POST",
        body={"role": "annotation", "filename": "ref_neg.tsv", "release": "test-neg", "content_text": "\n".join(ann_lines) + "\n"},
    )
    assert status == 201

    val_per_gene = f"{1_000_000.0 / len(genes):.6f}"
    for study_id, pfx, first_val in (("OK_A", "oa", val_per_gene), ("OK_B", "ob", val_per_gene), ("BAD_NEG", "bn", "-5.0")):
        samples = [f"{pfx}1", f"{pfx}2"]
        mat_lines = ["gene_id\t" + "\t".join(samples)] + [
            f"{g}\t{first_val if i == 0 else val_per_gene}\t{val_per_gene}"
            for i, g in enumerate(genes)
        ]
        status, _ = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={"role": "matrix", "study_id": study_id, "filename": f"{pfx}.tsv", "content_text": "\n".join(mat_lines) + "\n"},
        )
        assert status == 201
        status, _ = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={
                "role": "metadata",
                "study_id": study_id,
                "filename": f"{pfx}_meta.tsv",
                "content_text": f"sample_id\ttissue\tcondition\n{pfx}1\tlung\tWT\n{pfx}2\tlung\tKD\n",
            },
        )
        assert status == 201

    status, integ_bytes = _req(f"{web_url}/api/sessions/{sid}/run", method="POST", body={"mode": "integrate", "space": "SP-T"})
    assert status == 200
    doc = json.loads(integ_bytes)
    assert doc["exit_code"] == 0
    assert doc["summary"]["studies_excluded"] == ["BAD_NEG"]
    assert doc["summary"]["studies_admitted"] == ["OK_A", "OK_B"]
    assert doc["summary"]["groups"][0]["studies"] == ["OK_A", "OK_B"]
    assert doc["summary"]["groups"][0]["validation_passed"] is True
