"""Zero-dependency OOXML Excel (.xlsx) workbook export and structural verification."""

from __future__ import annotations

import csv
import json
import math
import os
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from ..provenance import sha256_file
from ..rules import RuleRegistry, RuleStatus
from .export import (
    FIXED_ZIP_TIME,
    ExportError,
    _is_symlink_or_junction,
    _load_json,
    _load_tsv,
    _verify_or_raise,
)

_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_INT_TOKEN_RE = re.compile(r"^-?\d+$")
_MAX_EXACT_FLOAT64_INT = 9007199254740991  # 2**53 - 1
_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_CONTENT_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_PACKAGE_REL_CONTENT_TYPE = "application/vnd.openxmlformats-package.relationships+xml"
_LEGACY_REL_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.relationships+xml"


def _relationship_content_type(archive: zipfile.ZipFile) -> str | None:
    types = ET.fromstring(archive.read("[Content_Types].xml"))
    defaults = [
        part.get("ContentType")
        for part in types.findall(f"{{{_CONTENT_TYPES_NS}}}Default")
        if part.get("Extension", "").lower() == "rels"
    ]
    return defaults[0] if len(defaults) == 1 else None


def has_legacy_relationship_content_type(path: Path) -> bool:
    """Identify the old manifest defect for verified-cache regeneration."""
    try:
        with zipfile.ZipFile(path) as archive:
            return _relationship_content_type(archive) == _LEGACY_REL_CONTENT_TYPE
    except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError):
        return False


def _col_letter(idx_zero_based: int) -> str:
    n = idx_zero_based + 1
    parts: list[str] = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        parts.append(chr(65 + rem))
    return "".join(reversed(parts))


def _sanitize_text(val: Any) -> str:
    text = "" if val is None else str(val)
    return _XML_CTRL_RE.sub("", text)


def _write_member(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o644 & 0xFFFF) << 16
    zf.writestr(info, data)


def _cell_xml(ref: str, value: Any, style_id: int, *, preserve_numeric_token: bool = False) -> tuple[str, int]:
    if value is None or value == "":
        return f'<c r="{ref}" s="{style_id}" t="inlineStr"><is><t></t></is></c>', 0

    if isinstance(value, bool):
        text = "true" if value else "false"
        return f'<c r="{ref}" s="{style_id}" t="inlineStr"><is><t>{text}</t></is></c>', len(text)

    if isinstance(value, int):
        text = str(value)
        if abs(value) <= _MAX_EXACT_FLOAT64_INT:
            return f'<c r="{ref}" s="{style_id}" t="n"><v>{text}</v></c>', len(text)
        return f'<c r="{ref}" s="{style_id}" t="inlineStr"><is><t>{text}</t></is></c>', len(text)

    if isinstance(value, float):
        if math.isfinite(value):
            text = repr(value)
            return f'<c r="{ref}" s="{style_id}" t="n"><v>{text}</v></c>', len(text)
        text = str(value)
        return f'<c r="{ref}" s="{style_id}" t="inlineStr"><is><t>{escape(text)}</t></is></c>', len(text)

    text = _sanitize_text(value)
    if preserve_numeric_token:
        if _INT_TOKEN_RE.match(text):
            ival = int(text)
            if abs(ival) <= _MAX_EXACT_FLOAT64_INT:
                return f'<c r="{ref}" s="{style_id}" t="n"><v>{text}</v></c>', len(text)
            return f'<c r="{ref}" s="{style_id}" t="inlineStr"><is><t>{text}</t></is></c>', len(text)
        try:
            fval = float(text)
        except ValueError:
            pass
        else:
            if math.isfinite(fval):
                return f'<c r="{ref}" s="{style_id}" t="n"><v>{escape(text)}</v></c>', len(text)

    xml_space = ' xml:space="preserve"' if (text.startswith(" ") or text.endswith(" ") or "\n" in text) else ""
    return f'<c r="{ref}" s="{style_id}" t="inlineStr"><is><t{xml_space}>{escape(text)}</t></is></c>', len(text)


