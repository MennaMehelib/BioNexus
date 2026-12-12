"""Scientific flowchart topology, phase groupings, and bilingual educational annotations."""

from html import escape
import json

from .web_flowchart_content import IMPLEMENTATION_SUMMARY, NODE_OVERRIDES, STAGE_LEARNING
from .web_workflow import STAGES

# id: (shape, existing lesson, short label, node-specific explanation)
NODES = {
    "input": ("io", "inputs", "Study files + reference", "Matrices and study-specific metadata enter alongside a pinned human annotation."),
    "pin": ("process", "inputs", "Pin original bytes", "The web service records SHA-256 before using originals in a project. Replacement updates the active reference."),
    "source": ("decision", "evidence", "Source lookup requested?", "Discovery is optional and user-triggered. A regular run does not perform a general source lookup."),
    "lookup": ("process", "evidence", "Check source evidence", "Compare authoritative candidate bytes with the uploaded matrix. Conflicting labels or no unambiguous SHA-256 match do not prove the representation."),
    "conflict": ("decision", "evidence", "Verified mismatch?", "The user can keep the declaration or confirm the supported scale. Confirmation preserves the original declaration and reruns assessment. An uncertain result remains evidence for review."),
    "review": ("process", "evidence", "Keep or confirm scale", "Keeping preserves the flagged contradiction. Confirming pins the supported representation and requests reassessment. When evidence is uncertain there is no confirmation proposal."),
    "project": ("decision", "inputs", "Pinned inputs usable?", "load_project checks project structure and pins. Bad or missing required project inputs can prevent the run. Target-specific parsers also check table readability."),
    "target": ("decision", "prepare", "Which target space?", "The selected space dispatches to one preparation function. These are alternative routes."),
    "spc": ("process", "prepare", "SP-C · exact counts", "Validate the raw integer count path, preserving exact int64. No closure or group log transformation."),
    "spp": ("process", "prepare", "SP-P · linear CPM", "Prepare supported counts, estimated counts or CPM. A group of all R1 studies is rejected in this space."),
    "spt": ("process", "prepare", "SP-T · TPM path", "Prepare TPM or eligible length-normalized inputs under T-02. The unknown scale path records an exploratory limitation when allowed."),
    "admit": ("decision", "prepare", "Study admitted?", "The selected preparation branch parses the matrix and checks sample IDs and metadata, representation, values and annotation mapping. It can retain a subset, request evidence or exclude a study."),
    "exclude": ("io", "prepare", "Study exclusions", "A failed admission is reported in study records and exclusions.tsv. Pair assessment continues on admitted studies."),
    "pairs": ("process", "pairs", "Assess pair using T / Q / J", "T, Q and J are recorded separately. Consider common tissue, shared identifiers, method evidence, confounding and limitations."),
    "gate": ("decision", "pairs", "Pair opens the gate?", "Compatible and compatible with warnings supply an edge. Manual review and incompatible do not. Unknown evidence is evaluated under the applicable policy."),
    "evidence": ("io", "pairs", "Findings and questions", "Pair records, limitations and questions are retained whether the gate opens or closes. A closed edge does not remove unrelated eligible pairs."),
    "groups": ("process", "plan", "Plan eligible subsets", "Use open edges to find all-pairs-compatible groups. Require a shared tissue and genes across each group and apply the space-specific group checks."),
    "eligible": ("decision", "plan", "Any eligible group?", "Only eligible groups enter the integration loop. A no-group run can still write findings. An excluded study can coexist with an eligible group."),
    "mode": ("decision", "plan", "Assessment or integration?", "This branch checks the explicit mode. Assessment writes plans and findings. Integration repeats preparation and planning before building."),
    "planout": ("io", "plan", "Findings, no matrix", "The run can contain compatibility.json, groups.json, questions.json, exclusions.tsv and report.md. Planned dimensions are not written matrix dimensions."),
    "build": ("process", "build", "Intersect and join", "Keep sorted shared genes and samples from common tissues. Qualify sample IDs by study. Apply the shared log offset only for SP-T and SP-P. Batch correction stays gated."),
    "artifact": ("io", "build", "Write candidate matrix", "integrate_group writes the matrix, presence table and sample ledger before running V-01. A candidate file alone is not proof of successful integration."),
    "v01": ("decision", "validate", "V-01 passed?", "Recompute and re-read the matrix. Check values, order, presence and identifiers. A failure writes validation.json and aborts that execution request. A missing verdict is not a pass."),
    "failed": ("io", "validate", "Report failure", "Project errors can prevent a run. V-01 failures are recorded separately and returned as V01_FAILED. The failed attempt does not become a verified published matrix."),
    "manifest": ("io", "verify", "Write run manifest", "Record the hashes of run artifacts and link the pinned inputs. This happens for a completed assessment as well as a completed integration."),
    "verify": ("decision", "verify", "Run files verified?", "Verify run and group outputs and applicable input pins. An expected file missing or changed blocks verified downloads, even if matrix validation previously passed."),
    "available": ("decision", "validate", "Matrix outcome?", "After run verification, describe_run checks the primary matrix artifact and reads its validation record. An assessment has no matrix. A readable matrix without a V-01 pass is not validated."),
    "reports": ("io", "export", "Findings only", "A verified assessment or blocked run can provide findings and supporting evidence without an integrated matrix."),
    "blocked": ("io", "verify", "Downloads unavailable", "A failed file check withholds the verified artifact inventory. A built matrix without a V-01 pass also prevents export generation. Review the reported status before retrying."),
    "export": ("decision", "export", "Generate XLSX or ZIP?", "The user chooses a format. Readiness is not a receipt. Viewing HTML and downloading existing run files are distinct from creating a workbook or ZIP."),
    "ready": ("io", "export", "No export generated", "Use the Generate control to request a file. The run’s verification alone says nothing about a newly generated archive."),
    "make": ("process", "export", "Generate or check cache", "Generate from the current verified run, or check the pinned cached export. XLSX and ZIP use different format-specific verifiers."),
    "check": ("decision", "export", "Export check passed?", "The workbook checks its OOXML structure and matrix parity when applicable. The ZIP checks the bundle manifest and member files. A failed attempt does not supply a new verified receipt."),
    "download": ("io", "export", "Verified download", "A verified artifact can be downloaded. Existing ZIPs can also be checked offline as a separate action."),
    "exportfail": ("io", "export", "Export failed", "Report the generation or format-verification failure. Retry only from an eligible verified run."),
}

