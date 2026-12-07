"""BioNexus V1 local Web UI and JSON API built strictly on Python stdlib + BioNexus backend.

No external web framework is required. Every scientific step (intake, compatibility
assessment, gated integration, run verification, HTML reporting, and ZIP export) delegates
directly to the canonical BioNexus backend modules and preserves all safety gates.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import json
import re
import tempfile
import threading
import urllib.parse
import uuid
import webbrowser
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .cli import run_intake
from .engine.export import ExportError, export_bundle, render_html, verify_bundle
from .engine.project import (
    EXIT_NO_GROUP,
    EXIT_OK,
    ProjectError,
    UnauthorizedRealData,
    run_project,
    verify_run,
)
from .engine.synthetic import build_fixture, claims_to_json
from .provenance import sha256_file

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class BioNexusWebError(Exception):
    """HTTP-mapped error from the BioNexus Web service."""

    def __init__(self, message: str, status: int = 400, code: str = "BAD_REQUEST") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def _validate_safe_filename(filename: str) -> str:
    if not isinstance(filename, str) or not filename.strip():
        raise BioNexusWebError("filename must be a non-empty string", 400, "INVALID_FILENAME")
    name = filename.strip()
    if any(sep in name for sep in ("/", "\\", ":", "\x00")) or ".." in name or name in {".", ".."}:
        raise BioNexusWebError(f"unsafe filename rejected: {filename!r}", 400, "UNSAFE_FILENAME")
    return name


def _validate_id(value: str, label: str = "id") -> str:
    if not isinstance(value, str) or not _SAFE_ID_RE.match(value) or ".." in value:
        raise BioNexusWebError(f"invalid {label}: {value!r}", 400, "INVALID_ID")
    return value


def _write_immutable(path: Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise BioNexusWebError(f"refusing to overwrite existing input file: {path.name}", 409, "FILE_EXISTS")
    path.write_bytes(data)
    return sha256_file(path)


def _read_tsv_records(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle, delimiter="\t")]


def build_v1_demo_workspace(root: Path) -> dict[str, Any]:
    """Build deterministic synthetic demo inputs demonstrating all four V1 compatibility outcomes."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    fx = build_fixture(root, include_negatives=True)
    uploads = {u.study_id: u for u in fx["uploads"]}

    # 1. Create S3_WARN: synthetic study identical to S1 expression, paired with an approved metadata
    # decision carrying an explicit tissue-evidence limitation -> COMPATIBLE_WITH_WARNINGS against S1/S2.
    s1 = uploads["S1"]
    warn_matrix = root / "S3_WARN_tpm.tsv"
    warn_matrix.write_bytes(s1.matrix_path.read_bytes())
    raw_meta = root / "S3_WARN_raw_meta.tsv"
    raw_meta.write_text(
        "geo_id\tsource_text\tphenotype\n"
        "G1\tsun_exposed_skin\tlesional\n"
        "G2\tsun_exposed_skin\tnormal\n"
        "G3\tsun_exposed_skin\tlesional\n",
        encoding="utf-8",
        newline="\n",
    )
    dec_path = root / "S3_WARN_decisions.json"
    dec_doc = {
        "status": "approved",
        "decision_id": "DEMO-DEC-WARN-01",
        "approved_by": "Demo Synthetic Reviewer",
        "approved_at": "2026-12-07T00:00:00Z",
        "inputs": {
            "matrix_sha256": sha256_file(warn_matrix),
            "metadata_sha256": sha256_file(raw_meta),
        },
        "limitations": [
            "Synthetic biopsy site nuance: sun-exposed arm skin compared against unspecified skin"
        ],
        "sample_id_mapping": {
            "pairs": [
                {"matrix_id": "s1a", "metadata_id": "G1"},
                {"matrix_id": "s1b", "metadata_id": "G2"},
                {"matrix_id": "s1c", "metadata_id": "G3"},
            ]
        },
        "metadata_projections": [
            {
                "target_field": "tissue",
                "source_column": "source_text",
                "mode": "value_map",
                "value_map": {"sun_exposed_skin": "skin"},
            },
            {
                "target_field": "condition",
                "source_column": "phenotype",
                "mode": "value_map",
                "value_map": {"lesional": "lesional", "normal": "normal"},
            },
        ],
    }
    dec_path.write_text(json.dumps(dec_doc, indent=2), encoding="utf-8", newline="\n")

    # 2. Create S_BLOOD: valid TPM human bulk RNA-seq study in blood -> INCOMPATIBLE with skin studies.
    blood_matrix = root / "S_BLOOD_tpm.tsv"
    blood_matrix.write_bytes(s1.matrix_path.read_bytes())
    blood_meta = root / "S_BLOOD_meta.tsv"
    blood_meta.write_text(
        "sample_id\ttissue\tcondition\n"
        "s1a\tblood\tnormal\n"
        "s1b\tblood\tnormal\n"
        "s1c\tblood\tlesional\n",
        encoding="utf-8",
        newline="\n",
    )

    ann = fx["annotation"]
    demo_studies = [
        _study_from_upload(uploads["S1"]),
        _study_from_upload(uploads["S2"]),
        {
            "study_id": "S3_WARN",
            "matrix_path": str(warn_matrix),
            "matrix_sha256": sha256_file(warn_matrix),
            "metadata_path": str(raw_meta),
            "metadata_sha256": sha256_file(raw_meta),
            "decisions_path": str(dec_path),
            "decisions_sha256": sha256_file(dec_path),
            "sample_column": "geo_id",
            "tissue_column": "tissue",
            "condition_column": "condition",
            "representation": "TPM",
            "representation_citation": "synthetic methods: TPM",
            "id_namespace": "ensembl_gene",
            "quantifier_family": None,
            "universe_citation": None,
            "read_assignment": "unknown",
            "read_assignment_citation": None,
            "j02_claims": claims_to_json(uploads["S1"].j02_claims),
        },
        _study_from_upload(uploads["S6"]),
        {
            "study_id": "S_BLOOD",
            "matrix_path": str(blood_matrix),
            "matrix_sha256": sha256_file(blood_matrix),
            "metadata_path": str(blood_meta),
            "metadata_sha256": sha256_file(blood_meta),
            "decisions_path": None,
            "decisions_sha256": None,
            "sample_column": "sample_id",
            "tissue_column": "tissue",
            "condition_column": "condition",
            "representation": "TPM",
            "representation_citation": "synthetic methods: TPM",
            "id_namespace": "ensembl_gene",
            "quantifier_family": None,
            "universe_citation": None,
            "read_assignment": "unknown",
            "read_assignment_citation": None,
            "j02_claims": claims_to_json(uploads["S1"].j02_claims),
        },
        _study_from_upload(uploads["X1"]),
    ]
    return {
        "annotation": {
            "path": str(ann.path),
            "release": ann.release,
            "sha256": ann.sha256,
            "gene_id_column": ann.gene_id_column,
            "symbol_column": ann.symbol_column,
            "origin": "server_synthetic_demo",
        },
        "studies": [{**st, "origin": "server_synthetic_demo"} for st in demo_studies],
    }


def _study_from_upload(u) -> dict[str, Any]:
    return {
        "study_id": u.study_id,
        "matrix_path": str(u.matrix_path),
        "matrix_sha256": sha256_file(u.matrix_path),
        "metadata_path": str(u.metadata_path) if u.metadata_path else None,
        "metadata_sha256": sha256_file(u.metadata_path) if u.metadata_path else None,
        "decisions_path": None,
        "decisions_sha256": None,
        "sample_column": u.sample_column,
        "tissue_column": u.tissue_column,
        "condition_column": u.condition_column,
        "representation": u.declared_representation,
        "representation_citation": u.representation_citation,
        "id_namespace": u.id_namespace,
        "quantifier_family": u.quantifier_family,
        "universe_citation": u.universe_citation,
        "read_assignment": u.read_assignment,
        "read_assignment_citation": u.read_assignment_citation,
        "j02_claims": claims_to_json(u.j02_claims) if u.j02_claims else {},
    }