def _build_worksheet_xml(
    headers: list[str],
    rows: list[list[Any]],
    *,
    tab_selected: bool = False,
    numeric_from_col: int | None = None,
) -> bytes:
    n_cols = max(1, len(headers))
    widths = [max(12, len(_sanitize_text(h)) + 4) for h in (headers or ["Value"])]
    for row in rows[:500]:
        for c_idx in range(min(len(row), n_cols)):
            cell_len = len(_sanitize_text(row[c_idx])) + 3
            if cell_len > widths[c_idx]:
                widths[c_idx] = min(60, cell_len)

    cols_xml = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{min(60, w):.1f}" customWidth="1"/>'
        for i, w in enumerate(widths)
    )

    row_parts: list[str] = []
    # Row 1: Frozen midnight-navy header row (style 1)
    hdr_cells: list[str] = []
    for c_idx, h in enumerate(headers):
        ref = f"{_col_letter(c_idx)}1"
        c_xml, _ = _cell_xml(ref, _sanitize_text(h), 1, preserve_numeric_token=False)
        hdr_cells.append(c_xml)
    row_parts.append(f'<row r="1" ht="22" customHeight="1">{"".join(hdr_cells)}</row>')

    # Data rows (alternating white style 0 and soft-ice style 2)
    for r_idx, row in enumerate(rows, start=2):
        style_id = 2 if (r_idx % 2 == 1) else 0
        cells_xml: list[str] = []
        for c_idx in range(len(headers)):
            val = row[c_idx] if c_idx < len(row) else ""
            ref = f"{_col_letter(c_idx)}{r_idx}"
            preserve_num = numeric_from_col is not None and c_idx >= numeric_from_col
            c_xml, _ = _cell_xml(ref, val, style_id, preserve_numeric_token=preserve_num)
            cells_xml.append(c_xml)
        row_parts.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    last_col = _col_letter(n_cols - 1)
    last_row = 1 + len(rows)
    tab_sel_attr = ' tabSelected="1"' if tab_selected else ""
    xml_text = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{_MAIN_NS}">'
        f'<dimension ref="A1:{last_col}{last_row}"/>'
        "<sheetViews>"
        f'<sheetView workbookViewId="0"{tab_sel_attr}>'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/>'
        "</sheetView>"
        "</sheetViews>"
        '<sheetFormatPr defaultRowHeight="18"/>'
        f"<cols>{cols_xml}</cols>"
        f"<sheetData>{''.join(row_parts)}</sheetData>"
        "</worksheet>"
    )
    return xml_text.encode("utf-8")


def _styles_xml() -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<styleSheet xmlns="{_MAIN_NS}">'
        '<fonts count="2">'
        '<font><sz val="10"/><color rgb="FF101B2D"/><name val="Calibri"/></font>'
        '<font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="4">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF101B2D"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFF3F8FC"/></patternFill></fill>'
        "</fills>"
        '<borders count="2">'
        '<border><left style="thin"><color rgb="FFD8E3EE"/></left><right style="thin"><color rgb="FFD8E3EE"/></right>'
        '<top style="thin"><color rgb="FFD8E3EE"/></top><bottom style="thin"><color rgb="FFD8E3EE"/></bottom></border>'
        '<border><left style="thin"><color rgb="FF172A46"/></left><right style="thin"><color rgb="FF172A46"/></right>'
        '<top style="thin"><color rgb="FF172A46"/></top><bottom style="thin"><color rgb="FF16B8A6"/></bottom></border>'
        "</borders>"
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>'
        '<xf numFmtId="0" fontId="0" fillId="3" borderId="0" xfId="0" applyFill="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
        "</cellXfs>"
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    ).encode("utf-8")


def _plain_pair_summary(item: dict[str, Any]) -> str:
    state = str(item.get("state", "unknown"))
    records = item.get("records") or []
    reasons = [
        str(r.get("decision_basis") or "")
        for r in records
        if r.get("outcome") != "pass" and r.get("decision_basis")
    ]
    if state == "compatible":
        return "All technical, biological, and metadata checks passed; studies can be integrated."
    if state == "compatible_with_warnings":
        detail = "; ".join(reasons[:2]) if reasons else "Approved limitation recorded."
        return f"Integration is permitted with documented caveats: {detail}"
    if state == "requires_manual_review":
        detail = "; ".join(reasons[:2]) if reasons else "Additional evidence or Owner decision is required."
        return f"Integration gate paused awaiting user input/decision: {detail}"
    detail = "; ".join(reasons[:2]) if reasons else "Scientific or technical blocker prevents merging."
    return f"Datasets cannot be safely combined: {detail}"