# Layout is separate from semantics. Rows are left-to-right and time runs down.
DETAIL = (
    ("", "input", ""), ("", "pin", ""), ("", "source", ""),
    ("lookup", "", ""), ("conflict", "", ""), ("review", "", ""),
    ("failed", "project", ""), ("", "target", ""), ("spc", "spp", "spt"),
    ("exclude", "admit", ""), ("", "pairs", ""), ("evidence", "gate", ""),
    ("", "groups", ""), ("planout", "eligible", ""), ("", "mode", ""),
    ("", "build", ""), ("", "artifact", ""), ("", "v01", ""),
    ("", "manifest", ""), ("blocked", "verify", ""), ("reports", "available", ""),
    ("ready", "export", ""),
    ("", "make", ""), ("exportfail", "check", ""), ("", "download", ""),
)
OVERVIEW = (
    ("", "input", ""), ("", "pin", ""), ("", "target", ""), ("spc", "spp", "spt"),
    ("", "pairs", ""), ("planout", "eligible", ""), ("", "mode", ""),
    ("", "build", ""), ("failed", "v01", ""), ("blocked", "verify", ""),
    ("", "export", ""), ("exportfail", "check", ""), ("", "download", ""),
)

# Logical phase groupings: (start_row, end_row_inclusive, label)
DETAIL_GROUPS = (
    (0, 6, "Phase 1 · Input Pinning & Source Evidence"),
    (7, 9, "Phase 2 · Target Space Dispatch & Study Prep"),
    (10, 14, "Phase 3 · Pairwise Compatibility (T / Q / J) & Group Plan"),
    (15, 17, "Phase 4 · Matrix Integration & V-01 Validation"),
    (18, 24, "Phase 5 · Run Verification & Verified Exports"),
)
OVERVIEW_GROUPS = (
    (0, 1, "Phase 1 · Input Pinning"),
    (2, 3, "Phase 2 · Space Dispatch & Prep"),
    (4, 6, "Phase 3 · Compatibility & Planning"),
    (7, 8, "Phase 4 · Integration & V-01"),
    (9, 12, "Phase 5 · Verification & Exports"),
)

