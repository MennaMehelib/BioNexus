"""BioNexus V1 local Web UI and JSON API built strictly on Python stdlib + BioNexus backend.

No external web framework is required. Every scientific step (intake, compatibility
assessment, gated integration, run verification, HTML reporting, and ZIP export) delegates
directly to the canonical BioNexus backend modules and preserves all safety gates.
"""

from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import json
import math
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

import numpy as np

from .cli import run_intake
from .engine.discovery import (
    DEFAULT_USER_PURPOSE_ID,
    DEFAULT_USER_PURPOSE_LABEL,
    DEFAULT_USER_PURPOSE_SCOPE,
    DiscoveryError,
    ReferenceVerificationError,
    build_additional_info_requests,
    detect_cross_study_triggers,
    build_j02_claims_from_discovery,
    discover_study_evidence,
    ensure_default_human_reference,
    inspect_uploaded_study,
    list_pinned_references,
    resolve_pinned_reference,
)
from .engine.export import ExportError, export_bundle, render_html, verify_bundle
from .engine.parse import ParseError, read_matrix
from .engine.project import (
    EXIT_NO_GROUP,
    EXIT_OK,
    ProjectError,
    UnauthorizedRealData,
    is_reserved_dataset_identifier,
    run_project,
    verify_run,
)
from .engine.run_presentation import describe_run, outcome_heading, read_matrix_validation
from .engine.synthetic import build_fixture, claims_to_json
from .engine.xlsx_export import export_xlsx, has_legacy_relationship_content_type, verify_xlsx
from .orientation import detect_orientation
from .provenance import sha256_file
from .rules import RuleRegistry
from .web_ui import HTML_APP

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

_RULE_PURPOSES: dict[str, str] = {
    "T-01": "Count proportions over study-own universe into CPM (R1, R2, R3; R2 never rounded).",
    "T-02": "Rescale length-normalized RPKM/FPKM into TPM proportions on study-own universe.",
    "T-03": "Shared group log transformation log2(x + c) applied at integration (default c = 1.0).",
    "T-04": "Invert documented log-scale values back to linear scale with strict c = 0 positivity.",
    "T-05": "Gene-length bridge between count-derived and length-normalized spaces (deferred M3).",
    "T-06": "Pool raw and fractional counts in integer count space via rounding (permanently rejected).",
    "T-07": "Refuse distortion: raw count reconstruction, rounding, zero-fill, imputation, log negatives.",
    "B-01": "Descriptive batch diagnostics (PCA, RLE, study/condition ANOVA R2) with no cut-offs.",
    "B-02": "Six-condition structural eligibility check before any experimental batch correction.",
    "B-03": "ComBat-seq negative-binomial interface for SP-C counts (contract-only in V1; no R/SciPy).",
    "B-04": "Parametric empirical Bayes ComBat in matched log space (disabled by default in V1).",
    "B-05": "Preserve uncorrected primary matrix and verify structural invariants of any candidate.",
    "B-06": "Arbitrary strong/weak batch-effect thresholds (permanently rejected).",
    "N-01": "Map versionless Ensembl identifiers strictly against a pinned annotation release.",
    "N-02": "Map gene symbols/Entrez IDs cleanly; exclude and log ambiguous one-to-many collisions.",
    "N-03": "Handle many-to-one gene mapping via exact summation or fail closed.",
    "R-03": "Constant-sum linear normalization check (deferred in V1 per M2 deadline).",
    "R-04": "Log-scale base and offset verification with min-value supporting evidence.",
}