def _build_sheets(run_dir: Path, verification: dict[str, Any]) -> list[tuple[str, list[str], list[list[Any]], int | None]]:
    manifest_path = run_dir / "run_manifest.json"
    manifest = _load_json(manifest_path, {})
    manifest_sha = sha256_file(manifest_path)
    summary = manifest.get("summary") or {}
    study_runs = _load_json(run_dir / "study_runs.json", {})
    pairs = _load_json(run_dir / "compatibility.json", [])
    groups_doc = _load_json(run_dir / "groups.json", {})
    questions = _load_json(run_dir / "questions.json", [])
    excl_headers, excl_rows = _load_tsv(run_dir / "exclusions.tsv")

    mode = str(summary.get("mode", "assess"))
    space = str(summary.get("space", "SP-T"))
    project_meta = manifest.get("project") or {}
    data_class = str(project_meta.get("data_class", "unknown"))
    annotation = manifest.get("annotation") or {}
    primary_gid = summary.get("primary_group")
    integrated_list = groups_doc.get("integrated") or summary.get("groups") or []
    primary_integ = next((g for g in integrated_list if g.get("group_id") == primary_gid), integrated_list[0] if integrated_list else None)

    sheets: list[tuple[str, list[str], list[list[Any]], int | None]] = []

    # 1. Summary
    summary_rows: list[list[Any]] = [
        ["BioNexus Version", "V1 (package 0.1.0; owner-approved exploratory baseline)"],
        ["Run Verification (verify-run)", "PASS" if verification.get("passed") else "FAIL"],
        ["Run Mode", mode],
        ["Target Space", space],
        ["Data Class", data_class],
        ["Owner Authorization Recorded", manifest.get("owner_authorization") or ("Not required (synthetic)" if data_class == "synthetic" else "Missing")],
        ["Studies Admitted", len(summary.get("studies_admitted") or [])],
        ["Studies Excluded", len(summary.get("studies_excluded") or [])],
        ["Primary Integrated Group", primary_gid or "None (assess mode or no compatible group)"],
        [
            "Integrated Matrix Dimensions",
            f"{primary_integ.get('shared_genes', 0)} genes x {primary_integ.get('integrated_samples', 0)} samples"
            if primary_integ
            else "No integrated matrix built",
        ],
        [
            "V-01 Matrix Validation",
            "PASS" if (primary_integ and primary_integ.get("validation_passed")) else ("Not run (assess mode)" if mode == "assess" else "FAIL/Not built"),
        ],
        [
            "Batch Correction (B-01..B-04 / ComBat-seq)",
            "NOT PERFORMED — Disabled by default in V1 (uncorrected primary matrix only; OD-1 & Set B governance)",
        ],
        ["Run Manifest SHA-256", manifest_sha],
        ["Generated At (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")],
    ]
    sheets.append(("Summary", ["Field", "Value"], summary_rows, None))

    # 2. Integrated_Matrix (ONLY if mode == integrate and matrix actually exists)
    if mode == "integrate" and primary_gid:
        mat_path = run_dir / "groups" / str(primary_gid) / "integrated_matrix.tsv"
        if mat_path.is_file():
            with mat_path.open("r", encoding="utf-8", newline="") as handle:
                reader = csv.reader(handle, delimiter="\t")
                raw_rows = list(reader)
            if raw_rows:
                mat_headers = raw_rows[0]
                mat_body = raw_rows[1:]
                sheets.append(("Integrated_Matrix", mat_headers, mat_body, 1))

    # 3. Sample_Metadata (from primary group sample_ledger.tsv when present, else summary from study_runs)
    ledger_headers: list[str] = []
    ledger_rows: list[list[Any]] = []
    if primary_gid:
        ledger_path = run_dir / "groups" / str(primary_gid) / "sample_ledger.tsv"
        if ledger_path.is_file():
            lh, lr = _load_tsv(ledger_path)
            if lh and lr:
                ledger_headers = lh
                ledger_rows = [[r.get(h, "") for h in lh] for r in lr]
    if not ledger_rows:
        ledger_headers = ["study_id", "sample_id", "status", "source_representation"]
        for sid in sorted(study_runs):
            st = study_runs[sid]
            for samp in st.get("retained_samples") or []:
                ledger_rows.append([sid, samp, st.get("status", "unknown"), st.get("representation", "")])
    if ledger_rows:
        sheets.append(("Sample_Metadata", ledger_headers, ledger_rows, None))

    # 4. Dataset_Manifest
    dm_headers = [
        "Study ID",
        "Status",
        "Representation",
        "Class",
        "Namespace",
        "Retained Samples",
        "Canonical Genes",
        "Matrix SHA-256",
        "Annotation Release",
        "Annotation SHA-256",
    ]
    dm_rows: list[list[Any]] = []
    for sid in sorted(study_runs):
        st = study_runs[sid]
        dm_rows.append([
            sid,
            st.get("status", "unknown"),
            st.get("representation", ""),
            st.get("representation_class", ""),
            st.get("id_namespace", ""),
            len(st.get("retained_samples") or []),
            st.get("canonical_genes", 0),
            st.get("matrix_sha256", ""),
            annotation.get("release", ""),
            annotation.get("sha256", ""),
        ])
    if dm_rows:
        sheets.append(("Dataset_Manifest", dm_headers, dm_rows, None))

    # 5. Compatibility
    comp_headers = [
        "Study Pair",
        "Outcome",
        "Integration Gate",
        "J-01 Technical (T)",
        "J-01 Quantitative (Q)",
        "J-01 Joint Inference (J)",
        "Plain-Language Explanation",
        "Triggered Rules",
    ]
    comp_rows: list[list[Any]] = []
    for item in pairs:
        pair_label = " | ".join(item.get("pair") or [])
        j01 = item.get("j01_grades") or {}
        rule_ids = ", ".join(sorted({str(r.get("rule_id")) for r in (item.get("records") or []) if r.get("rule_id")}))
        comp_rows.append([
            pair_label,
            item.get("state", "unknown"),
            "Open" if item.get("passes_integration_gate") else "Closed",
            j01.get("T", "-"),
            j01.get("Q", "-"),
            j01.get("J", "-"),
            _plain_pair_summary(item),
            rule_ids,
        ])
    if comp_rows:
        sheets.append(("Compatibility", comp_headers, comp_rows, None))

    # 6. Warnings (J-03 limitations, unlock questions, exclusions)
    warn_headers = ["Category", "Code / Rule", "Scope", "Detail / Action Required"]
    warn_rows: list[list[Any]] = []
    seen_lims: set[tuple[str, str, str]] = set()
    for g in integrated_list or (groups_doc.get("groups") or []):
        j03 = g.get("j03_limitations") or {}
        for item in j03.get("items") or []:
            key = (str(item.get("code", "")), str(item.get("rule_id", "")), str(item.get("reason", "")))
            if key in seen_lims:
                continue
            seen_lims.add(key)
            warn_rows.append([
                f"J-03 Limitation ({j03.get('catalogue_validation_status', 'owner_approved_v1_active')})",
                f"{item.get('code', '')} / {item.get('rule_id', '')}",
                str(g.get("group_id", "")),
                item.get("reason", ""),
            ])
        for lim in g.get("limitations") or []:
            key = ("Group Limitation", "", str(lim))
            if key in seen_lims:
                continue
            seen_lims.add(key)
            warn_rows.append(["Group Limitation", "-", str(g.get("group_id", "")), lim])
    for q in questions:
        warn_rows.append([
            f"Unlock Question (Rank {q.get('rank', '-')})",
            str(q.get("rule_id", "")),
            str(q.get("study", "")),
            f"{q.get('question', '')} (potential samples unlocked: {q.get('samples_unlocked', 0)})",
        ])
    for r in excl_rows:
        warn_rows.append([
            f"Excluded ({r.get('level', 'item')})",
            str(r.get("rule_id", "")),
            f"{r.get('study', '')} / {r.get('item', '')}".strip(" /"),
            str(r.get("reason", "")),
        ])
    if warn_rows:
        sheets.append(("Warnings", warn_headers, warn_rows, None))

    # 7. Transformations (performed vs disabled/not performed)
    reg = RuleRegistry()
    tf_headers = ["Rule / Step", "Register Status", "Run State", "Purpose & Effect in This Run"]
    tf_rows: list[list[Any]] = []
    if mode == "integrate" and primary_integ:
        if space in {"SP-T", "SP-P"}:
            tf_rows.append([
                "T-01 / T-02 Universe Closure",
                "ACCEPT_GATED (pipeline active)",
                "PERFORMED",
                f"Per-sample closure on study-own universe into {'TPM' if space == 'SP-T' else 'CPM'} prior to gene intersection.",
            ])
            offset_val = project_meta.get("offset_c_P" if space == "SP-P" else "offset_c_T", 1.0)
            tf_rows.append([
                "T-03 Shared Group Log Offset",
                "ACCEPT_GATED (pipeline active)",
                "PERFORMED",
                f"Applied shared log2(x + {offset_val}) across integrated group {primary_gid}.",
            ])
        else:
            tf_rows.append([
                "SP-C Exact Integer Integration",
                "ACCEPT_M1",
                "PERFORMED",
                "Combined R1 raw non-negative int64 counts with zero scaling, log transform, or rounding.",
            ])
        tf_rows.append([
            "N-01 / N-02 / N-03 Feature Mapping",
            "ACCEPT_GATED (pipeline active)",
            "PERFORMED",
            "Mapped identifiers to pinned annotation release without ambiguous merging or silent zero-fill.",
        ])
    else:
        tf_rows.append([
            "Matrix Integration & Log Closure",
            "Pipeline Step",
            "NOT PERFORMED",
            "No integrated expression matrix was built (assess mode or compatibility gate closed).",
        ])
    for rid, desc in (
        ("B-01", "Batch diagnostics (PCA/RLE/ANOVA) — disabled by default in V1"),
        ("B-02", "Batch correction structural eligibility — disabled by default in V1"),
        ("B-03", "ComBat-seq (SP-C counts) — contract-only; disabled in V1 without R/SciPy solver"),
        ("B-04", "ComBat (log space) — disabled by default in V1 per OD-1 and pending Set B validation"),
        ("R-03", "Constant-sum column evidence — formally deferred for V1 (missed M2 deadline)"),
        ("R-04", "Log-scale base/offset evidence — disabled by default"),
        ("T-04", "Log inversion — disabled by default"),
        ("T-05", "Count-to-length-normalized gene-length bridge — formally deferred for V1 (missed M3 deadline)"),
    ):
        tf_rows.append([
            rid,
            reg.status(rid).value,
            "DISABLED / NOT PERFORMED",
            desc,
        ])
    sheets.append(("Transformations", tf_headers, tf_rows, None))

    # 8. Validation
    val_headers = ["Check / Artifact", "Status", "Expected / Recorded SHA-256 or Detail"]
    val_rows: list[list[Any]] = [
        ["verify_run(run_dir)", "PASS" if verification.get("passed") else "FAIL", f"{verification.get('outputs_checked', 0)} outputs checked"],
        ["B-05 Structural Post-Check", "ACTIVE (Primary Uncorrected)", "B-05 verifies structural shape/labels/finiteness; uncorrected primary matrix preserved."],
    ]
    for g in integrated_list:
        val_rows.append([
            f"Group {g.get('group_id')} V-01 Validation",
            "PASS" if g.get("validation_passed") else "FAIL",
            g.get("matrix_sha256", ""),
        ])
    for inp in manifest.get("inputs") or []:
        val_rows.append([
            f"Input Immutable Pin: {inp.get('role', '')} ({inp.get('study_id') or 'annotation'})",
            "PINNED",
            inp.get("sha256", ""),
        ])
    for out_name, out_sha in sorted((manifest.get("outputs") or {}).items()):
        val_rows.append([f"Run Output: {out_name}", "VERIFIED", out_sha])
    sheets.append(("Validation", val_headers, val_rows, None))

    return sheets