class BioNexusWebService:
    """Session-scoped orchestrator connecting HTTP requests to the real BioNexus backend."""

    def __init__(self, workspace_dir: Path) -> None:
        self.workspace_dir = Path(workspace_dir).resolve()
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _session_dir(self, session_id: str) -> Path:
        sid = _validate_id(session_id, "session_id")
        sdir = self.workspace_dir / sid
        if not sdir.is_dir():
            raise BioNexusWebError(f"session not found: {sid}", 404, "SESSION_NOT_FOUND")
        return sdir

    def _state_path(self, sdir: Path) -> Path:
        return sdir / "session.json"

    def _load_state(self, sdir: Path) -> dict[str, Any]:
        return json.loads(self._state_path(sdir).read_text(encoding="utf-8"))

    def _save_state(self, sdir: Path, state: dict[str, Any]) -> None:
        self._state_path(sdir).write_text(json.dumps(state, indent=2), encoding="utf-8")

    def create_session(self) -> dict[str, Any]:
        sid = f"s_{uuid.uuid4().hex[:12]}"
        sdir = self.workspace_dir / sid
        (sdir / "inputs").mkdir(parents=True, exist_ok=True)
        (sdir / "intake").mkdir(parents=True, exist_ok=True)
        (sdir / "runs").mkdir(parents=True, exist_ok=True)
        state = {
            "session_id": sid,
            "annotation": None,
            "studies": {},
            "intake_runs": [],
            "engine_runs": [],
        }
        self._save_state(sdir, state)
        return self.get_session(sid)

    def get_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            return {
                "session_id": state["session_id"],
                "annotation": state["annotation"],
                "studies": list(state["studies"].values()),
                "intake_runs": state["intake_runs"],
                "engine_runs": state["engine_runs"],
            }

    def load_demo(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            demo_dir = sdir / "demo_inputs"
            if demo_dir.exists() and any(demo_dir.iterdir()):
                demo_dir = sdir / f"demo_inputs_{uuid.uuid4().hex[:6]}"
            demo = build_v1_demo_workspace(demo_dir)
            state["annotation"] = demo["annotation"]
            for st in demo["studies"]:
                state["studies"][st["study_id"]] = st
            self._save_state(sdir, state)
            return self.get_session_unlocked(state)

    def get_session_unlocked(self, state: dict[str, Any]) -> dict[str, Any]:
        return {
            "session_id": state["session_id"],
            "annotation": state["annotation"],
            "studies": list(state["studies"].values()),
            "intake_runs": state["intake_runs"],
            "engine_runs": state["engine_runs"],
        }

    def upload_file(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        role = payload.get("role")
        if role not in {"matrix", "metadata", "annotation", "decisions", "claims"}:
            raise BioNexusWebError(
                "role must be one of matrix, metadata, annotation, decisions, claims",
                400,
                "INVALID_ROLE",
            )
        filename = _validate_safe_filename(str(payload.get("filename", "")))
        if "content_base64" in payload and payload["content_base64"] is not None:
            try:
                raw_bytes = base64.b64decode(str(payload["content_base64"]), validate=True)
            except Exception as exc:
                raise BioNexusWebError(f"invalid content_base64: {exc}", 400, "INVALID_BASE64") from None
        elif "content_text" in payload and payload["content_text"] is not None:
            raw_bytes = str(payload["content_text"]).encode("utf-8")
        else:
            raise BioNexusWebError("upload requires content_text or content_base64", 400, "MISSING_CONTENT")

        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            slot = uuid.uuid4().hex[:8]
            dest = sdir / "inputs" / slot / filename
            digest = _write_immutable(dest, raw_bytes)

            if role == "annotation":
                state["annotation"] = {
                    "path": str(dest),
                    "release": str(payload.get("release") or "custom-annotation"),
                    "sha256": digest,
                    "gene_id_column": str(payload.get("gene_id_column") or "gene_id"),
                    "symbol_column": str(payload.get("symbol_column") or "gene_name"),
                    "origin": "user_upload",
                }
                self._save_state(sdir, state)
                return {
                    "role": role,
                    "path": str(dest),
                    "sha256": digest,
                    "bytes": len(raw_bytes),
                    "annotation": state["annotation"],
                }

            study_id = str(payload.get("study_id") or "").strip()
            if not study_id or any(c in study_id for c in ":/\\|"):
                raise BioNexusWebError("study_id must be non-empty without : / \\ |", 400, "INVALID_STUDY_ID")
            st = state["studies"].get(study_id) or {
                "study_id": study_id,
                "origin": "user_upload",
                "matrix_path": None,
                "matrix_sha256": None,
                "metadata_path": None,
                "metadata_sha256": None,
                "decisions_path": None,
                "decisions_sha256": None,
                "claims_path": None,
                "claims_sha256": None,
                "sample_column": "sample_id",
                "tissue_column": "tissue",
                "condition_column": "condition",
                "representation": str(payload.get("representation") or "TPM"),
                "representation_citation": payload.get("representation_citation") or "User upload declaration",
                "id_namespace": str(payload.get("id_namespace") or "ensembl_gene"),
                "quantifier_family": payload.get("quantifier_family") or None,
                "universe_citation": payload.get("universe_citation") or None,
                "read_assignment": str(payload.get("read_assignment") or "unknown"),
                "read_assignment_citation": payload.get("read_assignment_citation") or None,
                "j02_claims": {},
            }
            if role == "matrix":
                st["matrix_path"] = str(dest)
                st["matrix_sha256"] = digest
            elif role == "metadata":
                st["metadata_path"] = str(dest)
                st["metadata_sha256"] = digest
                if payload.get("sample_column"):
                    st["sample_column"] = str(payload["sample_column"])
                if payload.get("tissue_column"):
                    st["tissue_column"] = str(payload["tissue_column"])
                if payload.get("condition_column"):
                    st["condition_column"] = str(payload["condition_column"])
            elif role == "decisions":
                st["decisions_path"] = str(dest)
                st["decisions_sha256"] = digest
            elif role == "claims":
                st["claims_path"] = str(dest)
                st["claims_sha256"] = digest
            for key in ("representation", "representation_citation", "id_namespace", "quantifier_family",
                        "universe_citation", "read_assignment", "read_assignment_citation"):
                if payload.get(key) is not None and payload.get(key) != "":
                    st[key] = payload[key]
            # Any user upload touching this study revokes server_synthetic_demo status permanently.
            st["origin"] = "user_upload"
            state["studies"][study_id] = st
            self._save_state(sdir, state)
            return {
                "role": role,
                "study_id": study_id,
                "path": str(dest),
                "sha256": digest,
                "bytes": len(raw_bytes),
                "study": st,
            }

    def update_study(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        study_id = str(payload.get("study_id") or "").strip()
        if not study_id:
            raise BioNexusWebError("study_id is required", 400, "INVALID_STUDY_ID")
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            if study_id not in state["studies"]:
                raise BioNexusWebError(f"study not found: {study_id}", 404, "STUDY_NOT_FOUND")
            st = state["studies"][study_id]
            for key in (
                "representation",
                "representation_citation",
                "id_namespace",
                "quantifier_family",
                "universe_citation",
                "read_assignment",
                "read_assignment_citation",
                "sample_column",
                "tissue_column",
                "condition_column",
            ):
                if key in payload:
                    val = payload[key]
                    st[key] = val if (val not in {"", None} or key in {"quantifier_family", "universe_citation", "read_assignment_citation"}) else st[key]
            state["studies"][study_id] = st
            self._save_state(sdir, state)
            return st

    def run_study_intake(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        study_id = str(payload.get("study_id") or "").strip()
        if not study_id:
            raise BioNexusWebError("study_id is required", 400, "INVALID_STUDY_ID")
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            st = state["studies"].get(study_id)
            if not st:
                raise BioNexusWebError(f"study not found: {study_id}", 404, "STUDY_NOT_FOUND")
            if not st.get("matrix_path") or not st.get("metadata_path"):
                raise BioNexusWebError(
                    f"study {study_id} needs both matrix and metadata uploaded before running intake",
                    400,
                    "INCOMPLETE_STUDY",
                )
            intake_id = f"in_{uuid.uuid4().hex[:8]}"
            out_dir = sdir / "intake" / intake_id
            declared = payload.get("declared") or {
                "study": study_id,
                "organism": str(payload.get("organism") or "Homo sapiens"),
                "technology": str(payload.get("technology") or "bulk RNA-seq"),
                "level": str(payload.get("level") or "gene"),
                "representation": st.get("representation") or "TPM",
                "id_type": st.get("id_namespace") or "ensembl_gene",
            }
            meta_col = str(payload.get("metadata_id_column") or st.get("sample_column") or "sample_id")
            try:
                res = run_intake(
                    matrix_path=Path(st["matrix_path"]),
                    metadata_path=Path(st["metadata_path"]),
                    out_dir=out_dir,
                    declared=declared,
                    metadata_id_column=meta_col,
                )
            except (ValueError, OSError) as exc:
                raise BioNexusWebError(f"intake failed: {exc}", 400, "INTAKE_ERROR") from None

            records_doc = json.loads(res.records_path.read_text(encoding="utf-8"))
            prov_doc = json.loads(res.provenance_path.read_text(encoding="utf-8"))
            summary = {
                "intake_id": intake_id,
                "study_id": study_id,
                "state": res.state.value,
                "refusal_reason": res.refusal_reason,
                "record_count": len(res.records),
                "out_dir": str(out_dir),
                "records": records_doc.get("records", []),
                "provenance": prov_doc,
            }
            state["intake_runs"].append({
                "intake_id": intake_id,
                "study_id": study_id,
                "state": res.state.value,
                "refusal_reason": res.refusal_reason,
                "record_count": len(res.records),
            })
            self._save_state(sdir, state)
            return summary

    def run_engine(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        mode = str(payload.get("mode") or "assess")
        space = str(payload.get("space") or "SP-T")
        requested_dc = payload.get("data_class")
        offset_c = payload.get("offset_c", 1.0)
        owner_auth = payload.get("owner_authorization")
        selected_ids = payload.get("study_ids")

        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            ann = state.get("annotation")
            if not ann:
                raise BioNexusWebError(
                    "annotation file must be uploaded or demo loaded before running engine",
                    400,
                    "MISSING_ANNOTATION",
                )
            all_studies = list(state["studies"].values())
            if selected_ids:
                want = set(selected_ids)
                studies = [s for s in all_studies if s["study_id"] in want]
            else:
                studies = all_studies
            if not studies:
                raise BioNexusWebError("no studies available to run", 400, "NO_STUDIES")

            all_server_demo = (
                ann.get("origin") == "server_synthetic_demo"
                and all(st.get("origin") == "server_synthetic_demo" for st in studies)
            )
            if not all_server_demo:
                if requested_dc == "synthetic":
                    raise BioNexusWebError(
                        "user-uploaded datasets cannot be classified as 'synthetic'; uploaded datasets "
                        "are enforced server-side as 'real' (assess mode is permitted without authorization; "
                        "integrate mode requires explicit Owner authorization)",
                        403,
                        "DATA_CLASS_MISCLASSIFICATION",
                    )
                if requested_dc not in (None, "real"):
                    raise BioNexusWebError(
                        f"invalid data_class: {requested_dc!r}",
                        400,
                        "INVALID_DATA_CLASS",
                    )
                data_class = "real"
            else:
                if requested_dc not in (None, "synthetic", "real"):
                    raise BioNexusWebError(
                        f"invalid data_class: {requested_dc!r}",
                        400,
                        "INVALID_DATA_CLASS",
                    )
                data_class = str(requested_dc or "synthetic")

            project_studies = []
            for st in studies:
                if not st.get("matrix_path"):
                    raise BioNexusWebError(f"study {st['study_id']} has no matrix uploaded", 400, "INCOMPLETE_STUDY")
                entry: dict[str, Any] = {
                    "study_id": st["study_id"],
                    "matrix": {"path": st["matrix_path"], "sha256": st["matrix_sha256"]},
                    "representation": st.get("representation") or "TPM",
                    "representation_citation": st.get("representation_citation"),
                    "id_namespace": st.get("id_namespace") or "ensembl_gene",
                }
                if st.get("metadata_path"):
                    meta_obj: dict[str, Any] = {
                        "path": st["metadata_path"],
                        "sha256": st["metadata_sha256"],
                        "sample_column": st.get("sample_column") or "sample_id",
                    }
                    if st.get("decisions_path"):
                        meta_obj["decisions"] = {
                            "path": st["decisions_path"],
                            "sha256": st["decisions_sha256"],
                        }
                    else:
                        meta_obj["tissue_column"] = st.get("tissue_column") or "tissue"
                        meta_obj["condition_column"] = st.get("condition_column") or "condition"
                    entry["metadata"] = meta_obj
                for opt in ("quantifier_family", "universe_citation", "read_assignment_citation"):
                    if st.get(opt):
                        entry[opt] = st[opt]
                if st.get("read_assignment") and st["read_assignment"] != "unknown":
                    entry["read_assignment"] = st["read_assignment"]
                if st.get("claims_path"):
                    entry["j02_claims_file"] = {"path": st["claims_path"], "sha256": st["claims_sha256"]}
                elif st.get("j02_claims"):
                    entry["j02_claims"] = st["j02_claims"]
                project_studies.append(entry)

            run_id = f"run_{uuid.uuid4().hex[:8]}"
            proj_path = sdir / "runs" / f"{run_id}_project.json"
            out_dir = sdir / "runs" / run_id
            proj_doc = {
                "schema": "bionexus.project.v1",
                "data_class": data_class,
                "mode": mode,
                "space": space,
                "annotation": {
                    "path": ann["path"],
                    "release": ann["release"],
                    "sha256": ann["sha256"],
                    "gene_id_column": ann.get("gene_id_column", "gene_id"),
                    "symbol_column": ann.get("symbol_column", "gene_name"),
                },
                "studies": project_studies,
            }
            if space in {"SP-T", "SP-P"}:
                offset_key = "offset_c_P" if space == "SP-P" else "offset_c_T"
                proj_doc[offset_key] = float(offset_c)
            proj_path.write_text(json.dumps(proj_doc, indent=2), encoding="utf-8")

            try:
                exit_code, result = run_project(
                    proj_path,
                    out_dir,
                    mode=mode,
                    owner_authorization=owner_auth,
                )
            except UnauthorizedRealData as exc:
                raise BioNexusWebError(str(exc), 403, "UNAUTHORIZED_REAL_DATA") from None
            except ProjectError as exc:
                raise BioNexusWebError(str(exc), 400, "PROJECT_ERROR") from None
            except AssertionError as exc:
                raise BioNexusWebError(f"V-01 internal validation failed: {exc}", 500, "V01_FAILED") from None

            if exit_code not in (EXIT_OK, EXIT_NO_GROUP):
                raise BioNexusWebError(f"engine exited with status {exit_code}", 500, "ENGINE_ERROR")

            verification = verify_run(out_dir)
            manifest = json.loads((out_dir / "run_manifest.json").read_text(encoding="utf-8"))
            study_runs = json.loads((out_dir / "study_runs.json").read_text(encoding="utf-8"))
            compatibility = json.loads((out_dir / "compatibility.json").read_text(encoding="utf-8"))
            groups = json.loads((out_dir / "groups.json").read_text(encoding="utf-8"))
            questions = json.loads((out_dir / "questions.json").read_text(encoding="utf-8"))
            exclusions = _read_tsv_records(out_dir / "exclusions.tsv")
            report_md = (out_dir / "report.md").read_text(encoding="utf-8")

            state["engine_runs"].append({
                "run_id": run_id,
                "mode": mode,
                "space": space,
                "data_class": data_class,
                "exit_code": exit_code,
                "summary": result["summary"],
            })
            self._save_state(sdir, state)
            return {
                "run_id": run_id,
                "exit_code": exit_code,
                "verification": verification,
                "summary": result["summary"],
                "study_runs": study_runs,
                "compatibility": compatibility,
                "groups": groups,
                "questions": questions,
                "exclusions": exclusions,
                "report_md": report_md,
                "run_manifest": manifest,
            }

    def _run_dir(self, session_id: str, run_id: str) -> Path:
        sdir = self._session_dir(session_id)
        rid = _validate_id(run_id, "run_id")
        rdir = sdir / "runs" / rid
        if not rdir.is_dir():
            raise BioNexusWebError(f"run not found: {rid}", 404, "RUN_NOT_FOUND")
        return rdir

    def verify_run_api(self, session_id: str, run_id: str) -> dict[str, Any]:
        with self._lock:
            return verify_run(self._run_dir(session_id, run_id))

    def render_html_api(self, session_id: str, run_id: str) -> str:
        with self._lock:
            try:
                return render_html(self._run_dir(session_id, run_id))
            except ExportError as exc:
                raise BioNexusWebError(str(exc), 409, "EXPORT_REFUSED") from None

    def export_bundle_api(self, session_id: str, run_id: str) -> dict[str, Any]:
        with self._lock:
            sdir = self._session_dir(session_id)
            rdir = self._run_dir(session_id, run_id)
            run_ver = verify_run(rdir)
            if not run_ver["passed"]:
                raise BioNexusWebError(
                    "refusing export: run directory failed verification: "
                    + "; ".join(run_ver.get("problems") or ["unknown run verification failure"]),
                    409,
                    "RUN_VERIFY_FAILED",
                )
            expected_rm_sha = sha256_file(rdir / "run_manifest.json")
            exports_dir = sdir / "exports"
            exports_dir.mkdir(parents=True, exist_ok=True)
            bundle_path = exports_dir / f"{run_id}_bundle.zip"
            state = self._load_state(sdir)
            exports_map = state.setdefault("exports", {})
            if not bundle_path.exists():
                try:
                    info = export_bundle(rdir, bundle_path)
                except ExportError as exc:
                    raise BioNexusWebError(str(exc), 409, "EXPORT_REFUSED") from None
                exports_map[run_id] = info["bundle_sha256"]
                self._save_state(sdir, state)
            else:
                actual_sha = sha256_file(bundle_path)
                pinned_sha = exports_map.get(run_id)
                if pinned_sha and actual_sha != pinned_sha:
                    raise BioNexusWebError(
                        "cached export bundle SHA-256 changed since export",
                        409,
                        "BUNDLE_VERIFY_FAILED",
                    )
                info = {
                    "bundle_path": str(bundle_path),
                    "bundle_sha256": actual_sha,
                    "run_manifest_sha256": expected_rm_sha,
                    "run_verification": run_ver,
                }
            b_ver = verify_bundle(bundle_path)
            if not b_ver["passed"] or b_ver.get("run_manifest_sha256") != expected_rm_sha:
                raise BioNexusWebError(
                    "export bundle failed verification: "
                    + "; ".join(b_ver.get("problems") or ["run manifest digest mismatch"]),
                    409,
                    "BUNDLE_VERIFY_FAILED",
                )
            return {
                **info,
                "bundle_verification": b_ver,
                "download_url": f"/api/sessions/{session_id}/runs/{run_id}/bundle.zip",
            }

    def read_bundle_bytes(self, session_id: str, run_id: str) -> tuple[str, bytes]:
        with self._lock:
            sdir = self._session_dir(session_id)
            rid = _validate_id(run_id, "run_id")
            bundle_path = sdir / "exports" / f"{rid}_bundle.zip"
            if not bundle_path.is_file():
                raise BioNexusWebError("bundle has not been exported yet", 404, "BUNDLE_NOT_FOUND")
            state = self._load_state(sdir)
            pinned_sha = (state.get("exports") or {}).get(rid)
            if pinned_sha and sha256_file(bundle_path) != pinned_sha:
                raise BioNexusWebError("cached export bundle SHA-256 changed since export", 409, "BUNDLE_VERIFY_FAILED")
            ver = verify_bundle(bundle_path)
            if not ver["passed"]:
                raise BioNexusWebError("bundle failed verification", 409, "BUNDLE_VERIFY_FAILED")
            return f"bionexus_{rid}_bundle.zip", bundle_path.read_bytes()

    def verify_uploaded_bundle(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Verify a user-selected exported .zip bundle and inspect its embedded run summary."""
        filename = _validate_safe_filename(str(payload.get("filename") or "bundle.zip"))
        b64 = payload.get("content_base64")
        if not isinstance(b64, str) or not b64.strip():
            raise BioNexusWebError("content_base64 is required to verify a bundle", 400, "MISSING_CONTENT")
        try:
            raw_bytes = base64.b64decode(b64, validate=True)
        except Exception as exc:
            raise BioNexusWebError(f"invalid content_base64: {exc}", 400, "INVALID_BASE64") from None
        if len(raw_bytes) > 50 * 1024 * 1024:
            raise BioNexusWebError("bundle exceeds 50 MiB upload limit", 413, "PAYLOAD_TOO_LARGE")

        bundle_sha = hashlib.sha256(raw_bytes).hexdigest()
        with tempfile.TemporaryDirectory(prefix="bionexus_verify_") as tmp_dir:
            tmp_zip = Path(tmp_dir) / filename
            tmp_zip.write_bytes(raw_bytes)
            ver = verify_bundle(tmp_zip)
            run_summary = None
            report_html_available = False
            if ver.get("passed"):
                with zipfile.ZipFile(tmp_zip, "r") as zf:
                    if "run_manifest.json" in zf.namelist():
                        rm = json.loads(zf.read("run_manifest.json").decode("utf-8"))
                        run_summary = rm.get("summary")
                    report_html_available = "report.html" in zf.namelist()
            return {
                "filename": filename,
                "bundle_sha256": bundle_sha,
                "verification": ver,
                "run_summary": run_summary,
                "report_html_available": report_html_available,
            }


_HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioNexus V1 — Bulk RNA-Seq Compatibility &amp; Integration Workbench</title>
<style>
  :root {
    --bg: #f3f6fa; --card: #ffffff; --ink: #122033; --muted: #556377;
    --line: #d6e0ec; --brand: #0f4c5c; --brand2: #1b6b7d;
    --ok-bg: #dcfce7; --ok-fg: #166534;
    --warn-bg: #fef3c7; --warn-fg: #92400e;
    --rev-bg: #e0f2fe; --rev-fg: #075985;
    --bad-bg: #fee2e2; --bad-fg: #991b1b;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
         background: var(--bg); color: var(--ink); line-height: 1.45; }
  .container { max-width: 1260px; margin: 0 auto; padding: 20px; }
  .hero { background: linear-gradient(135deg, #0b253c, var(--brand)); color: #fff;
          padding: 22px 26px; border-radius: 12px; margin-bottom: 18px; }
  .hero h1 { margin: 0 0 6px 0; font-size: 1.5rem; }
  .hero p { margin: 0; opacity: 0.92; font-size: 0.93rem; }
  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }
  @media (max-width: 900px) { .row { grid-template-columns: 1fr; } }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 10px;
          padding: 16px 18px; margin-bottom: 16px; }
  .card h2 { margin: 0 0 12px 0; font-size: 1.05rem; color: var(--brand);
             border-bottom: 1px solid var(--line); padding-bottom: 6px; }
  label { display: block; font-size: 0.82rem; font-weight: 600; color: var(--muted); margin-top: 8px; }
  input, select { width: 100%; padding: 7px 9px; margin-top: 3px; border: 1px solid #c7d3e3;
                  border-radius: 6px; font-size: 0.9rem; background: #fff; }
  .inline-fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
  .btns { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
  button, a.btn {
    border: 0; border-radius: 7px; padding: 9px 14px; font-size: 0.88rem; font-weight: 600;
    cursor: pointer; background: var(--brand); color: #fff; text-decoration: none; display: inline-block;
  }
  button.sec, a.btn.sec { background: #334e68; }
  button.good { background: #15803d; }
  button.outline, a.btn.outline { background: #fff; color: var(--brand); border: 1px solid var(--brand); }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
  th, td { text-align: left; padding: 7px 8px; border-bottom: 1px solid #edf2f7; vertical-align: top; }
  th { font-size: 0.78rem; text-transform: uppercase; color: var(--muted); }
  code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.83em; }
  .badge { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 0.78rem; font-weight: 600; }
  .b-ok { background: var(--ok-bg); color: var(--ok-fg); }
  .b-warn { background: var(--warn-bg); color: var(--warn-fg); }
  .b-rev { background: var(--rev-bg); color: var(--rev-fg); }
  .b-bad { background: var(--bad-bg); color: var(--bad-fg); }
  .status { padding: 10px 14px; border-radius: 8px; margin-bottom: 14px; font-size: 0.9rem; display: none; }
  .status.show { display: block; }
  .status.info { background: #e0f2fe; color: #075985; border: 1px solid #bae6fd; }
  .status.err { background: #fee2e2; color: #991b1b; border: 1px solid #fecaca; }
  .status.ok { background: #dcfce7; color: #166534; border: 1px solid #bbf7d0; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 14px; }
  .kpi { border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; background: #fafcff; }
  .kpi .lbl { font-size: 0.75rem; color: var(--muted); text-transform: uppercase; }
  .kpi .num { font-size: 1.25rem; font-weight: 700; margin-top: 2px; }
  .muted { color: var(--muted); font-size: 0.88rem; }
  pre { background: #f1f5f9; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 0.82rem; }
</style>
</head>
<body>
<div class="container">
  <div class="hero">
    <h1>BioNexus V1 &mdash; Compatibility &amp; Integration Engine</h1>
    <p>Evidence-driven scientific compatibility engine for human bulk RNA-seq gene-level matrices.
       Inputs remain immutable (SHA-256 pinned); unsupported merges fail closed.</p>
  </div>

  <div id="statusBox" class="status"></div>

  <div class="row">
    <div class="card">
      <h2>1. Workspace &amp; Dataset Inputs</h2>
      <p class="muted">Load the built-in reproducible synthetic demo (covers all 4 compatibility states)
        or upload pinned annotation, matrices, metadata, and approved decisions.</p>
      <div class="btns">
        <button id="btnLoadDemo" onclick="loadDemo()">Load Reproducible Synthetic Demo</button>
        <button class="outline" onclick="newSession()">New Clean Session</button>
      </div>
      <div class="inline-fields" style="margin-top:10px;">
        <div>
          <label for="upRole">File Role</label>
          <select id="upRole" onchange="onRoleChange()">
            <option value="matrix">Expression Matrix (.tsv/.csv/.gz)</option>
            <option value="metadata">Sample Metadata (.tsv/.csv)</option>
            <option value="annotation">Pinned Gene Annotation (.tsv)</option>
            <option value="decisions">Approved Metadata Decisions (.json)</option>
          </select>
        </div>
        <div>
          <label for="upStudy">Study ID (for matrix/meta/decisions)</label>
          <input id="upStudy" placeholder="e.g. STUDY_A">
        </div>
      </div>
      <div class="inline-fields">
        <div>
          <label for="upRep">Declared Representation</label>
          <select id="upRep">
            <option value="TPM">TPM (R4)</option>
            <option value="RPKM">RPKM (R5)</option>
            <option value="FPKM">FPKM (R5)</option>
            <option value="counts">counts (R1 - SP-C or SP-P)</option>
            <option value="CPM">CPM (R3 - SP-P only)</option>
          </select>
        </div>
        <div>
          <label for="upNs">Gene ID Namespace</label>
          <select id="upNs">
            <option value="ensembl_gene">ensembl_gene</option>
            <option value="symbol">symbol</option>
            <option value="entrez_gene">entrez_gene</option>
          </select>
        </div>
        <div>
          <label for="upFile">Choose File</label>
          <input id="upFile" type="file">
        </div>
      </div>
      <div class="btns">
        <button class="sec" onclick="uploadSelected()">Upload &amp; Pin SHA-256</button>
      </div>
      <p class="muted" id="annInfo" style="margin-top:10px;">Annotation: none loaded yet.</p>
    </div>

    <div class="card">
      <h2>2. Engine Execution &amp; Safeguards</h2>
      <div class="inline-fields">
        <div>
          <label for="runSpace">Target Integration Space</label>
          <select id="runSpace">
            <option value="SP-T">SP-T (TPM log2 space)</option>
            <option value="SP-P">SP-P (CPM log2 space)</option>
            <option value="SP-C">SP-C (Raw integer counts, uncorrected)</option>
          </select>
        </div>
        <div>
          <label for="runDataClass">Data Class (uploads forced to real)</label>
          <select id="runDataClass" onchange="toggleOwnerAuth()">
            <option value="synthetic">synthetic (server demo only)</option>
            <option value="real">real (requires Owner auth to integrate)</option>
          </select>
        </div>
        <div>
          <label for="runOffset">Offset c</label>
          <input id="runOffset" type="number" step="0.1" min="0.1" value="1.0">
        </div>
      </div>
      <div id="ownerAuthWrap" style="display:none;">
        <label for="ownerAuth">Owner Authorization (required for real-data integrate)</label>
        <input id="ownerAuth" placeholder="Leave blank to verify fail-closed guard">
      </div>
      <div class="btns">
        <button onclick="runEngine('assess')">1. Assess Compatibility (No Matrix)</button>
        <button class="good" onclick="runEngine('integrate')">2. Run Permitted Integration</button>
        <button class="sec" id="btnVerifyRun" onclick="verifyCurrentRun()" disabled>Verify Run Hashes</button>
        <a class="btn outline" id="btnHtmlReport" href="#" target="_blank" style="display:none;">Open HTML Report</a>
        <button class="outline" id="btnExportZip" onclick="exportBundle()" disabled>Export Verified ZIP Bundle</button>
        <a class="btn good" id="btnDownloadZip" href="#" style="display:none;">Download Bundle (.zip)</a>
      </div>
      <div id="verifyOutput" class="muted" style="margin-top:10px;"></div>
    </div>
  </div>

  <div class="card">
    <h2>3. Uploaded / Session Studies</h2>
    <div id="studiesTable"><p class="muted">No studies loaded yet. Click "Load Reproducible Synthetic Demo" or upload datasets.</p></div>
  </div>

  <div class="card" id="intakeCard" style="display:none;">
    <h2>4. Study Intake Verification (M1)</h2>
    <div id="intakeSummary"></div>
  </div>

  <div class="card" id="resultsCard" style="display:none;">
    <h2>5. Compatibility, Exclusions, Integration &amp; Unlock Questions</h2>
    <div class="kpis" id="kpiRow"></div>
    <h3>Study Admissions</h3>
    <div id="admitTable"></div>
    <h3>Pairwise Compatibility Matrix (J-04)</h3>
    <div id="pairTable"></div>
    <h3>Planned &amp; Integrated Groups (with V-01 Validation)</h3>
    <div id="groupTable"></div>
    <h3>Ranked Unlock Questions</h3>
    <div id="questionTable"></div>
    <h3>Exclusions</h3>
    <div id="exclusionTable"></div>
    <h3>Text Summary (report.md)</h3>
    <pre id="reportPre"></pre>
  </div>

  <div class="card">
    <h2>6. Reopen &amp; Verify Exported Bundle (.zip)</h2>
    <p class="muted">Select any previously exported BioNexus <code>.zip</code> bundle to re-check
       every SHA-256 member hash against <code>bundle_manifest.json</code> and inspect the verified run summary.</p>
    <div class="inline-fields">
      <div>
        <label for="verifyZipFile">Choose Exported Bundle (.zip)</label>
        <input id="verifyZipFile" type="file" accept=".zip">
      </div>
    </div>
    <div class="btns">
      <button class="sec" onclick="verifyUploadedBundle()">Verify Exported Bundle</button>
    </div>
    <div id="verifyBundleResult" style="margin-top:10px;"></div>
  </div>
</div>

<script>
let sessionId = null;
let currentRunId = null;

function esc(v) {
  return String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function setStatus(msg, cls = 'info') {
  const el = document.getElementById('statusBox');
  el.className = 'status show ' + cls;
  el.textContent = msg;
}

function toggleOwnerAuth() {
  const dc = document.getElementById('runDataClass').value;
  document.getElementById('ownerAuthWrap').style.display = (dc === 'real') ? 'block' : 'none';
}

function badge(state) {
  const map = {
    compatible: 'b-ok', admitted: 'b-ok',
    compatible_with_warnings: 'b-warn',
    requires_manual_review: 'b-rev',
    incompatible: 'b-bad', excluded: 'b-bad'
  };
  return `<span class="badge ${map[state] || ''}">${esc(state)}</span>`;
}

async function api(url, opts = {}) {
  const resp = await fetch(url, opts);
  const text = await resp.text();
  let data;
  try { data = JSON.parse(text); } catch { data = { error: text }; }
  if (!resp.ok) throw new Error(data.error || (`HTTP ${resp.status}`));
  return data;
}

async function newSession() {
  try {
    const s = await api('/api/sessions', { method: 'POST', body: '{}' });
    sessionId = s.session_id;
    currentRunId = null;
    document.getElementById('resultsCard').style.display = 'none';
    document.getElementById('intakeCard').style.display = 'none';
    document.getElementById('btnVerifyRun').disabled = true;
    document.getElementById('btnExportZip').disabled = true;
    document.getElementById('btnHtmlReport').style.display = 'none';
    document.getElementById('btnDownloadZip').style.display = 'none';
    document.getElementById('runDataClass').value = 'synthetic';
    toggleOwnerAuth();
    renderSession(s);
    setStatus('Created fresh workspace session ' + sessionId, 'info');
  } catch (e) { setStatus(e.message, 'err'); }
}

function onRoleChange() {
  const isAnn = document.getElementById('upRole').value === 'annotation';
  document.getElementById('upStudy').disabled = isAnn;
  document.getElementById('upRep').disabled = isAnn;
  document.getElementById('upNs').disabled = isAnn;
}

async function loadDemo() {
  try {
    if (!sessionId) await newSession();
    setStatus('Generating reproducible synthetic demo datasets...', 'info');
    const s = await api(`/api/sessions/${sessionId}/load-demo`, { method: 'POST', body: '{}' });
    const hasUploads = (s.annotation && s.annotation.origin !== 'server_synthetic_demo')
      || (s.studies || []).some(st => st.origin !== 'server_synthetic_demo');
    if (!hasUploads) {
      document.getElementById('runDataClass').value = 'synthetic';
      toggleOwnerAuth();
    }
    renderSession(s);
    setStatus('Synthetic demo loaded (' + s.studies.length + ' studies). Run Intake or Compatibility Assessment next.', 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

async function uploadSelected() {
  try {
    if (!sessionId) await newSession();
    const fileEl = document.getElementById('upFile');
    if (!fileEl.files.length) return setStatus('Select a file first.', 'err');
    const file = fileEl.files[0];
    const role = document.getElementById('upRole').value;
    const studyId = document.getElementById('upStudy').value.trim();
    if (role !== 'annotation' && !studyId) {
      return setStatus('Enter a Study ID before uploading a matrix, metadata, or decisions file.', 'err');
    }
    const buf = await file.arrayBuffer();
    const bytes = new Uint8Array(buf);
    let bin = '';
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    const b64 = btoa(bin);
    const res = await api(`/api/sessions/${sessionId}/upload`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        role, filename: file.name, content_base64: b64, study_id: studyId,
        representation: document.getElementById('upRep').value,
        id_namespace: document.getElementById('upNs').value
      })
    });
    const s = await api(`/api/sessions/${sessionId}`);
    renderSession(s);
    setStatus(`Uploaded ${file.name} (${role}), SHA-256: ${res.sha256.slice(0, 16)}...`, 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

function renderSession(s) {
  const ann = s.annotation;
  const hasUploads = (ann && ann.origin !== 'server_synthetic_demo')
    || (s.studies || []).some(st => st.origin !== 'server_synthetic_demo');
  if (hasUploads) {
    document.getElementById('runDataClass').value = 'real';
    toggleOwnerAuth();
  }
  document.getElementById('annInfo').innerHTML = ann
    ? `Pinned Annotation: <code>${esc(ann.release)}</code> &middot; SHA-256: <code>${esc(ann.sha256.slice(0, 20))}...</code>`
    : 'Annotation: none loaded yet.';
  if (!s.studies.length) {
    document.getElementById('studiesTable').innerHTML = '<p class="muted">No studies in session.</p>';
    return;
  }
  let html = '<table><thead><tr><th>Study</th><th>Representation</th><th>Namespace</th><th>Matrix SHA-256</th><th>Metadata</th><th>Actions</th></tr></thead><tbody>';
  for (const st of s.studies) {
    html += `<tr>
      <td><code>${esc(st.study_id)}</code></td>
      <td>${esc(st.representation)}</td>
      <td><code>${esc(st.id_namespace)}</code></td>
      <td><code>${esc((st.matrix_sha256 || '').slice(0, 16))}...</code></td>
      <td>${st.metadata_path ? 'Pinned (' + esc((st.metadata_sha256 || '').slice(0, 10)) + '...)' : 'Missing'}</td>
      <td><button class="outline" onclick="runIntake('${esc(st.study_id)}')">Run Intake</button></td>
    </tr>`;
  }
  html += '</tbody></table>';
  document.getElementById('studiesTable').innerHTML = html;
}

async function runIntake(studyId) {
  try {
    setStatus(`Running M1 intake validation on ${studyId}...`, 'info');
    const res = await api(`/api/sessions/${sessionId}/intake`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ study_id: studyId })
    });
    document.getElementById('intakeCard').style.display = 'block';
    let ih = `<p>Study <code>${esc(res.study_id)}</code>: ${badge(res.state)} (${esc(res.record_count)} assessment records)` +
      (res.refusal_reason ? ` &mdash; <strong>${esc(res.refusal_reason)}</strong>` : '') + '</p>';
    ih += '<table><thead><tr><th>Check ID</th><th>Rule</th><th>Outcome</th><th>Decision Basis</th><th>Limitations</th></tr></thead><tbody>';
    for (const r of (res.records || [])) {
      ih += `<tr><td><code>${esc(r.check_id)}</code></td><td>${esc(r.rule_id)}</td><td>${badge(r.outcome)}</td><td>${esc(r.decision_basis)}</td><td>${esc((r.limitations || []).join('; '))}</td></tr>`;
    }
    ih += '</tbody></table>';
    document.getElementById('intakeSummary').innerHTML = ih;
    setStatus(`Intake completed for ${studyId}: ${res.state}`, 'ok');
  } catch (e) {
    setStatus(e.message, 'err');
  }
}

async function runEngine(mode) {
  if (!sessionId) return setStatus('Load demo or upload studies first.', 'err');
  try {
    setStatus(`Executing BioNexus backend in ${mode} mode...`, 'info');
    const res = await api(`/api/sessions/${sessionId}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        mode,
        space: document.getElementById('runSpace').value,
        data_class: document.getElementById('runDataClass').value,
        offset_c: parseFloat(document.getElementById('runOffset').value || '1.0'),
        owner_authorization: document.getElementById('ownerAuth').value || null
      })
    });
    currentRunId = res.run_id;
    document.getElementById('btnVerifyRun').disabled = false;
    document.getElementById('btnExportZip').disabled = false;
    const htmlBtn = document.getElementById('btnHtmlReport');
    htmlBtn.href = `/api/sessions/${sessionId}/runs/${currentRunId}/report.html`;
    htmlBtn.style.display = 'inline-block';
    document.getElementById('btnDownloadZip').style.display = 'none';
    renderRunResults(res);
    setStatus(`Run ${currentRunId} (${mode}) finished (exit code ${res.exit_code}). Verify PASS: ${res.verification.passed}`, 'ok');
  } catch (e) {
    setStatus('Refused / Error: ' + e.message, 'err');
  }
}

function renderRunResults(res) {
  document.getElementById('resultsCard').style.display = 'block';
  const s = res.summary;
  document.getElementById('kpiRow').innerHTML = [
    ['Uploaded', s.studies_uploaded],
    ['Admitted', s.studies_admitted.length],
    ['Excluded', s.studies_excluded.length],
    ['Planned Groups', s.planned_groups.length],
    ['Integrated Groups', s.groups.length],
    ['Questions', s.questions]
  ].map(([k, v]) => `<div class="kpi"><div class="lbl">${esc(k)}</div><div class="num">${esc(v)}</div></div>`).join('');

  let ah = '<table><thead><tr><th>Study</th><th>Status</th><th>Samples</th><th>Genes</th><th>Notes</th></tr></thead><tbody>';
  for (const sid of Object.keys(res.study_runs).sort()) {
    const r = res.study_runs[sid];
    const notes = (r.records || []).filter(x => x.outcome !== 'pass' && x.outcome !== 'note').map(x => x.decision_basis).slice(0, 2).join('; ');
    ah += `<tr><td><code>${esc(sid)}</code></td><td>${badge(r.status)}</td><td>${esc((r.retained_samples || []).length)}</td><td>${esc(r.canonical_genes)}</td><td>${esc(notes || 'Admitted')}</td></tr>`;
  }
  document.getElementById('admitTable').innerHTML = ah + '</tbody></table>';

  let ph = '<table><thead><tr><th>Pair</th><th>Compatibility State</th><th>Gate</th><th>Evidence &amp; Reasons</th></tr></thead><tbody>';
  for (const p of res.compatibility) {
    const nonPass = (p.records || []).filter(r => r.outcome !== 'pass');
    const summaryText = nonPass.map(r => `${r.check_id} [${r.outcome}]: ${r.decision_basis}`).slice(0, 3).join('; ') || 'All checks passed';
    const detailRows = (p.records || []).filter(r => r.outcome !== 'pass' || (r.limitations || []).length)
      .map(r => `<li><code>${esc(r.check_id)}</code> (${esc(r.outcome)}): ${esc(r.decision_basis)}${(r.limitations || []).length ? ' &mdash; <em>' + esc(r.limitations.join('; ')) + '</em>' : ''}</li>`).join('');
    const detailsHtml = detailRows ? `<details><summary>Inspect scientific findings</summary><ul>${detailRows}</ul></details>` : '';
    ph += `<tr><td><code>${esc(p.pair.join(' | '))}</code></td><td>${badge(p.state)}</td><td>${p.passes_integration_gate ? 'Open' : 'Closed'}</td><td>${esc(summaryText)}${detailsHtml}</td></tr>`;
  }
  document.getElementById('pairTable').innerHTML = ph + '</tbody></table>';

  const integById = Object.fromEntries((res.groups.integrated || []).map(g => [g.group_id, g]));
  let gh = '<table><thead><tr><th>Group</th><th>Studies</th><th>Tissues</th><th>Samples</th><th>Genes</th><th>V-01 Validation</th></tr></thead><tbody>';
  for (const g of (res.groups.groups || [])) {
    const ig = integById[g.group_id];
    const v01Badge = ig
      ? `<span class="badge ${ig.validation_passed ? 'b-ok' : 'b-bad'}">${ig.validation_passed ? 'V-01 PASS' : 'V-01 FAIL'}</span>`
      : 'Assess only';
    gh += `<tr><td><code>${esc(g.group_id)}</code></td><td>${esc(g.studies.join(', '))}</td><td>${esc((g.common_tissues || []).join(', '))}</td><td>${esc(ig ? ig.integrated_samples : g.samples)}</td><td>${esc(ig ? ig.shared_genes : g.shared_genes)}</td><td>${v01Badge}</td></tr>`;
  }
  document.getElementById('groupTable').innerHTML = (res.groups.groups || []).length ? (gh + '</tbody></table>') : '<p class="muted">No compatible integration groups formed.</p>';

  let qh = '<table><thead><tr><th>#</th><th>Scope</th><th>Rule</th><th>Question</th><th>Samples Unlocked</th></tr></thead><tbody>';
  for (const q of (res.questions || []).slice(0, 15)) {
    qh += `<tr><td>${esc(q.rank)}</td><td><code>${esc(q.study)}</code></td><td>${esc(q.rule_id)}</td><td>${esc(q.question)}</td><td>${esc(q.samples_unlocked || 0)}</td></tr>`;
  }
  document.getElementById('questionTable').innerHTML = (res.questions || []).length ? (qh + '</tbody></table>') : '<p class="muted">No open unlock questions.</p>';

  let eh = '<table><thead><tr><th>Level</th><th>Study</th><th>Item</th><th>Rule</th><th>Reason</th></tr></thead><tbody>';
  for (const e of (res.exclusions || []).slice(0, 30)) {
    eh += `<tr><td>${esc(e.level)}</td><td><code>${esc(e.study)}</code></td><td>${esc(e.item)}</td><td>${esc(e.rule_id)}</td><td>${esc(e.reason)}</td></tr>`;
  }
  document.getElementById('exclusionTable').innerHTML = (res.exclusions || []).length ? (eh + '</tbody></table>') : '<p class="muted">No exclusions.</p>';

  document.getElementById('reportPre').textContent = res.report_md || '';
}

async function verifyCurrentRun() {
  if (!sessionId || !currentRunId) return;
  try {
    const res = await api(`/api/sessions/${sessionId}/runs/${currentRunId}/verify`);
    document.getElementById('verifyOutput').textContent =
      `Run verification: ${res.passed ? 'PASS' : 'FAIL'} (${res.outputs_checked} output files checked).`;
    setStatus('Run verification ' + (res.passed ? 'PASSED' : 'FAILED'), res.passed ? 'ok' : 'err');
  } catch (e) { setStatus(e.message, 'err'); }
}

async function exportBundle() {
  if (!sessionId || !currentRunId) return;
  try {
    setStatus('Exporting and verifying ZIP bundle...', 'info');
    const res = await api(`/api/sessions/${sessionId}/runs/${currentRunId}/export`, { method: 'POST', body: '{}' });
    const dl = document.getElementById('btnDownloadZip');
    dl.href = res.download_url;
    dl.style.display = 'inline-block';
    document.getElementById('verifyOutput').textContent =
      `Bundle verified: ${res.bundle_verification.passed ? 'PASS' : 'FAIL'} | SHA-256: ${res.bundle_sha256}`;
    setStatus('Verified export bundle ready to download.', 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

async function verifyUploadedBundle() {
  try {
    const fileEl = document.getElementById('verifyZipFile');
    if (!fileEl.files.length) return setStatus('Select a .zip export bundle first.', 'err');
    const file = fileEl.files[0];
    const buf = await file.arrayBuffer();
    const bytes = new Uint8Array(buf);
    let bin = '';
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    const res = await api('/api/verify-bundle', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filename: file.name, content_base64: btoa(bin) })
    });
    const v = res.verification;
    const cls = v.passed ? 'b-ok' : 'b-bad';
    let html = `<p><span class="badge ${cls}">${v.passed ? 'BUNDLE PASS' : 'BUNDLE FAIL'}</span> ` +
      `<code>${esc(res.filename)}</code> &middot; Checked ${esc(v.members_checked)} members &middot; ` +
      `SHA-256: <code>${esc(res.bundle_sha256)}</code></p>`;
    if (v.problems && v.problems.length) {
      html += '<ul>' + v.problems.map(p => `<li>${esc(p)}</li>`).join('') + '</ul>';
    }
    if (res.run_summary) {
      const s = res.run_summary;
      html += `<p class="muted">Reopened Run Summary: Mode <strong>${esc(s.mode)}</strong> &middot; ` +
        `Space <strong>${esc(s.space)}</strong> &middot; Admitted: ${esc((s.studies_admitted || []).join(', '))} &middot; ` +
        `Excluded: ${esc((s.studies_excluded || []).join(', ') || 'none')} &middot; ` +
        `Integrated groups: ${esc((s.groups || []).length)}</p>`;
    }
    document.getElementById('verifyBundleResult').innerHTML = html;
    setStatus('Bundle verification ' + (v.passed ? 'PASSED' : 'FAILED'), v.passed ? 'ok' : 'err');
  } catch (e) { setStatus(e.message, 'err'); }
}

newSession();
</script>
</body>
</html>
"""


def _make_handler(service: BioNexusWebService):
    class BioNexusHTTPHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # pragma: no cover - quiet server logs
            return

        def _send_bytes(self, status: int, content_type: str, data: bytes,
                        extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, status: int, obj: Any) -> None:
            self._send_bytes(status, "application/json; charset=utf-8", json.dumps(obj).encode("utf-8"))

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length > 50 * 1024 * 1024:
                raise BioNexusWebError("request body too large (50 MiB limit)", 413, "PAYLOAD_TOO_LARGE")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            if not raw.strip():
                return {}
            try:
                doc = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise BioNexusWebError(f"invalid JSON payload: {exc}", 400, "INVALID_JSON") from None
            if not isinstance(doc, dict):
                raise BioNexusWebError("JSON payload must be an object", 400, "INVALID_JSON")
            return doc

        def _handle_error(self, exc: Exception) -> None:
            if isinstance(exc, BioNexusWebError):
                self._send_json(exc.status, {"error": str(exc), "code": exc.code})
            else:
                self._send_json(500, {"error": f"internal error: {exc}", "code": "INTERNAL_ERROR"})

        def do_GET(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            try:
                if path == "/":
                    self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", _HTML_PAGE.encode("utf-8"))
                    return
                if path == "/api/health":
                    self._send_json(HTTPStatus.OK, {"status": "ok", "version": "0.1.0"})
                    return
                parts = [p for p in path.split("/") if p]
                if len(parts) == 3 and parts[:2] == ["api", "sessions"]:
                    self._send_json(HTTPStatus.OK, service.get_session(parts[2]))
                    return
                if len(parts) == 6 and parts[:2] == ["api", "sessions"] and parts[3] == "runs":
                    sid, rid, action = parts[2], parts[4], parts[5]
                    if action == "verify":
                        self._send_json(HTTPStatus.OK, service.verify_run_api(sid, rid))
                        return
                    if action == "report.html":
                        html_text = service.render_html_api(sid, rid)
                        self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html_text.encode("utf-8"))
                        return
                    if action == "bundle.zip":
                        fname, zbytes = service.read_bundle_bytes(sid, rid)
                        self._send_bytes(
                            HTTPStatus.OK,
                            "application/zip",
                            zbytes,
                            {"Content-Disposition": f'attachment; filename="{fname}"'},
                        )
                        return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"not found: {path}", "code": "NOT_FOUND"})
            except Exception as exc:
                self._handle_error(exc)

        def do_POST(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            try:
                if path == "/api/sessions":
                    _ = self._read_json()
                    self._send_json(HTTPStatus.CREATED, service.create_session())
                    return
                if path == "/api/verify-bundle":
                    payload = self._read_json()
                    self._send_json(HTTPStatus.OK, service.verify_uploaded_bundle(payload))
                    return
                parts = [p for p in path.split("/") if p]
                if len(parts) == 4 and parts[:2] == ["api", "sessions"]:
                    sid, action = parts[2], parts[3]
                    payload = self._read_json()
                    if action == "load-demo":
                        self._send_json(HTTPStatus.OK, service.load_demo(sid))
                        return
                    if action == "upload":
                        self._send_json(HTTPStatus.CREATED, service.upload_file(sid, payload))
                        return
                    if action == "studies":
                        self._send_json(HTTPStatus.OK, service.update_study(sid, payload))
                        return
                    if action == "intake":
                        self._send_json(HTTPStatus.OK, service.run_study_intake(sid, payload))
                        return
                    if action == "run":
                        self._send_json(HTTPStatus.OK, service.run_engine(sid, payload))
                        return
                if (
                    len(parts) == 6
                    and parts[:2] == ["api", "sessions"]
                    and parts[3] == "runs"
                    and parts[5] == "export"
                ):
                    _ = self._read_json()
                    self._send_json(HTTPStatus.OK, service.export_bundle_api(parts[2], parts[4]))
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"not found: {path}", "code": "NOT_FOUND"})
            except Exception as exc:
                self._handle_error(exc)

    return BioNexusHTTPHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 0,
    workspace_dir: Path | None = None,
) -> ThreadingHTTPServer:
    """Create a bound ``ThreadingHTTPServer`` serving the BioNexus V1 UI and API."""
    root = Path(workspace_dir) if workspace_dir is not None else Path(tempfile.mkdtemp(prefix="bionexus_ui_"))
    service = BioNexusWebService(root)
    return ThreadingHTTPServer((host, port), _make_handler(service))


def serve(
    host: str = "127.0.0.1",
    port: int = 8765,
    workspace_dir: Path | None = None,
    open_browser: bool = True,
) -> None:
    """Start the local BioNexus V1 Web UI until interrupted."""
    server = create_server(host=host, port=port, workspace_dir=workspace_dir)
    actual_host, actual_port = server.server_address[:2]
    url = f"http://{actual_host}:{actual_port}/"
    print(f"BioNexus V1 Web UI running at {url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
