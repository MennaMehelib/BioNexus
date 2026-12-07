"""Integration tests for the BioNexus V1 Web UI & JSON API against the real backend."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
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