def export_xlsx(run_dir: Path, out_path: Path) -> dict[str, Any]:
    """Verify ``run_dir`` and atomically write a verified multi-sheet .xlsx workbook outside ``run_dir``."""
    run_dir_raw = Path(run_dir)
    out_path_raw = Path(out_path)
    if _is_symlink_or_junction(run_dir_raw):
        raise ExportError(f"refusing symlink or directory junction run directory: {run_dir_raw}")
    if _is_symlink_or_junction(out_path_raw) or _is_symlink_or_junction(out_path_raw.parent):
        raise ExportError(f"refusing symlink or directory junction in export output path: {out_path_raw}")

    run_dir_res = run_dir_raw.resolve()
    out_path_res = out_path_raw.resolve()
    if run_dir_res == out_path_res or run_dir_res in out_path_res.parents:
        raise ExportError("refusing to write Excel workbook inside the run directory")
    if out_path_raw.exists() or out_path_res.exists():
        raise ExportError(f"refusing to overwrite existing workbook: {out_path_res}")

    verification = _verify_or_raise(run_dir_res)
    sheets = _build_sheets(run_dir_res, verification)

    manifest = _load_json(run_dir_res / "run_manifest.json", {})
    summary = manifest.get("summary") or {}
    primary_gid = summary.get("primary_group")
    expected_mat_tsv: Path | None = None
    if summary.get("mode") == "integrate" and primary_gid:
        cand = run_dir_res / "groups" / str(primary_gid) / "integrated_matrix.tsv"
        if cand.is_file():
            expected_mat_tsv = cand

    # Build OOXML XML documents
    content_overrides = [
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ]
    wb_sheets_xml: list[str] = []
    wb_rels_xml: list[str] = [
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    ]
    sheet_blobs: list[tuple[str, bytes]] = []
    for idx, (sheet_name, headers, rows, num_col) in enumerate(sheets, start=1):
        rel_id = f"rId{idx + 1}"
        part = f"xl/worksheets/sheet{idx}.xml"
        content_overrides.append(
            f'<Override PartName="/{part}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
        wb_sheets_xml.append(f'<sheet name="{escape(sheet_name)}" sheetId="{idx}" r:id="{rel_id}"/>')
        wb_rels_xml.append(
            f'<Relationship Id="{rel_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{idx}.xml"/>'
        )
        sheet_blobs.append((part, _build_worksheet_xml(headers, rows, tab_selected=(idx == 1), numeric_from_col=num_col)))

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Types xmlns="{_CONTENT_TYPES_NS}">'
        f'<Default Extension="rels" ContentType="{_PACKAGE_REL_CONTENT_TYPE}"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'{"".join(content_overrides)}'
        "</Types>"
    ).encode("utf-8")
    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    ).encode("utf-8")
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{_MAIN_NS}" xmlns:r="{_REL_NS}">'
        '<bookViews><workbookView xWindow="0" yWindow="0" windowWidth="24000" windowHeight="14000"/></bookViews>'
        f'<sheets>{"".join(wb_sheets_xml)}</sheets>'
        "</workbook>"
    ).encode("utf-8")
    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{"".join(wb_rels_xml)}'
        "</Relationships>"
    ).encode("utf-8")

    out_path_res.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".bionexus_xlsx_", suffix=".tmp", dir=str(out_path_res.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            _write_member(zf, "[Content_Types].xml", content_types_xml)
            _write_member(zf, "_rels/.rels", root_rels_xml)
            _write_member(zf, "xl/workbook.xml", workbook_xml)
            _write_member(zf, "xl/_rels/workbook.xml.rels", workbook_rels_xml)
            _write_member(zf, "xl/styles.xml", _styles_xml())
            for part, blob in sheet_blobs:
                _write_member(zf, part, blob)
        xlsx_ver = verify_xlsx(tmp_path, expected_matrix_tsv=expected_mat_tsv)
        if not xlsx_ver["passed"]:
            raise ExportError("generated workbook failed self-verification: " + "; ".join(xlsx_ver["problems"]))
        os.replace(tmp_path, out_path_res)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    return {
        "xlsx_path": str(out_path_res),
        "xlsx_sha256": sha256_file(out_path_res),
        "bytes": out_path_res.stat().st_size,
        "sheets": [name for name, _, _, _ in sheets],
        "xlsx_verification": xlsx_ver,
        "run_manifest_sha256": sha256_file(run_dir_res / "run_manifest.json"),
    }


def _extract_cell_text(cell_el: ET.Element) -> str:
    ctype = cell_el.attrib.get("t", "")
    if ctype == "inlineStr":
        t_el = cell_el.find(f"{{{_MAIN_NS}}}is/{{{_MAIN_NS}}}t")
        return "" if t_el is None or t_el.text is None else t_el.text
    v_el = cell_el.find(f"{{{_MAIN_NS}}}v")
    return "" if v_el is None or v_el.text is None else v_el.text


def verify_xlsx(xlsx_path: Path, *, expected_matrix_tsv: Path | None = None) -> dict[str, Any]:
    """Verify OOXML structure, frozen headers, sheet content, and optional integrated matrix parity."""
    xlsx_path = Path(xlsx_path)
    problems: list[str] = []
    sheet_names: list[str] = []
    if not xlsx_path.is_file():
        return {"xlsx": str(xlsx_path), "passed": False, "problems": [f"workbook missing: {xlsx_path}"], "sheets": []}

    try:
        with zipfile.ZipFile(xlsx_path, mode="r") as zf:
            names = set(zf.namelist())
            if len(names) != len(zf.namelist()):
                problems.append("duplicate OOXML part names")
            for req in ("[Content_Types].xml", "_rels/.rels", "xl/workbook.xml", "xl/_rels/workbook.xml.rels", "xl/styles.xml"):
                if req not in names:
                    problems.append(f"missing required OOXML part: {req}")
            if problems:
                return {"xlsx": str(xlsx_path), "passed": False, "problems": problems, "sheets": []}

            if _relationship_content_type(zf) != _PACKAGE_REL_CONTENT_TYPE:
                problems.append("invalid OOXML package content type for .rels parts")
            ET.fromstring(zf.read("_rels/.rels"))
            ET.fromstring(zf.read("xl/styles.xml"))
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            rel_map = {
                el.attrib.get("Id", ""): el.attrib.get("Target", "")
                for el in rels_root
            }

            sheet_targets: dict[str, str] = {}
            for s_el in wb_root.findall(f".//{{{_MAIN_NS}}}sheet"):
                sname = s_el.attrib.get("name", "")
                rid = s_el.attrib.get(f"{{{_REL_NS}}}id", "")
                target = rel_map.get(rid, "")
                part = target if target.startswith("xl/") else f"xl/{target.lstrip('/')}"
                sheet_names.append(sname)
                sheet_targets[sname] = part
                if part not in names:
                    problems.append(f"missing worksheet XML for {sname!r}: {part}")
                    continue
                ws_root = ET.fromstring(zf.read(part))
                pane = ws_root.find(f".//{{{_MAIN_NS}}}pane")
                if pane is None or pane.attrib.get("state") != "frozen" or pane.attrib.get("ySplit") != "1":
                    problems.append(f"worksheet {sname!r} missing frozen header row pane")
                rows = ws_root.findall(f".//{{{_MAIN_NS}}}sheetData/{{{_MAIN_NS}}}row")
                if not rows:
                    problems.append(f"worksheet {sname!r} has no rows")

            if expected_matrix_tsv is not None:
                if "Integrated_Matrix" not in sheet_targets:
                    problems.append("missing expected Integrated_Matrix worksheet")
                else:
                    ws_root = ET.fromstring(zf.read(sheet_targets["Integrated_Matrix"]))
                    parsed_rows = [
                        [_extract_cell_text(c) for c in row.findall(f"{{{_MAIN_NS}}}c")]
                        for row in ws_root.findall(f".//{{{_MAIN_NS}}}sheetData/{{{_MAIN_NS}}}row")
                    ]
                    with Path(expected_matrix_tsv).open("r", encoding="utf-8", newline="") as handle:
                        exp_rows = list(csv.reader(handle, delimiter="\t"))
                    if len(parsed_rows) != len(exp_rows):
                        problems.append(
                            f"Integrated_Matrix row count mismatch: workbook={len(parsed_rows)}, tsv={len(exp_rows)}"
                        )
                    else:
                        for r_i, (got_r, exp_r) in enumerate(zip(parsed_rows, exp_rows)):
                            if got_r != exp_r:
                                problems.append(f"Integrated_Matrix row {r_i + 1} content mismatch against TSV")
                                break

            return {
                "xlsx": str(xlsx_path),
                "passed": not problems,
                "problems": problems,
                "sheets": sheet_names,
                "sheet_count": len(sheet_names),
            }
    except (OSError, zipfile.BadZipFile, ET.ParseError) as exc:
        return {"xlsx": str(xlsx_path), "passed": False, "problems": [f"unreadable OOXML workbook: {exc}"], "sheets": sheet_names}