# source, destination, label, optional bypass lane for edges spanning rows
EDGES = (
    ("input", "pin", "", ""), ("pin", "source", "", ""),
    ("source", "lookup", "Yes", ""), ("lookup", "conflict", "Source result", ""),
    ("source", "project", "No", "right"), ("conflict", "review", "Yes", ""),
    ("conflict", "project", "No or uncertain", ""), ("review", "project", "After choice", ""),
    ("project", "failed", "No", ""), ("project", "target", "Yes", ""),
    ("target", "spc", "SP-C", ""), ("target", "spp", "SP-P", ""), ("target", "spt", "SP-T", ""),
    ("spc", "admit", "", ""), ("spp", "admit", "", ""), ("spt", "admit", "", ""),
    ("admit", "exclude", "No", ""), ("admit", "pairs", "Admitted", ""),
    ("exclude", "pairs", "Other studies", ""),
    ("pairs", "gate", "", ""), ("gate", "groups", "Open", ""), ("gate", "evidence", "Closed", ""),
    ("evidence", "groups", "Other open pairs", ""), ("groups", "eligible", "", ""),
    ("eligible", "planout", "No group", ""), ("eligible", "mode", "Eligible", ""),
    ("mode", "planout", "Assessment", ""), ("mode", "build", "Integrate", ""),
    ("planout", "manifest", "No matrix", "left"), ("build", "artifact", "", ""),
    ("artifact", "v01", "Candidate", ""), ("v01", "failed", "Fail", "right"),
    ("v01", "manifest", "Pass", ""), ("manifest", "verify", "", ""),
    ("verify", "blocked", "Fail", ""), ("verify", "available", "Pass", ""),
    ("available", "export", "Validated matrix", ""),
    ("available", "reports", "No matrix", ""), ("reports", "export", "", ""),
    ("available", "blocked", "V-01 incomplete", ""),
    ("export", "ready", "No", ""), ("export", "make", "Requested", ""),
    ("make", "check", "", ""), ("check", "exportfail", "Fail", ""),
    ("check", "download", "Pass", ""),
)
OVERVIEW_EDGES = (
    ("input", "pin", "", ""), ("pin", "target", "", ""),
    *(edge for edge in EDGES if edge[0] == "target"),
    ("spc", "pairs", "", ""), ("spp", "pairs", "", ""), ("spt", "pairs", "", ""),
    ("pairs", "eligible", "", ""), ("eligible", "planout", "No group", ""),
    ("eligible", "mode", "Eligible", ""), ("mode", "planout", "Assessment", ""),
    ("mode", "build", "Integrate", ""), ("planout", "verify", "Assessment files", "left"),
    ("build", "v01", "Candidate", ""), ("v01", "failed", "Fail", ""),
    ("v01", "verify", "Pass", ""), ("verify", "blocked", "Fail", ""),
    ("verify", "export", "Pass", ""), ("export", "check", "Requested", ""),
    ("check", "exportfail", "Fail", ""), ("check", "download", "Pass", ""),
)


