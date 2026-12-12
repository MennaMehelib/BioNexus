"""Stage S8: read-only HTML report rendering, hash-manifested ZIP export, and bundle verification."""

from __future__ import annotations

import csv
import hashlib
import html
import json
import os
import stat
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from ..provenance import sha256_file
from .project import verify_run
from ..web_brand import FAVICON, WORDMARK
from .run_presentation import describe_run, outcome_heading

BUNDLE_SCHEMA = "bionexus.export_bundle.v1"
FIXED_ZIP_TIME = (2020, 1, 1, 0, 0, 0)


class ExportError(Exception):
    """Fail-closed export, HTML rendering, or bundle policy refusal."""


def _verify_or_raise(run_dir: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise ExportError(f"run directory does not exist: {run_dir}")
    try:
        report = verify_run(run_dir)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise ExportError(f"run verification unreadable for {run_dir}: {exc}") from None
    if not report.get("passed"):
        problems = "; ".join(report.get("problems") or ["unknown verification failure"])
        raise ExportError(f"refusing export/render for unverified run {run_dir}: {problems}")
    return report


def _load_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _load_tsv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    if not path.is_file():
        return [], []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        headers = list(reader.fieldnames or [])
        rows = [dict(row) for row in reader]
    return headers, rows


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _state_badge(state: str) -> str:
    cls_map = {
        "compatible": "badge-ok",
        "compatible_with_warnings": "badge-warn",
        "requires_manual_review": "badge-review",
        "incompatible": "badge-bad",
        "admitted": "badge-ok",
        "excluded": "badge-bad",
    }
    css_cls = cls_map.get(state, "badge-neutral")
    return f'<span class="badge {css_cls}">{_esc(state)}</span>'


def _render_table(headers: list[str], rows: list[list[str]], empty_msg: str) -> str:
    if not rows:
        return f'<p class="muted">{_esc(empty_msg)}</p>'
    head_html = "".join(f"<th>{_esc(h)}</th>" for h in headers)
    body_rows = []
    for row in rows:
        cells = "".join(f"<td>{cell}</td>" for cell in row)
        body_rows.append(f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{head_html}</tr></thead><tbody>{''.join(body_rows)}</tbody></table>"


def render_html(run_dir: Path) -> str:
    """Verify ``run_dir`` and render a self-contained HTML5 report (strictly XSS-escaped)."""
    run_dir = Path(run_dir).resolve()
    verification = _verify_or_raise(run_dir)
    manifest_path = run_dir / "run_manifest.json"
    manifest = _load_json(manifest_path, {})
    manifest_sha = sha256_file(manifest_path)
    summary = manifest.get("summary") or {}
    study_runs = _load_json(run_dir / "study_runs.json", {})
    pairs = _load_json(run_dir / "compatibility.json", [])
    groups_doc = _load_json(run_dir / "groups.json", {})
    questions = _load_json(run_dir / "questions.json", [])
    excl_headers, excl_rows = _load_tsv(run_dir / "exclusions.tsv")
    report_md = (run_dir / "report.md").read_text(encoding="utf-8") if (run_dir / "report.md").is_file() else ""

    space = summary.get("space", "SP-T")
    mode = summary.get("mode", "assess")
    project_meta = manifest.get("project") or {}
    annotation = manifest.get("annotation") or {}
    inputs = manifest.get("inputs") or []

    outcome = describe_run(run_dir, summary, verification)
    counts = outcome.get("actual") or outcome.get("planned")
    count_text = (
        ("Planned: " if "planned" in outcome else "")
        + f"{counts['studies']} studies · {counts['samples']} samples · {counts['genes']} shared genes"
        if counts else ""
    )
    recovery = ""
    compatibility_outcome = "Eligible group found" if summary.get("planned_groups") else "No eligible group"
    if outcome["matrix"] == "Matrix blocked":
        question = next((q.get("question") for q in questions if q.get("question")), None)
        failed = groups_doc.get("failed") or []
        reason = failed[0].get("reason") if failed else None
        recovery = "No eligible multi-study group. " + (reason or question or "Review compatibility findings.")

    # Studies table
    study_rows: list[list[str]] = []
    for sid in sorted(study_runs):
        st = study_runs[sid]
        notes = "; ".join(
            r.get("decision_basis", "")
            for r in st.get("records", [])
            if r.get("outcome") in {"fail", "blocked", "out_of_scope", "need_fact", "need_decision"}
        )
        rep = st.get("representation") or ""
        if st.get("representation_class"):
            rep = f"{rep} ({st['representation_class']})"
        study_rows.append([
            f"<code>{_esc(sid)}</code>",
            _esc(rep),
            _state_badge(str(st.get("status", "unknown"))),
            _esc(len(st.get("retained_samples") or [])),
            _esc(st.get("canonical_genes", 0)),
            f'<code class="hash">{_esc((st.get("matrix_sha256") or "")[:16])}...</code>',
            _esc(notes or "Ready"),
        ])

    # Pairwise compatibility table
    pair_rows: list[list[str]] = []
    for item in pairs:
        pair_label = " | ".join(item.get("pair") or [])
        state = str(item.get("state", "unknown"))
        gate = "Open" if item.get("passes_integration_gate") else "Closed"
        j01 = item.get("j01_grades") or {}
        j01_text = (
            f"T={j01.get('T')}, Q={j01.get('Q')}, J={j01.get('J')}"
            if j01 else "-"
        )
        non_pass = [
            f"{r.get('check_id')}: {r.get('outcome')} ({r.get('decision_basis')})"
            for r in item.get("records", [])
            if r.get("outcome") != "pass"
        ]
        pair_rows.append([
            f"<code>{_esc(pair_label)}</code>",
            _state_badge(state),
            f"<code>{_esc(j01_text)}</code>",
            _esc(gate),
            _esc("; ".join(non_pass[:5]) if non_pass else "All checks passed"),
        ])

    # Groups table (planned vs integrated)
    group_rows: list[list[str]] = []
    integrated_by_id = {g.get("group_id"): g for g in (groups_doc.get("integrated") or [])}
    planned_groups = groups_doc.get("groups") or summary.get("planned_groups") or []
    for g in planned_groups:
        gid = g.get("group_id", "")
        integ = integrated_by_id.get(gid)
        v01 = "Not built (assess mode)" if mode == "assess" else (
            "PASS" if (integ and integ.get("validation_passed")) else "FAIL/Not built"
        )
        mat_sha = (integ or {}).get("matrix_sha256") or ""
        g_j01 = (integ or g).get("j01_grades") or {}
        g_j01_text = (
            f"T={g_j01.get('T')}, Q={g_j01.get('Q')}, J={g_j01.get('J')}"
            if g_j01 else "-"
        )
        group_rows.append([
            f"<code>{_esc(gid)}</code> ({_esc(g.get('role', ''))})",
            _esc(", ".join(g.get("studies") or [])),
            _esc(", ".join(g.get("common_tissues") or [])),
            _esc((integ or {}).get("integrated_samples", g.get("samples", 0))),
            _esc((integ or {}).get("shared_genes", g.get("shared_genes", 0))),
            f"<code>{_esc(g_j01_text)}</code>",
            _esc(v01),
            f'<code class="hash">{_esc(mat_sha[:16] + "..." if mat_sha else "-")}</code>',
        ])

    # Unlock questions table
    q_rows = [
        [
            _esc(q.get("rank")),
            f"<code>{_esc(q.get('study'))}</code>",
            _esc(q.get("rule_id")),
            _esc(q.get("question")),
            _esc(q.get("samples_unlocked", 0)),
        ]
        for q in questions[:50]
    ]

    # Exclusions table
    excl_table_rows = [[_esc(r.get(h, "")) for h in excl_headers] for r in excl_rows[:100]]

    # Collect limitations cleanly without duplication
    limitations: list[str] = []
    for g in groups_doc.get("integrated") or []:
        for lim in g.get("limitations") or []:
            if lim not in limitations:
                limitations.append(lim)
    for st in study_runs.values():
        for lim in st.get("limitations") or []:
            if lim not in limitations:
                limitations.append(lim)

    j03_dedup: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    j03_cat_status = "owner_approved_v1_active"
    for g in (groups_doc.get("integrated") or planned_groups):
        j03 = g.get("j03_limitations") or {}
        if j03.get("catalogue_validation_status"):
            j03_cat_status = str(j03["catalogue_validation_status"])
        for it in j03.get("items") or []:
            k = (str(it.get("code", "")), str(it.get("rule_id", "")), str(it.get("status", "")), str(it.get("reason", "")))
            j03_dedup[k] = it
    for p in pairs:
        j03 = p.get("j03_limitations") or {}
        if j03.get("catalogue_validation_status"):
            j03_cat_status = str(j03["catalogue_validation_status"])
        for it in j03.get("items") or []:
            k = (str(it.get("code", "")), str(it.get("rule_id", "")), str(it.get("status", "")), str(it.get("reason", "")))
            j03_dedup[k] = it
    j03_rows = [
        [
            f"<code>{_esc(j03_dedup[k].get('code'))}</code>",
            _esc(j03_dedup[k].get("category")),
            _esc(j03_dedup[k].get("rule_id")),
            _esc(j03_dedup[k].get("status")),
            _esc(j03_dedup[k].get("reason")),
        ]
        for k in sorted(j03_dedup)
    ]
    j03_html = (
        f'<p class="muted">J-03 L1&ndash;L6 catalogue validation status: '
        f'<code>{_esc(j03_cat_status)}</code></p>'
        + _render_table(["Code", "Category", "Rule", "Status", "Details"], j03_rows, "No structured J-03 limitations recorded.")
        if j03_rows
        else ""
    )

    lim_html = j03_html + (
        "<ul>" + "".join(f"<li>{_esc(lim)}</li>" for lim in limitations) + "</ul>"
        if limitations
        else '<p class="muted">No additional study or group limitations recorded.</p>'
    )

    input_rows = [
        [
            f"<code>{_esc(inp.get('study'))}</code>",
            _esc(Path(str(inp.get("matrix") or "")).name),
            f'<code class="hash">{_esc(inp.get("matrix_sha256"))}</code>',
            _esc(Path(str(inp.get("metadata") or "")).name if inp.get("metadata") else "-"),
            f'<code class="hash">{_esc(inp.get("metadata_sha256") or "-")}</code>',
        ]
        for inp in inputs
    ]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioNexus Verification &amp; Compatibility Report</title>
{FAVICON}
<style>
  :root {{
    --bg: #f6f9fb; --card: #ffffff; --text: #162333; --muted: #5a6c80;
    --border: #dce6ee; --accent: #0f766e; --blue: #0284c7; --ok-bg: #e7f6ee; --ok-fg: #146c43;
    --warn-bg: #fef5e2; --warn-fg: #92560a; --rev-bg: #e8f4fc; --rev-fg: #0c5d88;
    --bad-bg: #fdeaea; --bad-fg: #9f2626;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
         background: var(--bg); color: var(--text); line-height: 1.55; }}
  .wrap {{ max-width: 1160px; margin: 0 auto; padding: 26px 24px 40px; }}
  header {{ background: var(--card); border: 1px solid var(--border); border-top: 4px solid var(--accent);
            padding: 22px 26px; border-radius: 14px; margin-bottom: 18px; }}
  .report-brand {{ display:flex; align-items:center; gap:10px; margin-bottom:16px; }}
  .brand-symbol {{ display:inline-flex; width:36px; height:36px; }}
  .brand-symbol svg {{ width:100%; height:100%; }}
  .brand-title {{ font-size:1.15rem; letter-spacing:-.03em; }}
  header h1 {{ margin: 0 0 6px 0; font-size: 1.48rem; color: #0f2942; }}
  header p {{ margin: 0; color: var(--muted); font-size: 0.92rem; }}
  .hero-outcome {{ background: var(--card); border: 1px solid var(--border); border-left: 5px solid var(--accent);
                   border-radius: 14px; padding: 20px 24px; margin-bottom: 18px; }}
  .hero-outcome h2 {{ margin: 0 0 6px 0; font-size: 1.35rem; color: #0f2942; border: 0; padding: 0; }}
  .status-strip {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
                   gap: 10px; margin-top: 14px; }}
  .status-cell {{ background: #f8fbfd; border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }}
  .status-cell .lbl {{ font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); font-weight: 600; }}
  .status-cell .val {{ font-size: 1.02rem; font-weight: 700; color: #0f2942; margin-top: 2px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
           gap: 12px; margin-bottom: 18px; }}
  .kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px;
          padding: 13px 15px; }}
  .kpi .label {{ font-size: 0.75rem; text-transform: uppercase; color: var(--muted);
                 letter-spacing: 0.04em; font-weight: 600; }}
  .kpi .val {{ font-size: 1.32rem; font-weight: 700; margin-top: 3px; color: #0f2942; }}
  section, details.card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px;
              padding: 18px 20px; margin-bottom: 16px; overflow-x: auto; }}
  details.card summary {{ cursor: pointer; font-weight: 700; font-size: 1.02rem; color: #0f2942; }}
  h2 {{ margin: 0 0 12px 0; font-size: 1.08rem; color: #0f2942; border-bottom: 1px solid var(--border);
        padding-bottom: 6px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.89rem; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #edf2f7; vertical-align: top; }}
  th {{ font-weight: 600; color: var(--muted); font-size: 0.78rem; text-transform: uppercase; }}
  code {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.84em; background: #f2f6fa; padding: 1px 4px; border-radius: 4px; }}
  .hash {{ word-break: break-all; }}
  .badge {{ display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 0.78rem;
            font-weight: 600; white-space: nowrap; }}
  .badge-ok {{ background: var(--ok-bg); color: var(--ok-fg); }}
  .badge-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
  .badge-review {{ background: var(--rev-bg); color: var(--rev-fg); }}
  .badge-bad {{ background: var(--bad-bg); color: var(--bad-fg); }}
  .badge-neutral {{ background: #e5e7eb; color: #374151; }}
  .muted {{ color: var(--muted); font-size: 0.91rem; }}
  pre {{ background: #f4f7fa; padding: 14px; border-radius: 8px; overflow-x: auto; font-size: 0.83rem; border: 1px solid var(--border); }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="report-brand">{WORDMARK}</div>
    <h1>BioNexus Compatibility &amp; Integration Report</h1>
    <p>Verified read-only scientific summary &middot; Mode: <strong>{_esc(mode)}</strong>
       &middot; Target Space: <strong>{_esc(space)}</strong>
       &middot; Data class: <strong>{_esc(project_meta.get('data_class', 'unspecified'))}</strong>
       &middot; Intended-Use Scope: <strong>Exploratory Analysis &amp; Pattern Discovery</strong></p>
  </header>

  <div class="hero-outcome" style="border-left-color:{'#0f766e' if outcome['validation'] == 'PASS' else '#A96B18'}">
    <h2>{_esc(outcome_heading(outcome))}{f' &middot; {_esc(count_text)}' if outcome.get("actual") and count_text else ''}</h2>
    {f'<p><strong>Planned:</strong> {_esc(count_text.replace("Planned: ", ""))}</p>' if "planned" in outcome and count_text else ''}
    {f'<p>{_esc(recovery)}</p>' if recovery else ''}
    <div class="status-strip">
      <div class="status-cell"><div class="lbl">Compatibility outcome</div><div class="val">{_esc(compatibility_outcome)}</div></div>
      <div class="status-cell"><div class="lbl">Integration execution</div><div class="val">{_esc(outcome["execution"])}</div></div>
      <div class="status-cell"><div class="lbl">Matrix outcome</div><div class="val">{_esc(outcome["matrix"])}</div></div>
      <div class="status-cell"><div class="lbl">Matrix validation</div><div class="val">{_esc(outcome["validation"])}</div></div>
      <div class="status-cell"><div class="lbl">Export availability</div><div class="val">{_esc("Unavailable" if outcome["validation"] == "FAIL" or (outcome["matrix"] == "Matrix built" and outcome["validation"] != "PASS") else "Run outputs available")}</div></div>
      <div class="status-cell"><div class="lbl">Run-file verification</div><div class="val">{_esc(outcome["verification"])} ({_esc(verification.get('outputs_checked', 0))} files)</div></div>
    </div>
    <p class="muted" style="margin:12px 0 0;">Exploratory Analysis &amp; Pattern Discovery only; technical compatibility and matrix creation do not imply pooled differential expression, clinical prediction, or meta-analysis validity. <a href="#limitations">Review warnings &amp; limitations</a></p>
  </div>

  <div class="grid">
    <div class="kpi"><div class="label">Studies Uploaded</div><div class="val">{_esc(summary.get('studies_uploaded', 0))}</div></div>
    <div class="kpi"><div class="label">Studies Admitted</div><div class="val">{_esc(len(summary.get('studies_admitted') or []))}</div></div>
    <div class="kpi"><div class="label">Studies Excluded</div><div class="val">{_esc(len(summary.get('studies_excluded') or []))}</div></div>
    <div class="kpi"><div class="label">Planned Groups</div><div class="val">{_esc(len(summary.get('planned_groups') or []))}</div></div>
    <div class="kpi"><div class="label">Integrated Groups</div><div class="val">{_esc(len(summary.get('groups') or []))}</div></div>
    <div class="kpi"><div class="label">Unlock Questions</div><div class="val">{_esc(summary.get('questions', len(questions)))}</div></div>
  </div>

  <section id="limitations">
    <h2>Warnings &amp; Scientific Limitations</h2>
    {lim_html}
  </section>

  <section>
    <h2>1. Studies</h2>
    {_render_table(['Study', 'Representation', 'Status', 'Samples', 'Genes', 'Matrix SHA-256', 'Notes'], study_rows, 'No studies in run.')}
  </section>

  <section>
    <h2>2. Pairwise Compatibility (J-04 &amp; J-01)</h2>
    {_render_table(['Pair', 'State', 'J-01 (T / Q / J)', 'Integration Gate', 'Key Findings'], pair_rows, 'No admitted study pairs to compare.')}
  </section>

  <section>
    <h2>3. Groups &amp; V-01 Validation</h2>
    {_render_table(['Group', 'Studies', 'Common Tissues', 'Samples', 'Shared Genes', 'J-01 (T / Q / J)', 'V-01 Validation', 'Integrated Matrix SHA-256'], group_rows, 'No valid integration group planned or built.')}
  </section>

  <section>
    <h2>4. Ranked Unlock Questions</h2>
    {_render_table(['Rank', 'Study / Pair', 'Rule', 'Question', 'Samples Unlocked'], q_rows, 'No open unlock questions.')}
  </section>

  <details class="card">
    <summary>Technical Details &middot; Exclusions ({_esc(len(excl_rows))} total)</summary>
    <div style="margin-top:12px;">{_render_table(excl_headers, excl_table_rows, 'No exclusions recorded.')}</div>
  </details>

  <details class="card">
    <summary>Technical Details &middot; Input Pins &amp; SHA-256 Provenance</summary>
    <p class="muted" style="margin-top:10px;">Annotation release: <code>{_esc(annotation.get('release'))}</code> &middot;
       Annotation SHA-256: <code class="hash">{_esc(annotation.get('sha256'))}</code><br>
       Run Manifest SHA-256: <code class="hash">{_esc(manifest_sha)}</code></p>
    {_render_table(['Study', 'Matrix File', 'Matrix SHA-256', 'Metadata File', 'Metadata SHA-256'], input_rows, 'No pinned inputs listed.')}
  </details>

  <details class="card">
    <summary>Technical Details &middot; Markdown Report (report.md)</summary>
    <pre style="margin-top:12px;">{_esc(report_md)}</pre>
  </details>
</div>
</body>
</html>
"""


def _is_symlink_or_junction(path: Path) -> bool:
    """Return True if path is a POSIX/Windows symlink or an NTFS directory junction/reparse point."""
    try:
        if path.is_symlink():
            return True
        isjunction = getattr(os.path, "isjunction", None)
        if callable(isjunction) and isjunction(path):
            return True
        st = os.lstat(path)
    except OSError:
        return False
    attrs = getattr(st, "st_file_attributes", 0)
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    if attrs & reparse_attr:
        return True
    if getattr(st, "st_reparse_tag", 0) != 0:
        return True
    return False


def _validate_rel_member(rel: str) -> None:
    if not rel or "\\" in rel or rel.startswith("/"):
        raise ExportError(f"unsafe bundle member path: {rel!r}")
    parts = PurePosixPath(rel).parts
    if any(p in {"", ".", ".."} for p in parts) or ":" in parts[0]:
        raise ExportError(f"unsafe bundle member path segments: {rel!r}")


def _write_zip_entry(zf: zipfile.ZipFile, arcname: str, data: bytes) -> dict[str, Any]:
    _validate_rel_member(arcname)
    info = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    zf.writestr(info, data)
    return {
        "path": arcname,
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
    }


def export_bundle(run_dir: Path, out_path: Path) -> dict[str, Any]:
    """Verify ``run_dir``, embed ``report.html`` and ``bundle_manifest.json``, and atomically write a ZIP bundle."""
    run_dir_raw = Path(run_dir)
    out_path_raw = Path(out_path)
    if _is_symlink_or_junction(run_dir_raw):
        raise ExportError(f"refusing symlink or directory junction as run directory: {run_dir_raw}")
    if _is_symlink_or_junction(out_path_raw) or _is_symlink_or_junction(out_path_raw.parent):
        raise ExportError(f"refusing symlink or directory junction in export output path: {out_path_raw}")

    run_dir_res = run_dir_raw.resolve()
    out_path_res = out_path_raw.resolve()

    if run_dir_res == out_path_res or run_dir_res in out_path_res.parents:
        raise ExportError("refusing to write export bundle inside the run directory")
    if out_path_raw.exists() or out_path_res.exists():
        raise ExportError(f"refusing to overwrite existing bundle: {out_path_res}")

    verification = _verify_or_raise(run_dir_res)
    html_bytes = render_html(run_dir_res).encode("utf-8")

    files: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(run_dir_res, followlinks=False):
        dp = Path(dirpath)
        for dname in sorted(dirnames):
            dpath = dp / dname
            if _is_symlink_or_junction(dpath):
                raise ExportError(f"refusing symlink or directory junction inside run directory: {dpath}")
        for fname in sorted(filenames):
            fpath = dp / fname
            if _is_symlink_or_junction(fpath):
                raise ExportError(f"refusing symlink or directory junction inside run directory: {fpath}")
            if not fpath.resolve().is_relative_to(run_dir_res):
                raise ExportError(f"refusing path escaping run directory: {fpath}")
            rel = fpath.relative_to(run_dir_res).as_posix()
            _validate_rel_member(rel)
            if rel in {"report.html", "bundle_manifest.json"}:
                raise ExportError(f"run directory already contains reserved bundle file: {rel}")
            files.append((rel, fpath))
    files.sort(key=lambda item: item[0])

    run_manifest_sha = sha256_file(run_dir_res / "run_manifest.json")
    out_path_res.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".bionexus_bundle_", suffix=".tmp", dir=str(out_path_res.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        members: list[dict[str, Any]] = []
        with zipfile.ZipFile(tmp_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel, file_path in files:
                members.append(_write_zip_entry(zf, rel, file_path.read_bytes()))
            members.append(_write_zip_entry(zf, "report.html", html_bytes))
            members.sort(key=lambda item: item["path"])
            bundle_manifest = {
                "schema_version": BUNDLE_SCHEMA,
                "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "run_manifest_sha256": run_manifest_sha,
                "member_count": len(members),
                "members": members,
            }
            manifest_bytes = json.dumps(bundle_manifest, indent=2, sort_keys=True).encode("utf-8")
            _write_zip_entry(zf, "bundle_manifest.json", manifest_bytes)
        os.replace(tmp_path, out_path_res)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    return {
        "bundle_path": str(out_path_res),
        "bundle_sha256": sha256_file(out_path_res),
        "member_count": len(members) + 1,
        "run_manifest_sha256": run_manifest_sha,
        "run_verification": verification,
    }


def _is_unsafe_zip_info(info: zipfile.ZipInfo) -> bool:
    name = info.filename
    if not name or "\\" in name or name.startswith("/"):
        return True
    parts = PurePosixPath(name).parts
    if any(p in {"", ".", ".."} for p in parts) or ":" in parts[0]:
        return True
    mode = (info.external_attr >> 16) & 0o170000
    if mode == 0o120000:
        return True
    return False


def verify_bundle(bundle_path: Path) -> dict[str, Any]:
    """Re-verify every member hash, byte count, archive path safety, and run manifest binding."""
    bundle_path = Path(bundle_path)
    problems: list[str] = []
    if not bundle_path.is_file():
        return {
            "bundle": str(bundle_path),
            "passed": False,
            "problems": [f"bundle file not found: {bundle_path}"],
            "members_checked": 0,
            "run_manifest_sha256": None,
        }

    try:
        with zipfile.ZipFile(bundle_path, mode="r") as zf:
            infos = zf.infolist()
            seen_names: set[str] = set()
            by_name: dict[str, zipfile.ZipInfo] = {}
            for info in infos:
                if info.is_dir():
                    problems.append(f"unexpected directory entry in bundle: {info.filename!r}")
                    continue
                if _is_unsafe_zip_info(info):
                    problems.append(f"unsafe bundle entry rejected: {info.filename!r}")
                    continue
                if info.filename in seen_names:
                    problems.append(f"duplicate bundle entry: {info.filename!r}")
                    continue
                seen_names.add(info.filename)
                by_name[info.filename] = info

            if "bundle_manifest.json" not in by_name:
                problems.append("missing bundle_manifest.json")
                return {
                    "bundle": str(bundle_path),
                    "passed": False,
                    "problems": problems,
                    "members_checked": 0,
                    "run_manifest_sha256": None,
                }

            try:
                bm = json.loads(zf.read("bundle_manifest.json").decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                problems.append(f"corrupt bundle_manifest.json: {exc}")
                return {
                    "bundle": str(bundle_path),
                    "passed": False,
                    "problems": problems,
                    "members_checked": 0,
                    "run_manifest_sha256": None,
                }

            if bm.get("schema_version") != BUNDLE_SCHEMA:
                problems.append(f"unsupported bundle_manifest schema_version: {bm.get('schema_version')!r}")

            listed = bm.get("members")
            if not isinstance(listed, list):
                problems.append("bundle_manifest.members must be a list")
                listed = []
            if bm.get("member_count") != len(listed):
                problems.append(
                    f"member_count mismatch: manifest declares {bm.get('member_count')}, listed {len(listed)}"
                )

            listed_names: set[str] = set()
            checked = 0
            member_hashes: dict[str, str] = {}
            for entry in listed:
                if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                    problems.append("invalid member entry in bundle_manifest.json")
                    continue
                rel = entry["path"]
                if rel in listed_names:
                    problems.append(f"duplicate manifest entry: {rel}")
                    continue
                listed_names.add(rel)
                if rel not in by_name:
                    problems.append(f"missing member in bundle: {rel}")
                    continue
                data = zf.read(rel)
                digest = hashlib.sha256(data).hexdigest()
                member_hashes[rel] = digest
                checked += 1
                if digest != entry.get("sha256"):
                    problems.append(f"member SHA-256 mismatch: {rel}")
                if len(data) != entry.get("bytes"):
                    problems.append(f"member byte-size mismatch: {rel}")

            extra = sorted(seen_names - listed_names - {"bundle_manifest.json"})
            for name in extra:
                problems.append(f"unlisted extra member in bundle: {name}")

            expected_rm_sha = bm.get("run_manifest_sha256")
            if "run_manifest.json" not in by_name:
                problems.append("missing run_manifest.json")
            elif member_hashes.get("run_manifest.json") != expected_rm_sha:
                problems.append("run_manifest.json SHA-256 mismatch against bundle_manifest.json")
            else:
                try:
                    rm = json.loads(zf.read("run_manifest.json").decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    problems.append(f"corrupt run_manifest.json: {exc}")
                else:
                    for out_name, out_sha in (rm.get("outputs") or {}).items():
                        if out_name not in member_hashes:
                            problems.append(f"missing run output inside bundle: {out_name}")
                        elif member_hashes[out_name] != out_sha:
                            problems.append(f"run output SHA-256 mismatch inside bundle: {out_name}")

            return {
                "bundle": str(bundle_path),
                "passed": not problems,
                "problems": problems,
                "members_checked": checked,
                "run_manifest_sha256": expected_rm_sha if isinstance(expected_rm_sha, str) else None,
            }
    except (OSError, zipfile.BadZipFile) as exc:
        return {
            "bundle": str(bundle_path),
            "passed": False,
            "problems": [f"invalid or unreadable zip archive: {exc}"],
            "members_checked": 0,
            "run_manifest_sha256": None,
        }