def _read_metadata_preview_table(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    if not path.is_file():
        return [], []
    name_low = path.name.lower()
    if name_low.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
            text = handle.read()
    else:
        text = path.read_text(encoding="utf-8-sig")
    first_line = text.splitlines()[0] if text.splitlines() else ""
    delim = "\t" if "\t" in first_line or not name_low.endswith(".csv") else ","
    import io
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delim)
    cols = list(reader.fieldnames or [])
    rows = [dict(r) for r in reader]
    return cols, rows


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

    def __init__(
        self,
        workspace_dir: Path,
        *,
        default_reference_fetcher: Any = None,
        auto_reference_allow_network: bool = True,
        reference_search_dirs: list[Path] | None = None,
        include_default_reference_dirs: bool = True,
    ) -> None:
        self.workspace_dir = Path(workspace_dir).resolve()
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._default_reference_fetcher = default_reference_fetcher
        self._auto_reference_allow_network = auto_reference_allow_network
        self._reference_search_dirs = [Path(p) for p in reference_search_dirs] if reference_search_dirs else None
        self._include_default_reference_dirs = include_default_reference_dirs

    def _default_purpose_payload(self) -> dict[str, Any]:
        return {
            "id": DEFAULT_USER_PURPOSE_ID,
            "label": DEFAULT_USER_PURPOSE_LABEL,
            "scope_note": DEFAULT_USER_PURPOSE_SCOPE,
            "user_confirmation_required": False,
            "does_not_authorize": ["differential_expression", "prediction", "meta_analysis"],
        }

    def _annotation_from_ref(self, ref: dict[str, Any], *, origin: str) -> dict[str, Any]:
        return {
            "path": ref["path"],
            "release": ref["release"],
            "sha256": ref["sha256"],
            "expected_sha256": ref.get("expected_sha256"),
            "gene_id_column": ref["gene_id_column"],
            "symbol_column": ref["symbol_column"],
            **({"entrez_column": ref["entrez_column"]} if ref.get("entrez_column") else {}),
            "origin": origin,
            "reference_id": ref["reference_id"],
            "label": ref["label"],
            "assembly": ref.get("assembly") or ref["release"],
            "annotation_version": ref.get("annotation_version") or ref["release"],
            "verification_status": ref.get("verification_status") or ref.get("status") or "verified_sha256",
            "source_mode": ref.get("source_mode"),
            "source_url": ref.get("source_url"),
        }

    def _resolve_default_annotation(self) -> tuple[dict[str, Any] | None, str | None]:
        try:
            ref = ensure_default_human_reference(
                cache_dir=self.workspace_dir / "_verified_references",
                extra_dirs=self._reference_search_dirs,
                include_default_dirs=self._include_default_reference_dirs,
                allow_network=self._auto_reference_allow_network,
                fetcher=self._default_reference_fetcher,
            )
            return self._annotation_from_ref(ref, origin="verified_default_reference"), None
        except ReferenceVerificationError as exc:
            return None, str(exc)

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
        path = self._state_path(sdir)
        if path.is_file():
            previous = self._load_state(sdir)
            revision = previous.get("representation_revision", 0)
            if self._assessment_inputs(previous) != self._assessment_inputs(state):
                state["representation_revision"] = max(state.get("representation_revision", 0), revision + 1)
        path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    @staticmethod
    def _assessment_inputs(state: dict[str, Any]) -> tuple:
        presentation_fields = {"display_name", "inspection", "sample_matching_summary"}
        studies = {
            sid: {key: value for key, value in study.items() if key not in presentation_fields}
            for sid, study in state["studies"].items()
        }
        return state.get("annotation"), studies

    def create_session(self) -> dict[str, Any]:
        sid = f"s_{uuid.uuid4().hex[:12]}"
        sdir = self.workspace_dir / sid
        (sdir / "inputs").mkdir(parents=True, exist_ok=True)
        (sdir / "intake").mkdir(parents=True, exist_ok=True)
        (sdir / "runs").mkdir(parents=True, exist_ok=True)
        default_ann, default_err = self._resolve_default_annotation()
        state = {
            "session_id": sid,
            "annotation": default_ann,
            "default_reference_error": default_err,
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
            return self.get_session_unlocked(state)

    def load_demo(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            demo_dir = sdir / "demo_inputs"
            if demo_dir.exists() and any(demo_dir.iterdir()):
                demo_dir = sdir / f"demo_inputs_{uuid.uuid4().hex[:6]}"
            demo = build_v1_demo_workspace(demo_dir)
            state["annotation"] = demo["annotation"]
            state["default_reference_error"] = None
            for st in demo["studies"]:
                matrix = read_matrix(Path(st["matrix_path"]))
                st["sample_matching_summary"] = self._compute_sample_matching_summary(
                    st, {"sample_ids": matrix.sample_ids}
                )
                state["studies"][st["study_id"]] = st
            self._save_state(sdir, state)
            return self.get_session_unlocked(state)

    def get_session_unlocked(self, state: dict[str, Any]) -> dict[str, Any]:
        studies = list(state["studies"].values())
        return {
            "session_id": state["session_id"],
            "annotation": state["annotation"],
            "default_reference_error": state.get("default_reference_error"),
            "default_purpose": self._default_purpose_payload(),
            "studies": studies,
            "additional_info_requests": build_additional_info_requests(studies),
            "intake_runs": state["intake_runs"],
            "input_revision": state.get("representation_revision", 0),
            "has_previous_runs": bool(state["engine_runs"]),
            "engine_runs": [r for r in state["engine_runs"]
                            if r.get("representation_revision", 0) == state.get("representation_revision", 0)],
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
                ann_obj: dict[str, Any] = {
                    "path": str(dest),
                    "release": str(payload.get("release") or "custom-annotation"),
                    "sha256": digest,
                    "gene_id_column": str(payload.get("gene_id_column") or "gene_id"),
                    "symbol_column": str(payload.get("symbol_column") or "gene_name"),
                    "origin": "user_upload",
                }
                if payload.get("entrez_column"):
                    ann_obj["entrez_column"] = str(payload["entrez_column"])
                state["annotation"] = ann_obj
                state["default_reference_error"] = None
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
                "display_name": str(payload.get("display_name") or study_id).strip() or study_id,
                "origin": "user_upload",
                "matrix_path": None,
                "matrix_filename": None,
                "matrix_sha256": None,
                "metadata_path": None,
                "metadata_filename": None,
                "metadata_sha256": None,
                "decisions_path": None,
                "decisions_sha256": None,
                "claims_path": None,
                "claims_sha256": None,
                "sample_column": "sample_id",
                "tissue_column": "tissue",
                "condition_column": "condition",
                "representation": str(payload.get("representation") or "unknown"),
                "representation_citation": payload.get("representation_citation") or (
                    "User upload declaration" if payload.get("representation") else None
                ),
                "representation_verification_layer": payload.get("representation_verification_layer") or (
                    "user_confirmed" if payload.get("representation") else "unavailable"
                ),
                "id_namespace": str(payload.get("id_namespace") or "ensembl_gene"),
                "quantifier_family": payload.get("quantifier_family") or None,
                "universe_citation": payload.get("universe_citation") or None,
                "read_assignment": str(payload.get("read_assignment") or "unknown"),
                "read_assignment_citation": payload.get("read_assignment_citation") or None,
                "j02_claims": {},
            }
            if role == "matrix":
                st["matrix_path"] = str(dest)
                st["matrix_filename"] = filename
                st["matrix_sha256"] = digest
            elif role == "metadata":
                st["metadata_path"] = str(dest)
                st["metadata_filename"] = filename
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
                        "universe_citation", "read_assignment", "read_assignment_citation",
                        "biological_model_type", "cell_line_or_model", "estimand_class",
                        "representation_verification_layer", "matrix_provenance_status",
                        "effective_length_class"):
                if payload.get(key) is not None and payload.get(key) != "":
                    st[key] = payload[key]
            if "filtered_tpm_universe" in payload and isinstance(payload["filtered_tpm_universe"], bool):
                st["filtered_tpm_universe"] = payload["filtered_tpm_universe"]

            if role in {"matrix", "metadata"}:
                try:
                    insp = inspect_uploaded_study(
                        matrix_path=Path(st["matrix_path"]) if st.get("matrix_path") else None,
                        metadata_path=Path(st["metadata_path"]) if st.get("metadata_path") else None,
                        study_id=study_id,
                    )
                    st["inspection"] = insp
                    mat_i = insp.get("matrix") or {}
                    meta_i = insp.get("metadata") or {}
                    if not payload.get("id_namespace") and (mat_i.get("namespace") or {}).get("suggested") in {
                        "ensembl_gene", "symbol", "entrez_gene"
                    }:
                        st["id_namespace"] = mat_i["namespace"]["suggested"]
                    if role == "matrix" and not payload.get("representation"):
                        # Never guess expression scale from numeric patterns or filenames:
                        # mark unknown/unavailable until authoritative source verification succeeds.
                        st["representation"] = "unknown"
                        st["representation_verification_layer"] = (
                            payload.get("representation_verification_layer") or "unavailable"
                        )
                        if not payload.get("representation_citation"):
                            st["representation_citation"] = None
                    if mat_i.get("matrix_provenance_status"):
                        st["matrix_provenance_status"] = mat_i["matrix_provenance_status"]
                    if role == "metadata":
                        if not payload.get("sample_column") and meta_i.get("suggested_sample_column"):
                            st["sample_column"] = meta_i["suggested_sample_column"]
                        if not payload.get("tissue_column") and meta_i.get("suggested_tissue_column"):
                            st["tissue_column"] = meta_i["suggested_tissue_column"]
                        if not payload.get("condition_column") and meta_i.get("suggested_condition_column"):
                            st["condition_column"] = meta_i["suggested_condition_column"]
                    if not st.get("biological_model_type") and meta_i.get("biological_model_hint"):
                        st["biological_model_type"] = meta_i["biological_model_hint"]
                    if not st.get("cell_line_or_model") and meta_i.get("cell_line_hint"):
                        st["cell_line_or_model"] = meta_i["cell_line_hint"]
                    st["sample_matching_summary"] = self._compute_sample_matching_summary(st, mat_i)
                except (OSError, ValueError):
                    pass

            if role == "matrix":
                st.pop("representation_review", None)
                st.pop("representation_review_claims", None)
                st.pop("representation_resolution", None)
                for key in ("scale_contradicted", "scale_contradiction_detail"):
                    (st.get("policy_triggers") or {}).pop(key, None)
                (st.get("j02_claims") or {}).pop("gene_level_value_calculation_normalization", None)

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
                "inspection": st.get("inspection"),
            }

    def select_pinned_reference(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        ref_id = str(payload.get("reference_id") or "").strip()
        if not ref_id:
            raise BioNexusWebError("reference_id is required", 400, "INVALID_REFERENCE_ID")
        extra = [*(self._reference_search_dirs or []), self.workspace_dir / "_verified_references"]
        try:
            ref = resolve_pinned_reference(
                ref_id,
                extra_dirs=extra,
                include_default_dirs=self._include_default_reference_dirs,
            )
        except ReferenceVerificationError as exc:
            raise BioNexusWebError(str(exc), 409, "REFERENCE_VERIFICATION_FAILED") from None
        except KeyError as exc:
            raise BioNexusWebError(str(exc), 404, "REFERENCE_NOT_FOUND") from None
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            state["annotation"] = self._annotation_from_ref(ref, origin="pinned_reference")
            state["default_reference_error"] = None
            self._save_state(sdir, state)
            return {"annotation": state["annotation"]}

    def discover_session_evidence(self, session_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        allow_network = bool(payload.get("allow_network", True))
        fetch_read_spec = bool(payload.get("fetch_read_spec", True))
        selected_ids = payload.get("study_ids")
        extra_local = [Path(p) for p in (payload.get("local_search_dirs") or [])]
        repo_raw = Path(__file__).resolve().parents[2] / "data" / "real_validation" / "raw"
        local_dirs = [*extra_local, *([repo_raw] if repo_raw.is_dir() else [])]

        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            cache_dir = sdir / "discovery_cache"
            targets = list(state["studies"].values())
            if selected_ids:
                want = set(selected_ids)
                targets = [s for s in targets if s["study_id"] in want]
            if not targets:
                raise BioNexusWebError("no studies uploaded to discover", 400, "NO_STUDIES")

            details: dict[str, Any] = {}
            scale_changed = False
            for st in targets:
                sid = st["study_id"]
                if not st.get("matrix_path"):
                    continue
                try:
                    disc = discover_study_evidence(
                        study_id=sid,
                        matrix_path=Path(st["matrix_path"]),
                        matrix_sha256=st.get("matrix_sha256"),
                        metadata_path=Path(st["metadata_path"]) if st.get("metadata_path") else None,
                        gse=payload.get("gse") or st.get("gse"),
                        bioproject=payload.get("bioproject") or st.get("bioproject"),
                        declared_representation=None if st.get("representation") == "unknown" else st.get("representation"),
                        representation_verification_layer=st.get("representation_verification_layer") or "unavailable",
                        cache_dir=cache_dir,
                        local_search_dirs=local_dirs,
                        allow_network=allow_network,
                        fetch_read_spec=fetch_read_spec,
                        user_adjudications=st.get("user_adjudications"),
                    )
                except DiscoveryError as exc:
                    raise BioNexusWebError(str(exc), 403, "FORBIDDEN_ACCESSION") from None

                geo = disc.get("geo_sra") or {}
                scale = geo.get("verified_matrix_scale") or {}
                declared = st.get("representation") or "unknown"
                detected = scale.get("representation")
                verified = (
                    scale.get("verified") is True
                    and scale.get("verification_layer") == "source_verified"
                    and bool(st.get("matrix_sha256"))
                    and scale.get("sha256") == st.get("matrix_sha256")
                    and detected not in (None, "", "unknown")
                    and not scale.get("conflicting_representations")
                )
                previous_review = st.get("representation_review")
                old_policy = st.get("policy_triggers") or {}
                previous_conflict = bool(old_policy.get("scale_contradicted"))
                previous_conflict_detail = old_policy.get("scale_contradiction_detail")
                st.pop("representation_review_claims", None)
                for key in ("scale_contradicted", "scale_contradiction_detail"):
                    (st.get("policy_triggers") or {}).pop(key, None)
                if verified and declared not in ("unknown", detected):
                    source_url = scale.get("source_url")
                    matched_file = scale.get("filename") or st.get("matrix_filename") or "uploaded matrix"
                    review = {
                        "status": "mismatch",
                        "declared": declared,
                        "detected": detected,
                        "source": source_url,
                        "source_name": "NCBI GEO rnaseq_counts" if source_url else (scale.get("source") or "Authoritative repository"),
                        "source_url": source_url,
                        "matched_filename": matched_file,
                        "evidence_statement": (
                            f"Uploaded file SHA-256 matches authoritative source file '{matched_file}', "
                            f"which is documented as {detected}."
                        ),
                        "verification_status": scale.get("verification_layer") or "source_verified",
                        "sha256": scale["sha256"],
                    }
                    prior = st.get("representation_review") or {}
                    if all(prior.get(k) == v for k, v in review.items() if k != "status") and prior.get("status") == "kept":
                        review["status"] = "kept"
                    st["representation_review"] = review
                    disc["policy_triggers"]["scale_contradicted"] = True
                    revised = build_j02_claims_from_discovery(
                        disc["inspection"], geo, declared_representation=detected,
                        user_adjudications=st.get("user_adjudications"),
                    )
                    st["representation_review_claims"] = {
                        key: revised["j02_claims"][key]
                        for key in ("gene_level_value_calculation_normalization", "quantification_approach")
                        if key in revised["j02_claims"]
                    }
                elif not verified:
                    st["representation_review"] = {
                        "status": "uncertain", "declared": declared,
                        "reason": scale.get("reason") or "No authoritative source verified the uploaded file.",
                    }
                    if scale.get("conflicting_representations") or previous_conflict:
                        disc["policy_triggers"]["scale_contradicted"] = True
                        disc["policy_triggers"]["scale_contradiction_detail"] = (
                            scale.get("reason") if scale.get("conflicting_representations")
                            else previous_conflict_detail or "A previous representation contradiction is unresolved."
                        )
                else:
                    st.pop("representation_review", None)

                merged_claims = dict(st.get("j02_claims") or {})
                merged_claims.update(disc["j02_claims"])
                st["j02_claims"] = merged_claims
                st["inspection"] = disc["inspection"]
                st["discovery_provenance"] = disc["discovery_provenance"]
                st["policy_triggers"] = {**(st.get("policy_triggers") or {}), **disc["policy_triggers"]}
                if disc.get("gse"):
                    st["gse"] = disc["gse"]
                if disc.get("bioproject"):
                    st["bioproject"] = disc["bioproject"]
                if disc.get("matrix_provenance_status"):
                    st["matrix_provenance_status"] = disc["matrix_provenance_status"]
                if disc.get("estimand_class") and not st.get("estimand_class"):
                    st["estimand_class"] = disc["estimand_class"]
                if disc.get("biological_model_type") and not st.get("biological_model_type"):
                    st["biological_model_type"] = disc["biological_model_type"]
                if disc.get("cell_line_or_model") and not st.get("cell_line_or_model"):
                    st["cell_line_or_model"] = disc["cell_line_or_model"]
                if (
                    verified and declared in ("unknown", detected)
                ):
                    st["representation"] = detected
                    st["representation_verification_layer"] = "source_verified"
                    if disc.get("representation_citation"):
                        st["representation_citation"] = disc["representation_citation"]
                elif st.get("representation") in {None, "", "unknown"}:
                    st["representation"] = "unknown"
                    st["representation_verification_layer"] = "unavailable"
                conflict = bool((st.get("policy_triggers") or {}).get("scale_contradicted"))
                scale_changed |= (
                    st.get("representation") != declared or conflict != previous_conflict
                    or (conflict and st.get("representation_review") != previous_review)
                )
                details[sid] = disc["discovery_provenance"]

            all_studies = list(state["studies"].values())
            cross_trigs = detect_cross_study_triggers(all_studies)
            for st in all_studies:
                st["policy_triggers"] = cross_trigs.get(st["study_id"], st.get("policy_triggers") or {})

            if scale_changed:
                state["representation_revision"] = state.get("representation_revision", 0) + 1
            add_info = build_additional_info_requests(all_studies)
            self._save_state(sdir, state)
            return {
                "studies": all_studies,
                "discovery_details": details,
                "default_purpose": self._default_purpose_payload(),
                "additional_info_requests": add_info,
            }

    def resolve_representation(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        study_id = _validate_id(str(payload.get("study_id") or ""), "study_id")
        action = payload.get("action")
        if action not in ("confirm", "keep"):
            raise BioNexusWebError("Choose confirm or keep for the representation review.")
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            st = state["studies"].get(study_id) or {}
            review = st.get("representation_review") or {}
            if (
                review.get("status") not in ("mismatch", "kept")
                or review.get("declared") != st.get("representation")
                or review.get("sha256") != st.get("matrix_sha256")
                or any(payload.get(key) != review.get(key) for key in ("declared", "detected", "sha256"))
                or not (st.get("representation_review_claims") or {}).get("gene_level_value_calculation_normalization")
                or sha256_file(Path(st["matrix_path"])) != review["sha256"]
            ):
                raise BioNexusWebError("Representation evidence is unavailable or changed. Review the file again.", 409)
            if action == "keep":
                review["status"] = "kept"
            else:
                st["representation_resolution"] = {
                    **review, "status": "confirmed", "original_citation": st.get("representation_citation"),
                    "updated_claims": list(st["representation_review_claims"]),
                }
                st["representation"] = review["detected"]
                st["representation_citation"] = review["source"] or "NCBI GEO rnaseq_counts verified SHA-256"
                st["representation_verification_layer"] = "source_verified"
                st["estimand_class"] = {"counts": "E1", "estimated_counts": "E2"}.get(review["detected"])
                st.setdefault("j02_claims", {}).update(st.pop("representation_review_claims"))
                st.pop("representation_review")
                for key in ("scale_contradicted", "scale_contradiction_detail"):
                    (st.get("policy_triggers") or {}).pop(key, None)
                st.setdefault("discovery_provenance", {}).update(
                    expression_scale_status=review["detected"], expression_scale_verification="source_verified",
                    representation_resolution=st["representation_resolution"],
                )
                state["representation_revision"] = state.get("representation_revision", 0) + 1
            self._save_state(sdir, state)
            return self.get_session_unlocked(state)

    def submit_additional_info(self, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        answers = payload.get("answers")
        if not isinstance(answers, list):
            raise BioNexusWebError("answers must be a list", 400, "INVALID_ANSWERS")
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            for ans in answers:
                if not isinstance(ans, dict):
                    continue
                target_sid = str(ans.get("study_id") or "").strip()
                field = str(ans.get("field") or "").strip()
                val = ans.get("value")
                rationale = str(ans.get("rationale") or "").strip()
                skipped = bool(ans.get("skipped", False))
                targets = (
                    list(state["studies"].values())
                    if target_sid == "ALL"
                    else ([state["studies"][target_sid]] if target_sid in state["studies"] else [])
                )
                for st in targets:
                    adj = st.setdefault("user_adjudications", {})
                    if skipped:
                        adj[f"{field}_skipped"] = True
                        continue
                    if field == "representation" and isinstance(val, str) and val.strip():
                        if (st.get("representation_review") and (st.get("policy_triggers") or {}).get("scale_contradicted")):
                            raise BioNexusWebError("Resolve the detected representation with the representation review first.", 409)
                        rep_val = val.strip()
                        st["representation"] = rep_val
                        st["representation_verification_layer"] = "user_confirmed"
                        st["representation_citation"] = rationale or f"User confirmed expression representation: {rep_val}"
                        if rep_val == "counts":
                            st["estimand_class"] = "E1"
                        elif rep_val == "estimated_counts":
                            st["estimand_class"] = "E2"
                        claims = st.setdefault("j02_claims", {})
                        claims["gene_level_value_calculation_normalization"] = {
                            "value": rep_val,
                            "citation": st["representation_citation"],
                            "source_scope": "study",
                            "source_level": "user_confirmation",
                            "evidence_quality": "user_confirmed",
                            "complete": True,
                        }
                    elif field == "filtered_tpm_universe":
                        st["filtered_tpm_universe"] = str(val).lower() == "true"
                        adj["filtered_tpm_reviewed"] = True
                    elif field == "biological_model_type" and isinstance(val, str) and val.strip():
                        st["biological_model_type"] = val.strip()
                        if ans.get("cell_line_or_model"):
                            st["cell_line_or_model"] = str(ans["cell_line_or_model"]).strip()
                    elif field == "layout_length_decision" and isinstance(val, str) and val.strip():
                        dec = val.strip()
                        adj["layout_length_decision"] = dec
                        adj["layout_length_rationale"] = rationale or f"User purpose adjudication: {dec}"
                        trigs = st.setdefault("policy_triggers", {})
                        if dec in {"accept_with_limitations", "bounded_does_not_limit_purpose"}:
                            trigs.pop("layout_length_trigger", None)
                            trigs.pop("layout_length_reason", None)
                            limits_p = dec == "accept_with_limitations"
                            claims = st.setdefault("j02_claims", {})
                            for cname in ("library_layout", "read_length"):
                                if cname in claims and isinstance(claims[cname], dict):
                                    claims[cname]["impact"] = "BOUNDED"
                                    claims[cname]["bounded_limits_purpose"] = limits_p
                                    claims[cname]["purpose_adjudication_basis"] = adj["layout_length_rationale"]
                                    claims[cname]["purpose_adjudication_evidence"] = ["user_additional_info_adjudication"]
                        else:
                            trigs["layout_length_trigger"] = "need_decision"

            all_studies = list(state["studies"].values())
            cross_trigs = detect_cross_study_triggers(all_studies)
            for st in all_studies:
                st["policy_triggers"] = cross_trigs.get(st["study_id"], st.get("policy_triggers") or {})

            remaining = build_additional_info_requests(all_studies)
            self._save_state(sdir, state)
            return {"studies": all_studies, "additional_info_requests": remaining}

    def _compute_sample_matching_summary(
        self, st: dict[str, Any], mat_info: dict[str, Any] | None = None
    ) -> dict[str, Any] | None:
        """Compute non-destructive matrix-vs-metadata sample matching counts for a Study Card."""
        meta_path_s = st.get("metadata_path")
        if not meta_path_s:
            return None
        mpath = Path(meta_path_s)
        if not mpath.is_file():
            return None
        sample_col = st.get("sample_column") or "sample_id"
        try:
            cols, rows = _read_metadata_preview_table(mpath)
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            return {"error": f"could not read metadata: {exc}"}
        raw_ids = [str(r.get(sample_col, "")).strip() for r in rows] if sample_col in cols else []
        blank_count = sum(1 for v in raw_ids if not v)
        seen: set[str] = set()
        dups: set[str] = set()
        for v in raw_ids:
            if not v:
                continue
            if v in seen:
                dups.add(v)
            seen.add(v)
        inspection = mat_info or (st.get("inspection") or {}).get("matrix") or {}
        mat_ids = list(inspection.get("sample_ids") or [])
        if not mat_ids and st.get("matrix_path"):
            try:
                mat_ids = list(read_matrix(Path(st["matrix_path"])).sample_ids)
            except (OSError, ParseError):
                pass
        mat_set = set(mat_ids)
        return {
            "sample_column": sample_col,
            "metadata_rows": len(rows),
            "matrix_total": len(mat_ids),
            "matched_count": len(mat_set & seen),
            "missing_count": len(mat_set - seen) if mat_ids else 0,
            "extra_metadata_count": len(seen - mat_set) if mat_ids else 0,
            "duplicate_count": len(dups),
            "blank_count": blank_count,
            "invalid_count": len(dups) + blank_count + (len(seen - mat_set) if mat_ids else 0),
        }

    def create_study(self, session_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            raw_sid = str(payload.get("study_id") or "").strip()
            if raw_sid:
                if any(c in raw_sid for c in ":/\\|"):
                    raise BioNexusWebError("study_id must be non-empty without : / \\ |", 400, "INVALID_STUDY_ID")
                study_id = raw_sid
            else:
                idx = len(state["studies"]) + 1
                while f"Study_{idx}" in state["studies"]:
                    idx += 1
                study_id = f"Study_{idx}"
            if study_id in state["studies"]:
                raise BioNexusWebError(f"study already exists: {study_id}", 409, "DUPLICATE_STUDY_ID")
            display_name = str(payload.get("display_name") or study_id).strip() or study_id
            st = {
                "study_id": study_id,
                "display_name": display_name,
                "origin": "user_upload",
                "matrix_path": None,
                "matrix_filename": None,
                "matrix_sha256": None,
                "metadata_path": None,
                "metadata_filename": None,
                "metadata_sha256": None,
                "decisions_path": None,
                "decisions_sha256": None,
                "claims_path": None,
                "claims_sha256": None,
                "sample_column": "sample_id",
                "tissue_column": "tissue",
                "condition_column": "condition",
                "representation": str(payload.get("representation") or "unknown"),
                "representation_citation": None,
                "representation_verification_layer": "user_confirmed" if payload.get("representation") else "unavailable",
                "id_namespace": str(payload.get("id_namespace") or "ensembl_gene"),
                "quantifier_family": payload.get("quantifier_family") or None,
                "universe_citation": None,
                "read_assignment": "unknown",
                "read_assignment_citation": None,
                "j02_claims": {},
            }
            state["studies"][study_id] = st
            self._save_state(sdir, state)
            return {"study": st, "session": self.get_session_unlocked(state)}

    def remove_study(self, session_id: str, study_id: str) -> dict[str, Any]:
        sid_clean = str(study_id or "").strip()
        if not sid_clean:
            raise BioNexusWebError("study_id is required", 400, "INVALID_STUDY_ID")
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            if sid_clean not in state["studies"]:
                raise BioNexusWebError(f"study not found: {sid_clean}", 404, "STUDY_NOT_FOUND")
            # Remove card reference only; keep immutable uploaded files on disk for provenance.
            state["studies"].pop(sid_clean)
            all_studies = list(state["studies"].values())
            cross_trigs = detect_cross_study_triggers(all_studies)
            for st in all_studies:
                st["policy_triggers"] = cross_trigs.get(st["study_id"], st.get("policy_triggers") or {})
            state["representation_revision"] = state.get("representation_revision", 0) + 1
            self._save_state(sdir, state)
            return self.get_session_unlocked(state)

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
            previous_representation = st.get("representation")
            new_sid = str(payload.get("new_study_id") or "").strip()
            renamed = False
            if new_sid and new_sid != study_id:
                if any(c in new_sid for c in ":/\\|"):
                    raise BioNexusWebError("new_study_id must not contain : / \\ |", 400, "INVALID_STUDY_ID")
                if new_sid in state["studies"]:
                    raise BioNexusWebError(f"study already exists: {new_sid}", 409, "DUPLICATE_STUDY_ID")
                renamed = True
            for key in (
                "display_name",
                "gse",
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
                    st[key] = val if (val not in {"", None} or key in {"quantifier_family", "universe_citation", "read_assignment_citation", "gse"}) else st.get(key)
            if (payload.get("representation") and payload["representation"] != previous_representation
                    and payload["representation"] != "unknown"):
                st["representation_verification_layer"] = "user_confirmed"
                if not payload.get("representation_citation") and not st.get("representation_citation"):
                    st["representation_citation"] = f"User upload declaration ({payload['representation']})"
            elif payload.get("representation") == "unknown" and previous_representation != "unknown":
                st["representation_verification_layer"] = "unavailable"
                if not payload.get("representation_citation"):
                    st["representation_citation"] = None
            if "sample_column" in payload or "metadata_path" in st:
                sm = self._compute_sample_matching_summary(st)
                if sm is not None:
                    st["sample_matching_summary"] = sm
            if renamed:
                ordered: dict[str, Any] = {}
                st["study_id"] = new_sid
                if not payload.get("display_name") and st.get("display_name") == study_id:
                    st["display_name"] = new_sid
                for k, v in state["studies"].items():
                    ordered[new_sid if k == study_id else k] = st if k == study_id else v
                state["studies"] = ordered
                all_studies = list(state["studies"].values())
                cross_trigs = detect_cross_study_triggers(all_studies)
                for s_item in all_studies:
                    s_item["policy_triggers"] = cross_trigs.get(s_item["study_id"], s_item.get("policy_triggers") or {})
                state["representation_revision"] = state.get("representation_revision", 0) + 1
            else:
                state["studies"][study_id] = st
            remove_role = payload.get("remove_role")
            if remove_role:
                if remove_role not in ("matrix", "metadata"):
                    raise BioNexusWebError("Choose an expression matrix or metadata file to detach.")
                for suffix in ("path", "sha256", "filename"):
                    st[f"{remove_role}_{suffix}"] = None
                st.pop("inspection", None)
                st.pop("sample_matching_summary", None)
                st["origin"] = "user_upload"
                if remove_role == "matrix":
                    for key in ("representation_review", "representation_review_claims", "representation_resolution",
                                "discovery_provenance", "matrix_provenance_status", "estimand_class"):
                        st.pop(key, None)
                    st["representation"] = "unknown"
                    st["representation_verification_layer"] = "unavailable"
                    st["representation_citation"] = None
                    for key in ("scale_contradicted", "scale_contradiction_detail"):
                        (st.get("policy_triggers") or {}).pop(key, None)
                    (st.get("j02_claims") or {}).pop("gene_level_value_calculation_normalization", None)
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
            revision = state.get("representation_revision", 0)
            if "input_revision" in payload and payload["input_revision"] != revision:
                raise BioNexusWebError("Inputs changed. Refresh the session and reassess compatibility.", 409, "STALE_INPUTS")
            plan_id = payload.get("assessment_run_id")
            if plan_id:
                plan = next((run for run in state["engine_runs"] if run["run_id"] == plan_id), {})
                if (
                    plan.get("representation_revision", 0) != revision
                    or plan.get("space") != space
                    or (space != "SP-C" and float(plan.get("offset_c", 1.0)) != float(offset_c))
                    or not (plan.get("summary") or {}).get("planned_groups")
                ):
                    raise BioNexusWebError("This preparation plan is no longer current. Reassess compatibility.", 409, "STALE_PLAN")
            ann = state.get("annotation")
            if not ann:
                default_ann, default_err = self._resolve_default_annotation()
                if default_ann:
                    ann = default_ann
                    state["annotation"] = default_ann
                    state["default_reference_error"] = None
                    self._save_state(sdir, state)
                else:
                    raise BioNexusWebError(
                        default_err or state.get("default_reference_error") or "verified annotation required",
                        409,
                        "REFERENCE_VERIFICATION_FAILED",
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
            has_reserved_dataset = any(
                is_reserved_dataset_identifier(
                    st.get("study_id"),
                    st.get("matrix_path"),
                    st.get("metadata_path"),
                    st.get("source_filename"),
                )
                for st in studies
            ) or is_reserved_dataset_identifier(ann.get("path"), ann.get("release"))

            if not all_server_demo:
                if requested_dc == "synthetic":
                    raise BioNexusWebError(
                        "user-uploaded datasets cannot be classified as 'synthetic'",
                        403,
                        "DATA_CLASS_MISCLASSIFICATION",
                    )
                if requested_dc not in (None, "user", "real"):
                    raise BioNexusWebError(
                        f"invalid data_class: {requested_dc!r}",
                        400,
                        "INVALID_DATA_CLASS",
                    )
                # Ordinary user-uploaded datasets run as 'user' without over-blocking integration;
                # reserved project datasets (A1-A6, U1-U3, data/raw) and explicit 'real' stay Owner-gated.
                if has_reserved_dataset or requested_dc == "real":
                    data_class = "real"
                else:
                    data_class = "user"
            else:
                if requested_dc not in (None, "synthetic", "user", "real"):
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
                    "representation": st.get("representation") or "unknown",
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
                for opt in ("quantifier_family", "universe_citation", "read_assignment_citation",
                            "biological_model_type", "cell_line_or_model", "estimand_class",
                            "representation_verification_layer", "matrix_provenance_status",
                            "effective_length_class"):
                    if st.get(opt):
                        entry[opt] = st[opt]
                if isinstance(st.get("filtered_tpm_universe"), bool) and st.get("filtered_tpm_universe"):
                    entry["filtered_tpm_universe"] = True
                for opt_dict in ("counting_semantics", "r5_diagnostics_override", "policy_triggers", "discovery_provenance"):
                    if st.get(opt_dict):
                        entry[opt_dict] = st[opt_dict]
                if st.get("read_assignment") and st["read_assignment"] != "unknown":
                    entry["read_assignment"] = st["read_assignment"]
                if st.get("claims_path"):
                    entry["j02_claims_file"] = {"path": st["claims_path"], "sha256": st["claims_sha256"]}
                if st.get("claims_path") and st.get("representation_resolution"):
                    entry["j02_claims"] = {
                        key: st["j02_claims"][key]
                        for key in st["representation_resolution"].get("updated_claims", [])
                        if key in (st.get("j02_claims") or {})
                    }
                elif not st.get("claims_path") and st.get("j02_claims"):
                    entry["j02_claims"] = st["j02_claims"]
                project_studies.append(entry)

            run_id = f"run_{uuid.uuid4().hex[:8]}"
            proj_path = sdir / "runs" / f"{run_id}_project.json"
            out_dir = sdir / "runs" / run_id
            proj_doc = {
                "schema": "bionexus.project.v1",
                "description": f"Default V1 Purpose: {DEFAULT_USER_PURPOSE_LABEL}",
                "data_class": data_class,
                "mode": mode,
                "space": space,
                "annotation": {
                    "path": ann["path"],
                    "release": ann["release"],
                    "sha256": ann["sha256"],
                    "gene_id_column": ann.get("gene_id_column", "gene_id"),
                    "symbol_column": ann.get("symbol_column", "gene_name"),
                    **({"entrez_column": ann["entrez_column"]} if ann.get("entrez_column") else {}),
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
                failed_validation = any(
                    read_matrix_validation(record).get("passed") is False
                    for record in out_dir.glob("groups/*/validation.json")
                )
                if failed_validation:
                    raise BioNexusWebError(f"Matrix validation failed (V-01): {exc}", 500, "V01_FAILED") from None
                raise BioNexusWebError(f"Integration engine failed: {exc}", 500, "ENGINE_ERROR") from None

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
                "representation_revision": state.get("representation_revision", 0),
                "offset_c": float(offset_c),
                "summary": result["summary"],
            })
            self._save_state(sdir, state)
            return {
                "run_id": run_id,
                "exit_code": exit_code,
                "input_revision": state.get("representation_revision", 0),
                "default_purpose": self._default_purpose_payload(),
                "verification": verification,
                "summary": result["summary"],
                "study_runs": study_runs,
                "compatibility": compatibility,
                "groups": groups,
                "questions": questions,
                "exclusions": exclusions,
                "report_md": report_md,
                "run_manifest": manifest,
                "additional_info_requests": build_additional_info_requests(all_studies, space=space),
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
                "bytes": bundle_path.stat().st_size,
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

    def get_rules_status(self) -> dict[str, Any]:
        """Return read-only governance register status for UI inspection."""
        reg = RuleRegistry()
        rules_list = [
            {
                "id": rid,
                "status": meta["status"].value,
                "version": meta["version"],
                "enabled_by_default": reg.is_enabled(rid),
                "purpose": _RULE_PURPOSES.get(rid, "Governed V1 scientific rule."),
            }
            for rid, meta in sorted(reg._rules.items())
        ]
        return {"rules": rules_list}

    def preview_study(self, session_id: str, study_id: str) -> dict[str, Any]:
        """Read-only inspection of a study's uploaded matrix, metadata, orientation, and sample matching."""
        sid_clean = study_id.strip()
        with self._lock:
            sdir = self._session_dir(session_id)
            state = self._load_state(sdir)
            st = state["studies"].get(sid_clean)
            if not st:
                raise BioNexusWebError(f"study not found: {sid_clean}", 404, "STUDY_NOT_FOUND")

            meta_info: dict[str, Any] | None = None
            meta_sample_ids: list[str] = []
            sample_col = st.get("sample_column") or "sample_id"
            if st.get("metadata_path"):
                mpath = Path(st["metadata_path"])
                try:
                    cols, rows = _read_metadata_preview_table(mpath)
                    raw_ids = [str(r.get(sample_col, "")).strip() for r in rows] if sample_col in cols else []
                    blank_ids = sum(1 for v in raw_ids if not v)
                    seen_ids: set[str] = set()
                    dup_ids: set[str] = set()
                    for v in raw_ids:
                        if not v:
                            continue
                        if v in seen_ids:
                            dup_ids.add(v)
                        seen_ids.add(v)
                    meta_sample_ids = sorted(seen_ids)
                    meta_info = {
                        "filename": mpath.name,
                        "bytes": mpath.stat().st_size if mpath.is_file() else 0,
                        "sha256": st.get("metadata_sha256"),
                        "columns": cols,
                        "row_count": len(rows),
                        "preview_rows": rows[:25],
                        "blank_ids": blank_ids,
                        "duplicate_ids": sorted(dup_ids),
                    }
                except (OSError, UnicodeDecodeError, csv.Error) as exc:
                    meta_info = {"filename": mpath.name, "error": f"could not read metadata: {exc}"}

            mat_info: dict[str, Any] | None = None
            matrix_sample_ids: list[str] = []
            if st.get("matrix_path"):
                xpath = Path(st["matrix_path"])
                fmt = "TSV.GZ" if xpath.name.lower().endswith(".gz") else (
                    "CSV" if xpath.name.lower().endswith(".csv") else "TSV"
                )
                try:
                    pm = read_matrix(xpath)
                    matrix_sample_ids = list(pm.sample_ids)
                    vals = pm.values
                    na_mask = np.isnan(vals)
                    finite = vals[~na_mask]
                    all_int = bool(finite.size == 0 or np.equal(finite, np.floor(finite)).all())
                    ori = detect_orientation(
                        pm.frame(),
                        metadata_sample_ids=meta_sample_ids if meta_sample_ids else None,
                        scope=sid_clean,
                    )
                    ori_rec = ori.records[0] if ori.records else None
                    preview_rows = []
                    for r_i in range(min(20, len(pm.row_labels))):
                        row_vals = [
                            "NA" if math.isnan(float(vals[r_i, c_i])) else str(vals[r_i, c_i])
                            for c_i in range(min(10, len(pm.sample_ids)))
                        ]
                        preview_rows.append({"gene_id": pm.row_labels[r_i], "values": row_vals})
                    mat_info = {
                        "filename": xpath.name,
                        "bytes": xpath.stat().st_size if xpath.is_file() else 0,
                        "sha256": st.get("matrix_sha256"),
                        "format": fmt,
                        "rows": len(pm.row_labels),
                        "cols": len(pm.sample_ids),
                        "orientation": {
                            "outcome": ori_rec.outcome.value if ori_rec else "unknown",
                            "basis": ori_rec.decision_basis if ori_rec else "",
                        },
                        "numeric_facts": {
                            "min": float(np.min(finite)) if finite.size else None,
                            "max": float(np.max(finite)) if finite.size else None,
                            "has_negatives": bool(finite.size and np.any(finite < 0.0)),
                            "has_na": bool(np.any(na_mask)),
                            "na_count": int(np.sum(na_mask)),
                            "all_integers": all_int,
                        },
                        "preview_headers": list(pm.sample_ids[:10]),
                        "preview_rows": preview_rows,
                    }
                except (ParseError, ValueError, OSError) as exc:
                    mat_info = {
                        "filename": xpath.name,
                        "bytes": xpath.stat().st_size if xpath.is_file() else 0,
                        "sha256": st.get("matrix_sha256"),
                        "format": fmt,
                        "parse_error": str(exc),
                    }

            if meta_info is not None and "error" not in meta_info:
                mat_set = set(matrix_sample_ids)
                meta_set = set(meta_sample_ids)
                meta_info["sample_matching"] = {
                    "matched_count": len(mat_set & meta_set),
                    "matrix_total": len(matrix_sample_ids),
                    "metadata_total": meta_info["row_count"],
                    "matrix_only": sorted(mat_set - meta_set),
                    "metadata_only": sorted(meta_set - mat_set),
                    "duplicate_metadata_ids": meta_info["duplicate_ids"],
                    "blank_metadata_ids": meta_info["blank_ids"],
                }

            return {"study": st, "matrix": mat_info, "metadata": meta_info}

    def get_run_results(self, session_id: str, run_id: str) -> dict[str, Any]:
        """Return verified artifacts or an outcome explaining why they are unavailable."""
        with self._lock:
            rdir = self._run_dir(session_id, run_id)
            try:
                ver = verify_run(rdir)
            except (OSError, ValueError, KeyError, TypeError):
                ver = {"passed": False, "problems": ["Run verification records are missing or unreadable."]}
            if not ver["passed"]:
                state = self._load_state(self._session_dir(session_id))
                saved = next((run for run in state["engine_runs"] if run["run_id"] == run_id), {})
                execution = {
                    "assess": "NOT RUN",
                    "integrate": "BLOCKED" if saved.get("exit_code") == EXIT_NO_GROUP else "COMPLETED",
                }.get(saved.get("mode"), "UNKNOWN")
                return {
                    "run_id": run_id, "verify_run": ver,
                    "outcome": {
                        "matrix": "Matrix unavailable", "execution": execution,
                        "validation": "NOT RUN", "verification": "FAILED",
                        "reason": "Run-file verification failed. Matrix and validation records are unavailable.",
                    },
                    "downloads": [],
                }
            manifest = json.loads((rdir / "run_manifest.json").read_text(encoding="utf-8"))
            summary = manifest.get("summary") or {}
            study_runs = json.loads((rdir / "study_runs.json").read_text(encoding="utf-8"))
            compatibility = json.loads((rdir / "compatibility.json").read_text(encoding="utf-8"))
            groups = json.loads((rdir / "groups.json").read_text(encoding="utf-8"))
            questions = json.loads((rdir / "questions.json").read_text(encoding="utf-8"))
            exclusions = _read_tsv_records(rdir / "exclusions.tsv")

            mode = summary.get("mode", "assess")
            space = summary.get("space", "SP-T")
            primary_gid = summary.get("primary_group")
            integrated_preview = None
            sample_ledger: list[dict[str, str]] = []
            if mode == "integrate" and primary_gid:
                mat_path = rdir / "groups" / str(primary_gid) / "integrated_matrix.tsv"
                if mat_path.is_file():
                    with mat_path.open("r", encoding="utf-8", newline="") as handle:
                        rows = list(csv.reader(handle, delimiter="\t"))
                    if rows:
                        integrated_preview = {
                            "headers": rows[0],
                            "rows": rows[1:101],
                            "total_rows": len(rows) - 1,
                            "total_cols": max(0, len(rows[0]) - 1),
                        }
                led_path = rdir / "groups" / str(primary_gid) / "sample_ledger.tsv"
                if led_path.is_file():
                    sample_ledger = _read_tsv_records(led_path)

            outcome = describe_run(rdir, summary, ver)
            performed = [
                f"Checked SHA-256 input immutability across {len(manifest.get('inputs') or [])} input artifact(s).",
                f"Evaluated compatibility across {len(compatibility)} study pair(s) in {space}.",
            ]
            if outcome["matrix"] == "Matrix built":
                if space in {"SP-T", "SP-P"}:
                    offset_key = "offset_c_P" if space == "SP-P" else "offset_c_T"
                    c_val = (manifest.get("project") or {}).get(offset_key, 1.0)
                    performed.append(
                        f"Executed study-own-universe closure and shared log2(x + {c_val}) on {primary_gid}."
                    )
                else:
                    performed.append(f"Integrated exact uncorrected non-negative int64 raw counts for {primary_gid}.")
                if outcome["validation"] == "PASS":
                    performed.append("Verified integrated matrix back against immutable inputs (V-01 PASS).")
            not_performed = [
                "Default V1 purpose is Exploratory Analysis & Pattern Discovery; pooled differential expression, prediction, or meta-analysis validity is NOT automatically claimed.",
                "Batch correction (B-01..B-04 / ComBat-seq) was NOT applied (disabled by default in V1).",
                "No silent zero-filling, NA imputation, fractional count rounding, or TPM-to-counts inversion.",
                "Count-to-length-normalized bridge (T-05) and constant-sum inference (R-03) remain deferred for V1.",
            ]
            if mode == "assess":
                not_performed.insert(0, "No integrated expression matrix was built (compatibility assessment only).")

            downloads: list[dict[str, Any]] = []
            artifact_specs = [
                ("run_manifest.json", "Run manifest & SHA-256 provenance pins", rdir / "run_manifest.json"),
                ("compatibility.json", "Pairwise compatibility decisions & rule records", rdir / "compatibility.json"),
                ("groups.json", "Planned & integrated group metadata + J-01/J-03", rdir / "groups.json"),
                ("report.md", "Human-readable Markdown summary report", rdir / "report.md"),
            ]
            if mode == "integrate" and primary_gid:
                artifact_specs.insert(
                    0,
                    ("integrated_matrix.tsv", "Validated integrated gene-expression matrix (TSV)", rdir / "groups" / str(primary_gid) / "integrated_matrix.tsv"),
                )
                artifact_specs.insert(
                    1,
                    ("sample_ledger.tsv", "Integrated sample provenance & donor ledger (TSV)", rdir / "groups" / str(primary_gid) / "sample_ledger.tsv"),
                )
            for fname, label, fpath in artifact_specs:
                if fpath.is_file():
                    downloads.append({
                        "name": fname,
                        "label": label,
                        "bytes": fpath.stat().st_size,
                        "url": f"/api/sessions/{session_id}/runs/{run_id}/files/{fname}",
                    })

            return {
                "run_id": run_id,
                "default_purpose": self._default_purpose_payload(),
                "verify_run": ver,
                "outcome": outcome,
                "outcome_heading": outcome_heading(outcome),
                "run_manifest": manifest,
                "study_runs": study_runs,
                "compatibility": compatibility,
                "groups": groups,
                "questions": questions,
                "exclusions": exclusions,
                "integrated_matrix_preview": integrated_preview,
                "sample_ledger": sample_ledger[:200],
                "transformations_summary": {"performed": performed, "not_performed": not_performed},
                "downloads": downloads,
            }

    def export_xlsx_api(self, session_id: str, run_id: str) -> dict[str, Any]:
        """Generate (or verify cached) multi-sheet Excel .xlsx workbook for a verified run."""
        with self._lock:
            sdir = self._session_dir(session_id)
            rdir = self._run_dir(session_id, run_id)
            run_ver = verify_run(rdir)
            if not run_ver["passed"]:
                raise BioNexusWebError(
                    "refusing Excel export: run directory failed verification",
                    409,
                    "RUN_VERIFY_FAILED",
                )
            exports_dir = sdir / "exports"
            exports_dir.mkdir(parents=True, exist_ok=True)
            xlsx_path = exports_dir / f"{run_id}_workbook.xlsx"
            state = self._load_state(sdir)
            xlsx_map = state.setdefault("xlsx_exports", {})
            manifest = json.loads((rdir / "run_manifest.json").read_text(encoding="utf-8"))
            summary = manifest.get("summary") or {}
            primary_gid = summary.get("primary_group")
            exp_mat: Path | None = None
            if summary.get("mode") == "integrate" and primary_gid:
                cand = rdir / "groups" / str(primary_gid) / "integrated_matrix.tsv"
                if cand.is_file():
                    exp_mat = cand

            actual_sha = sha256_file(xlsx_path) if xlsx_path.exists() else None
            pinned_sha = xlsx_map.get(run_id)
            if actual_sha and pinned_sha and actual_sha != pinned_sha:
                raise BioNexusWebError("cached Excel workbook SHA-256 changed since export", 409, "XLSX_VERIFY_FAILED")
            replace_legacy = bool(
                actual_sha and pinned_sha and has_legacy_relationship_content_type(xlsx_path)
            )
            if actual_sha is None or replace_legacy:
                try:
                    if replace_legacy:
                        with tempfile.TemporaryDirectory(dir=exports_dir) as staging:
                            candidate = Path(staging) / xlsx_path.name
                            info = export_xlsx(rdir, candidate)
                            candidate.replace(xlsx_path)
                            info["xlsx_path"] = str(xlsx_path)
                            info["xlsx_verification"]["xlsx"] = str(xlsx_path)
                    else:
                        info = export_xlsx(rdir, xlsx_path)
                except ExportError as exc:
                    raise BioNexusWebError(str(exc), 409, "EXPORT_REFUSED") from None
                xlsx_map[run_id] = info["xlsx_sha256"]
                self._save_state(sdir, state)
            else:
                ver = verify_xlsx(xlsx_path, expected_matrix_tsv=exp_mat)
                if not ver["passed"]:
                    raise BioNexusWebError(
                        "cached Excel workbook failed verification: " + "; ".join(ver["problems"]),
                        409,
                        "XLSX_VERIFY_FAILED",
                    )
                info = {
                    "xlsx_path": str(xlsx_path),
                    "xlsx_sha256": actual_sha,
                    "bytes": xlsx_path.stat().st_size,
                    "sheets": ver["sheets"],
                    "xlsx_verification": ver,
                    "run_manifest_sha256": sha256_file(rdir / "run_manifest.json"),
                }
            return {
                **info,
                "download_url": f"/api/sessions/{session_id}/runs/{run_id}/workbook.xlsx",
            }

    def read_xlsx_bytes(self, session_id: str, run_id: str) -> tuple[str, bytes]:
        with self._lock:
            sdir = self._session_dir(session_id)
            rid = _validate_id(run_id, "run_id")
            rdir = self._run_dir(session_id, rid)
            xlsx_path = sdir / "exports" / f"{rid}_workbook.xlsx"
            if not xlsx_path.is_file():
                raise BioNexusWebError("Excel workbook has not been exported yet", 404, "XLSX_NOT_FOUND")
            state = self._load_state(sdir)
            pinned_sha = (state.get("xlsx_exports") or {}).get(rid)
            if pinned_sha and sha256_file(xlsx_path) != pinned_sha:
                raise BioNexusWebError("cached Excel workbook SHA-256 changed since export", 409, "XLSX_VERIFY_FAILED")
            if has_legacy_relationship_content_type(xlsx_path):
                raise BioNexusWebError(
                    "This workbook uses a legacy package format. Generate the Excel workbook again.",
                    409,
                    "XLSX_VERIFY_FAILED",
                )
            manifest = json.loads((rdir / "run_manifest.json").read_text(encoding="utf-8"))
            summary = manifest.get("summary") or {}
            primary_gid = summary.get("primary_group")
            exp_mat: Path | None = None
            if summary.get("mode") == "integrate" and primary_gid:
                cand = rdir / "groups" / str(primary_gid) / "integrated_matrix.tsv"
                if cand.is_file():
                    exp_mat = cand
            ver = verify_xlsx(xlsx_path, expected_matrix_tsv=exp_mat)
            if not ver["passed"]:
                raise BioNexusWebError("Excel workbook failed verification", 409, "XLSX_VERIFY_FAILED")
            return f"bionexus_{rid}.xlsx", xlsx_path.read_bytes()

    def read_run_artifact(self, session_id: str, run_id: str, artifact: str) -> tuple[str, str, bytes]:
        allowed_root = {
            "run_manifest.json": "application/json; charset=utf-8",
            "compatibility.json": "application/json; charset=utf-8",
            "groups.json": "application/json; charset=utf-8",
            "study_runs.json": "application/json; charset=utf-8",
            "questions.json": "application/json; charset=utf-8",
            "exclusions.tsv": "text/tab-separated-values; charset=utf-8",
            "report.md": "text/markdown; charset=utf-8",
        }
        with self._lock:
            rdir = self._run_dir(session_id, run_id)
            ver = verify_run(rdir)
            if not ver["passed"]:
                raise BioNexusWebError("refusing artifact download for unverified run", 409, "RUN_VERIFY_FAILED")
            if artifact in allowed_root:
                target = rdir / artifact
                ctype = allowed_root[artifact]
            elif artifact in {"integrated_matrix.tsv", "sample_ledger.tsv"}:
                manifest = json.loads((rdir / "run_manifest.json").read_text(encoding="utf-8"))
                primary_gid = (manifest.get("summary") or {}).get("primary_group")
                if not primary_gid:
                    raise BioNexusWebError("no primary integrated group in this run", 404, "ARTIFACT_NOT_FOUND")
                target = rdir / "groups" / str(primary_gid) / artifact
                ctype = "text/tab-separated-values; charset=utf-8"
            else:
                raise BioNexusWebError(f"unsupported run artifact: {artifact!r}", 404, "ARTIFACT_NOT_FOUND")
            if not target.is_file():
                raise BioNexusWebError(f"artifact not present: {artifact}", 404, "ARTIFACT_NOT_FOUND")
            return artifact, ctype, target.read_bytes()


_HTML_PAGE = HTML_APP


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
                    self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", HTML_APP.encode("utf-8"))
                    return
                if path == "/api/health":
                    self._send_json(HTTPStatus.OK, {"status": "ok", "version": "0.1.0"})
                    return
                if path == "/api/rules-status":
                    self._send_json(HTTPStatus.OK, service.get_rules_status())
                    return
                if path == "/api/references":
                    extra = [*(service._reference_search_dirs or []), service.workspace_dir / "_verified_references"]
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "references": list_pinned_references(
                                extra_dirs=extra,
                                include_default_dirs=service._include_default_reference_dirs,
                            )
                        },
                    )
                    return
                parts = [urllib.parse.unquote(p) for p in path.split("/") if p]
                if len(parts) == 3 and parts[:2] == ["api", "sessions"]:
                    self._send_json(HTTPStatus.OK, service.get_session(parts[2]))
                    return
                if len(parts) == 6 and parts[:2] == ["api", "sessions"] and parts[3] == "studies" and parts[5] == "preview":
                    self._send_json(HTTPStatus.OK, service.preview_study(parts[2], parts[4]))
                    return
                if len(parts) == 6 and parts[:2] == ["api", "sessions"] and parts[3] == "runs":
                    sid, rid, action = parts[2], parts[4], parts[5]
                    if action == "verify":
                        self._send_json(HTTPStatus.OK, service.verify_run_api(sid, rid))
                        return
                    if action == "results":
                        self._send_json(HTTPStatus.OK, service.get_run_results(sid, rid))
                        return
                    if action == "report.html":
                        html_text = service.render_html_api(sid, rid)
                        self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html_text.encode("utf-8"))
                        return
                    if action == "workbook.xlsx":
                        fname, xbytes = service.read_xlsx_bytes(sid, rid)
                        self._send_bytes(
                            HTTPStatus.OK,
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            xbytes,
                            {"Content-Disposition": f'attachment; filename="{fname}"'},
                        )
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
                if len(parts) == 7 and parts[:2] == ["api", "sessions"] and parts[3] == "runs" and parts[5] == "files":
                    fname, ctype, fbytes = service.read_run_artifact(parts[2], parts[4], parts[6])
                    self._send_bytes(
                        HTTPStatus.OK,
                        ctype,
                        fbytes,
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
                parts = [urllib.parse.unquote(p) for p in path.split("/") if p]
                if len(parts) == 4 and parts[:2] == ["api", "sessions"]:
                    sid, action = parts[2], parts[3]
                    payload = self._read_json()
                    if action == "load-demo":
                        self._send_json(HTTPStatus.OK, service.load_demo(sid))
                        return
                    if action == "upload":
                        self._send_json(HTTPStatus.CREATED, service.upload_file(sid, payload))
                        return
                    if action == "select-reference":
                        self._send_json(HTTPStatus.OK, service.select_pinned_reference(sid, payload))
                        return
                    if action == "discover":
                        self._send_json(HTTPStatus.OK, service.discover_session_evidence(sid, payload))
                        return
                    if action == "representation-review":
                        self._send_json(HTTPStatus.OK, service.resolve_representation(sid, payload))
                        return
                    if action == "additional-info":
                        self._send_json(HTTPStatus.OK, service.submit_additional_info(sid, payload))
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
                    len(parts) == 5
                    and parts[:2] == ["api", "sessions"]
                    and parts[3] == "studies"
                    and parts[4] == "create"
                ):
                    payload = self._read_json()
                    self._send_json(HTTPStatus.CREATED, service.create_study(parts[2], payload))
                    return
                if (
                    len(parts) == 6
                    and parts[:2] == ["api", "sessions"]
                    and parts[3] == "studies"
                    and parts[5] == "remove"
                ):
                    _ = self._read_json()
                    self._send_json(HTTPStatus.OK, service.remove_study(parts[2], parts[4]))
                    return
                if (
                    len(parts) == 6
                    and parts[:2] == ["api", "sessions"]
                    and parts[3] == "runs"
                    and parts[5] in {"export", "export-xlsx"}
                ):
                    _ = self._read_json()
                    if parts[5] == "export-xlsx":
                        self._send_json(HTTPStatus.OK, service.export_xlsx_api(parts[2], parts[4]))
                    else:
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
    *,
    default_reference_fetcher: Any = None,
    auto_reference_allow_network: bool = True,
    reference_search_dirs: list[Path] | None = None,
    include_default_reference_dirs: bool = True,
) -> ThreadingHTTPServer:
    """Create a bound ``ThreadingHTTPServer`` serving the BioNexus V1 UI and API."""
    root = Path(workspace_dir) if workspace_dir is not None else Path(tempfile.mkdtemp(prefix="bionexus_ui_"))
    service = BioNexusWebService(
        root,
        default_reference_fetcher=default_reference_fetcher,
        auto_reference_allow_network=auto_reference_allow_network,
        reference_search_dirs=reference_search_dirs,
        include_default_reference_dirs=include_default_reference_dirs,
    )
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
    print(f"BioNexus Web UI running at {url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