def _diagram(mode, layout, edges):
    row_height = 108 if mode == "detail" else 98
    y_start = 66
    width = 1020
    groups = DETAIL_GROUPS if mode == "detail" else OVERVIEW_GROUPS
    positions = {
        key: (200 + column * 310, y_start + index * row_height)
        for index, row in enumerate(layout) for column, key in enumerate(row) if key
    }
    height = y_start + (len(layout) - 1) * row_height + 54

    group_bands = []
    for r0, r1, glabel in groups:
        top = y_start + r0 * row_height - 52
        bot = y_start + r1 * row_height + 40
        group_bands.append(
            f'<g class="flow-group"><rect x="52" y="{top}" width="916" height="{bot - top}" rx="12"/>'
            f'<text x="64" y="{top + 14}">{escape(glabel)}</text></g>'
        )

    paths = []
    for origin, destination, label, bypass in edges:
        x, y = positions[origin]
        dx, dy = positions[destination]
        if bypass:
            rail = 31 if bypass == "left" else width - 31
            sign = -1 if bypass == "left" else 1
            points = [(x + sign * 118, y), (rail, y), (rail, dy), (dx + sign * 118, dy)]
            label_x, label_y = rail, (y + dy) / 2
        elif y == dy:
            sign = 1 if dx > x else -1
            points = [(x + sign * 118, y), (dx - sign * 118, dy)]
            label_x, label_y = (x + dx) / 2, y - 16
        else:
            sign = 1 if dy > y else -1
            start, finish = y + sign * 34, dy - sign * 34
            mid = (start + finish) / 2
            points = [(x, start), (x, mid), (dx, mid), (dx, finish)]
            label_x, label_y = ((x + dx) / 2, mid - 10) if x != dx else (x + 47, mid + 3)
        path = "M" + " L".join(f"{px} {py}" for px, py in points)
        heading = f"{NODES[origin][2]} → {NODES[destination][2]}" + (f" · {label}" if label else "")
        edge = f"{origin}:{destination}"
        tag = ""
        if label:
            label_width = max(30, len(label) * 7 + 12)
            label_x = min(max(label_x, label_width / 2 + 5), width - label_width / 2 - 5)
            tag = (
                f'<rect class="flow-edge-label" x="{label_x - label_width / 2}" y="{label_y - 12}" '
                f'width="{label_width}" height="20" rx="6"/><text x="{label_x}" y="{label_y + 2}">{escape(label)}</text>'
            )
        paths.append(
            f'<g class="flow-edge" data-edge="{edge}" data-tone="neutral" tabindex="0" role="button" '
            f'aria-label="{escape(heading)}"><title>{escape(heading)}</title>'
            f'<path class="flow-edge-hit" d="{path}"/>'
            f'<path class="flow-edge-line" marker-end="url(#flow-arrow-{mode})" d="{path}"/>{tag}</g>'
        )

    shapes = []
    for key, (x, y) in positions.items():
        shape, _, title, _ = NODES[key]
        if shape == "decision":
            outline = '<polygon points="0,-34 118,0 0,34 -118,0"/>'
        elif shape == "io":
            outline = '<polygon points="-102,-34 118,-34 102,34 -118,34"/>'
        else:
            outline = '<rect x="-118" y="-34" width="236" height="68" rx="12"/>'
        words = title.split(" ")
        lines = [""]
        limit = 22 if shape == "decision" else 27
        for word in words:
            if lines[-1] and len(lines[-1]) + len(word) + 1 > limit:
                lines.append(word)
            else:
                lines[-1] = f"{lines[-1]} {word}".strip()
        tspans = "".join(
            f'<tspan x="0" dy="{0 if index == 0 else 17}">{escape(line)}</tspan>'
            for index, line in enumerate(lines)
        )
        shapes.append(
            f'<g class="flow-node flow-{shape}" data-node="{key}" transform="translate({x} {y})" '
            f'tabindex="0" role="button" aria-label="{escape(title)}"><title>{escape(title)}</title>'
            f'{outline}<text y="{5 - (len(lines) - 1) * 8.5}">{tspans}</text></g>'
        )
    hidden = ' hidden="hidden"' if mode == "detail" else ""
    return (
        f'<svg class="flow-svg" data-flow-mode="{mode}" viewBox="0 0 {width} {height}" '
        f'role="group" aria-label="{mode.capitalize()} execution graph"{hidden}>'
        f'<defs><marker id="flow-arrow-{mode}" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto">'
        '<path d="M0 0 L6 3 L0 6 Z" fill="context-stroke"/></marker></defs>'
        + "".join(group_bands) + "".join(paths) + "".join(shapes) + "</svg>"
    )


