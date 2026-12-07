"""Integration tests for the BioNexus V1 Web UI & JSON API against the real backend."""

from __future__ import annotations

import base64
import json
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest

from bionexus.engine.export import verify_bundle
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


def test_web_ui_demo_all_four_outcomes_assess_integrate_verify_and_export(web_url, tmp_path):
    status, html_bytes = _req(f"{web_url}/")
    assert status == 200
    assert b"BioNexus V1" in html_bytes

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
    assert b"BioNexus V1 Compatibility &amp; Integration Report" in rep_bytes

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

    # Upload pinned annotation + two compatible human bulk RNA-seq studies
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

    for study_id, prefix, pvals in (
        ("U1", "u1", ("500000.0", "500000.0", "400000.0", "600000.0")),
        ("U2", "u2", ("300000.0", "700000.0", "450000.0", "550000.0")),
    ):
        status, _ = _req(
            f"{web_url}/api/sessions/{sid}/upload",
            method="POST",
            body={
                "role": "matrix",
                "study_id": study_id,
                "filename": f"{prefix}_tpm.tsv",
                "representation": "TPM",
                "id_namespace": "ensembl_gene",
                "content_text": (
                    f"gene_id\t{prefix}a\t{prefix}b\n"
                    f"ENSG00000000001\t{pvals[0]}\t{pvals[2]}\n"
                    f"ENSG00000000002\t{pvals[1]}\t{pvals[3]}\n"
                ),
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
                    f"{prefix}b\tskin\tlesional\n"
                ),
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

    # 2. Omitting data_class defaults uploaded datasets to 'real', requiring Owner authorization (403)
    status, unauth_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "integrate", "space": "SP-T"},
    )
    assert status == 403
    assert json.loads(unauth_bytes)["code"] == "UNAUTHORIZED_REAL_DATA"

    # 3. Assess mode is permitted on uploaded/real data without authorization (no matrix built)
    status, assess_bytes = _req(
        f"{web_url}/api/sessions/{sid}/run",
        method="POST",
        body={"mode": "assess", "space": "SP-T"},
    )
    assert status == 200
    assess_doc = json.loads(assess_bytes)
    assert assess_doc["run_manifest"]["project"]["data_class"] == "real"
    assert assess_doc["summary"]["groups"] == []

    # 4. Integrate with explicit Owner authorization succeeds and records real data_class + auth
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