def _render_trace_details(trace: dict) -> str:
    mod_items = "".join(
        f"<li><code>{escape(mod)}</code>: {', '.join(f'<code>{escape(fn)}</code>' for fn in fns)}</li>"
        for mod, fns in trace["modules"]
    )
    rules_html = ", ".join(f"<code>{escape(r)}</code>" for r in trace["rules"])
    tests_html = ", ".join(f"<code>{escape(t)}</code>" for t in trace["tests"])
    arts_html = ", ".join(f"<code>{escape(a)}</code>" for a in trace["artifacts"])
    return (
        '<details class="tech">'
        "<summary>Technical implementation &amp; traceability</summary>"
        f"<ul class=\"flow-trace-list\"><li><strong>Source modules &amp; functions:</strong><ul>{mod_items}</ul></li>"
        f"<li><strong>Rules governed:</strong> {rules_html}</li>"
        f"<li><strong>Tests:</strong> {tests_html}</li>"
        f"<li><strong>Input / Output artifacts:</strong> {arts_html}</li></ul>"
        "</details>"
    )


def render_flowchart():
    stages = {stage[0]: stage for stage in STAGES}
    panels = []
    for key, (_, lesson, label, explanation) in NODES.items():
        edu = STAGE_LEARNING[lesson]
        ov = NODE_OVERRIDES.get(key, {})
        stage_tuple = stages[lesson]
        status_badge = ov.get("status_badge") or edu["implementation_status"]
        ar_note = ov.get("arabic_note", "")

        concepts_html = "".join(
            f"<li><strong>{escape(cname)}:</strong> {escape(cdesc)}</li>"
            for cname, cdesc in edu["concepts"]
        )
        outcomes_html = "".join(
            f'<div class="flow-outcome flow-outcome-{escape(tone)}">'
            f'<span class="flow-outcome-tag">{escape(olabel)}</span>'
            f'<div><strong>Cause:</strong> {escape(cause)}<br><strong>Next:</strong> {escape(nxt)}</div></div>'
            for olabel, tone, cause, nxt in edu["outcomes"]
        )
        viva_html = "".join(
            f'<div class="flow-viva-item">'
            f'<p class="flow-viva-q"><strong>Q:</strong> {escape(q)}</p>'
            f'<p class="flow-viva-a"><strong>Answer:</strong> {escape(ans)}</p>'
            f'<p class="flow-viva-cue" dir="rtl" lang="ar">تذكير سريع: {escape(cue)}</p></div>'
            for q, ans, cue in edu["viva_qa"]
        )

        panels.append(
            f'<article data-flow-explanation="{key}" class="flow-edu-card" {"hidden" if key != "input" else ""}>'
            f'<div class="flow-edu-head">'
            f'<div><span class="flow-stage-kicker">{escape(edu["title"])}</span><h4>{escape(label)}</h4></div>'
            f'<span class="flow-impl-badge">{escape(status_badge)}</span>'
            f'</div>'
            f'<p class="flow-node-lead">{escape(explanation)}</p>'
            f'<div class="flow-ar" dir="rtl" lang="ar">'
            f'<div class="flow-ar-title">A. ماذا يحدث في هذه الخطوة؟</div>'
            f'{f"<p class=flow-ar-focus>{escape(ar_note)}</p>" if ar_note else ""}'
            f'<p>{escape(edu["arabic_summary"])}</p>'
            f'</div>'
            f'<div class="flow-edu-grid">'
            f'<div class="flow-edu-box"><h5>B. Why does it happen?</h5><p>{escape(edu["why"])}</p>'
            f'<h5>C. What enters this stage?</h5><p>{escape(edu["inputs"])}</p></div>'
            f'<div class="flow-edu-box"><h5>D. How BioNexus performs it internally</h5><p>{escape(edu["internal"])}</p>'
            f'<h5>E. What comes out? (Planned vs Actual)</h5><p>{escape(edu["outputs"])}</p></div>'
            f'</div>'
            f'<details class="tech" open><summary>F. Scientific concepts &amp; G. Possible outcomes</summary>'
            f'<h5>Key Scientific Concepts</h5><ul class="flow-concepts-list">{concepts_html}</ul>'
            f'<h5>Possible Outcomes &amp; Branches</h5><div class="flow-outcomes-list">{outcomes_html}</div>'
            f'</details>'
            f'<details class="tech"><summary>H. Practical two-study example (illustrative)</summary>'
            f'<p>{escape(edu["example"])}</p></details>'
            f'<details class="tech"><summary>I. Graduation defense (Viva) questions &amp; answers</summary>'
            f'{viva_html}</details>'
            f'{_render_trace_details(edu["trace"])}'
            f'</article>'
        )

    status_strip = "".join(
        f'<div class="flow-status-item flow-status-{escape(tone)}">'
        f'<strong>{escape(title)}</strong><span>{escape(desc)}</span></div>'
        for title, tone, desc in IMPLEMENTATION_SUMMARY
    )
    edge_data = json.dumps({
        f"{a}:{b}": {"from": NODES[a][2], "next": NODES[b][2], "label": label, "node": b}
        for a, b, label, _ in (*EDGES, *OVERVIEW_EDGES)
    }, ensure_ascii=False).replace("<", "\\u003c")

    return (
        '<section class="scientific-flowchart" id="scientificFlowchart" aria-labelledby="scientificFlowTitle">'
        '<h3 id="scientificFlowTitle">Scientific Data Flowchart &amp; Defense Guide</h3>'
        '<p class="muted">Read top to bottom. Click or tap any shape or arrow (or drag to pan, zoom, or switch Overview / Detailed Flow) to inspect its bilingual explanation, internal Python logic, outcomes, example, and Viva Q&amp;A.</p>'
        f'<div class="flow-status-strip" aria-label="Implementation status summary">{status_strip}</div>'
        '<div class="flow-toolbar" aria-label="Diagram controls">'
        '<button class="outline sm" data-flow-control="overview" aria-pressed="true">Overview</button>'
        '<button class="outline sm" data-flow-control="detail" aria-pressed="false">Detailed Flow</button>'
        '<button class="outline sm" data-flow-control="minus" aria-label="Zoom out">&minus;</button>'
        '<button class="outline sm" data-flow-control="plus" aria-label="Zoom in">+</button>'
        '<span class="flow-zoom-readout" id="flowZoomReadout">100%</span>'
        '<button class="outline sm" data-flow-control="reset">Reset view</button></div>'
        '<p class="flow-context" id="flowContext" role="status"></p>'
        '<div class="flow-legend" aria-label="Flowchart legend">'
        '<span>&#9634; Process</span><span>&#9671; Decision</span><span>&#9649; Input or output</span>'
        '<span class="flow-selected">Active / Recorded route</span><span class="flow-warning">Warning or review</span>'
        '<span class="flow-blocked">Blocked or failed</span><span>Dashed &middot; skipped</span>'
        '<span>Neutral &middot; pending or unrecorded</span></div>'
        '<div class="flow-viewport" id="flowViewport" tabindex="0" role="region" aria-label="Scrollable and draggable flowchart">'
        f'{_diagram("overview", OVERVIEW, OVERVIEW_EDGES)}{_diagram("detail", DETAIL, EDGES)}</div>'
        '<div class="flow-reading" id="flowReading" tabindex="-1"><p id="flowSelection" role="status"></p>'
        f'{"".join(panels)}</div><script type="application/json" id="flowEdgeData">{edge_data}</script></section>'
    )
