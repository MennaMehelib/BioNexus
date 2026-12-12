"""Multi-page 8-layer interactive HTML/CSS/JS application for BioNexus."""

from __future__ import annotations

from .web_brand import FAVICON, WORDMARK
from .web_workflow import render_workflow_guide
from .web_flowchart import render_flowchart

HTML_APP = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioNexus — Bulk RNA-Seq Compatibility &amp; Integration</title>
__BIONEXUS_FAVICON__
<style>
  :root {
    --bg: #F6F9FB;
    --surface: #FFFFFF;
    --surface-soft: #F9FCFE;
    --ink: #122233;
    --muted: #526478;
    --line: #DCE6EE;
    --line-strong: #C6D5E2;
    --teal: #0F766E;
    --teal-soft: #E6F6F4;
    --teal-border: #B3E2DC;
    --blue: #0284C7;
    --blue-soft: #E8F5FC;
    --blue-border: #BCE0F5;
    --green: #15803D;
    --ok-bg: #E7F6EE;
    --ok-fg: #146C43;
    --ok-border: #B7E4CA;
    --warn-bg: #FEF6E4;
    --warn-fg: #92560A;
    --warn-border: #F5D99B;
    --rev-bg: #E8F4FC;
    --rev-fg: #0C5D88;
    --rev-border: #BEE0F5;
    --bad-bg: #FDEAEA;
    --bad-fg: #9F2626;
    --bad-border: #F3C2C2;
    --shadow-sm: 0 1px 3px rgba(18, 34, 51, 0.05);
    --shadow: 0 6px 20px rgba(18, 34, 51, 0.06);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif;
    background: var(--bg);
    color: var(--ink);
    line-height: 1.55;
    -webkit-font-smoothing: antialiased;
  }
  .app-shell { display: grid; grid-template-columns: 264px 1fr; min-height: 100vh; }
  @media (max-width: 980px) {
    .app-shell { grid-template-columns: 1fr; }
    .sidebar { position: static; height: auto; border-right: 0; border-bottom: 1px solid var(--line); }
  }

  /* Sidebar Navigation */
  .sidebar {
    background: var(--surface);
    border-right: 1px solid var(--line);
    padding: 20px 14px;
    display: flex;
    flex-direction: column;
    gap: 16px;
    position: sticky;
    top: 0;
    height: 100vh;
    overflow-y: auto;
  }
  .brand {
    display: flex; align-items: center; gap: 11px;
    padding: 4px 6px 14px; border-bottom: 1px solid var(--line);
  }
  .brand-mark {
    width: 36px; height: 36px; border-radius: 10px;
    background: linear-gradient(135deg, var(--teal), var(--blue));
    display: grid; place-items: center; color: #FFFFFF; font-weight: 800; font-size: 0.95rem;
    flex-shrink: 0;
  }
  .brand-title { font-size: 1rem; font-weight: 700; color: var(--ink); letter-spacing: -0.01em; }
  .brand-sub { font-size: 0.72rem; color: var(--muted); }

  .nav-group-label {
    font-size: 0.69rem; font-weight: 700; color: var(--muted);
    text-transform: uppercase; letter-spacing: 0.06em; padding: 0 8px;
  }
  .nav-list { display: flex; flex-direction: column; gap: 4px; }
  .nav-item {
    width: 100%; text-align: left; border: 1px solid transparent; border-radius: 10px;
    padding: 9px 10px; background: transparent; color: var(--muted); cursor: pointer;
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    font-size: 0.85rem; font-weight: 500; transition: all 0.14s ease;
  }
  .nav-item:hover { background: #F1F6FA; color: var(--ink); transform: none; filter: none; }
  .nav-item.active {
    background: var(--teal-soft);
    border-color: var(--teal-border);
    color: var(--teal);
    font-weight: 600;
  }
  .nav-left { display: flex; align-items: center; gap: 9px; min-width: 0; }
  .nav-num {
    width: 22px; height: 22px; border-radius: 6px; font-size: 0.72rem; font-weight: 700;
    display: grid; place-items: center; background: #EDF3F8; color: var(--muted); flex-shrink: 0;
  }
  .nav-item.active .nav-num { background: var(--teal); color: #FFFFFF; }
  .nav-dot { width: 8px; height: 8px; border-radius: 99px; background: #CFDCE8; flex-shrink: 0; }
  .nav-dot.done { background: var(--green); }
  .nav-dot.warn { background: #D98A1A; }
  .nav-dot.bad { background: #C93A3A; }

  .sidebar-footer {
    margin-top: auto; padding: 12px 10px 4px; border-top: 1px solid var(--line);
    font-size: 0.75rem; color: var(--muted);
  }
  .scope-pill {
    display: inline-block; padding: 3px 9px; border-radius: 999px; margin-top: 8px;
    background: var(--blue-soft); color: var(--rev-fg); border: 1px solid var(--blue-border);
    font-size: 0.71rem; font-weight: 600;
  }

  /* Header & Main Workspace */
  .main-wrap { display: flex; flex-direction: column; min-width: 0; }
  .topbar {
    background: rgba(255, 255, 255, 0.94);
    backdrop-filter: blur(8px);
    border-bottom: 1px solid var(--line);
    padding: 14px 28px;
    display: flex; align-items: center; justify-content: space-between;
    gap: 14px; flex-wrap: wrap; position: sticky; top: 0; z-index: 20;
  }
  .topbar-title h1 { margin: 0; font-size: 1.12rem; font-weight: 700; color: var(--ink); letter-spacing: -0.01em; }
  .topbar-title p { margin: 2px 0 0; font-size: 0.82rem; color: var(--muted); }
  .topbar-meta { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .pill {
    display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px;
    border-radius: 999px; font-size: 0.75rem; font-weight: 600;
    background: #EFF4F9; color: var(--ink); border: 1px solid var(--line);
  }
  .pill.teal { background: var(--teal-soft); color: var(--teal); border-color: var(--teal-border); }

  .content { padding: 26px 28px 48px; max-width: 1180px; width: 100%; margin: 0 auto; }
  .page { display: none; animation: fadeIn 0.16s ease; }
  .page.active { display: block; }
  @keyframes fadeIn { from { opacity: 0; transform: translateY(3px); } to { opacity: 1; transform: translateY(0); } }

  /* Cards, Welcome Hero & Grids */
  .welcome-hero {
    background: var(--surface);
    border: 1px solid var(--line);
    border-top: 4px solid var(--teal);
    border-radius: 16px;
    padding: 40px 36px;
    margin-bottom: 22px;
    box-shadow: var(--shadow);
  }
  .welcome-hero h2 {
    margin: 0 0 12px; font-size: 1.85rem; line-height: 1.22; letter-spacing: -0.025em; color: var(--ink);
  }
  .welcome-hero .lead {
    margin: 0 0 22px; max-width: 680px; font-size: 1.02rem; color: var(--muted);
  }
  .workflow-rail {
    display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin-bottom: 22px;
  }
  @media (max-width: 860px) { .workflow-rail { grid-template-columns: 1fr 1fr; } }
  .wf-step {
    background: var(--surface); border: 1px solid var(--line); border-radius: 12px;
    padding: 14px; box-shadow: var(--shadow-sm);
  }
  .wf-step-num {
    display: inline-grid; place-items: center; width: 24px; height: 24px; border-radius: 999px;
    background: var(--teal-soft); color: var(--teal); font-weight: 700; font-size: 0.76rem; margin-bottom: 8px;
  }
  .wf-step strong { display: block; font-size: 0.9rem; color: var(--ink); margin-bottom: 3px; }
  .wf-step span { font-size: 0.8rem; color: var(--muted); }

  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 18px; }
  .grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin-bottom: 18px; }
  @media (max-width: 920px) { .grid-2, .grid-3 { grid-template-columns: 1fr; } }

  .card {
    background: var(--surface); border: 1px solid var(--line); border-radius: 14px;
    padding: 20px 22px; margin-bottom: 18px; box-shadow: var(--shadow-sm);
  }
  .card-head {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    border-bottom: 1px solid #EDF3F8; padding-bottom: 11px; margin-bottom: 14px; flex-wrap: wrap;
  }
  .card-head h2, .card-head h3 { margin: 0; font-size: 1.04rem; color: var(--ink); }
  .muted { color: var(--muted); font-size: 0.87rem; }

  /* Repeatable Study Cards */
  .study-cards-toolbar {
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
    margin-bottom: 16px;
  }
  .study-cards-list { display: flex; flex-direction: column; gap: 16px; margin-bottom: 18px; }
  .study-card {
    background: var(--surface); border: 1px solid var(--line); border-radius: 14px;
    padding: 18px 20px; box-shadow: var(--shadow-sm);
  }
  .study-card.ready { border-left: 4px solid var(--green); }
  .study-card.incomplete { border-left: 4px solid #D98A1A; }
  .study-card.needs-review { border-left: 4px solid var(--blue); }
  .study-card-head {
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
    padding-bottom: 12px; border-bottom: 1px solid #EDF3F8; margin-bottom: 14px;
  }
  .study-title-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .study-index {
    font-size: 0.74rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em;
    padding: 3px 9px; border-radius: 999px; background: #EFF4F9; color: var(--muted);
  }
  .study-name { font-size: 1.05rem; font-weight: 700; color: var(--ink); }
  .study-slot {
    border: 1px solid var(--line); border-radius: 12px; padding: 14px; background: var(--surface-soft);
    display: flex; flex-direction: column; gap: 10px;
  }
  .study-slot-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .study-slot-title { font-size: 0.88rem; font-weight: 700; color: var(--ink); }
  .match-chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .match-chip {
    font-size: 0.75rem; font-weight: 600; padding: 3px 8px; border-radius: 8px;
    background: #FFFFFF; border: 1px solid var(--line); color: var(--ink);
  }
  .edit-panel {
    background: #F8FBFD; border: 1px solid var(--line); border-radius: 10px;
    padding: 14px; margin-bottom: 14px;
  }

  /* Dropzone */
  .dropzone {
    border: 2px dashed #BDD0E0; border-radius: 11px; padding: 16px 14px; text-align: center;
    background: #FFFFFF; cursor: pointer; transition: all 0.15s ease;
  }
  .dropzone:hover, .dropzone.dragover {
    border-color: var(--teal); background: var(--teal-soft);
  }
  .dropzone strong { color: var(--ink); display: block; font-size: 0.89rem; }
  .dropzone span { font-size: 0.8rem; color: var(--muted); }

  /* Forms & Buttons */
  .field-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; }
  label {
    display: block; font-size: 0.74rem; font-weight: 600; color: var(--muted);
    margin-bottom: 4px; text-transform: uppercase; letter-spacing: 0.03em;
  }
  input, select {
    width: 100%; padding: 8px 10px; border: 1px solid var(--line-strong); border-radius: 8px;
    font-size: 0.88rem; background: #FFFFFF; color: var(--ink);
  }
  input:focus, select:focus { outline: none; border-color: var(--blue); box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.14); }

  .btns { display: flex; flex-wrap: wrap; gap: 9px; margin-top: 12px; align-items: center; }
  button, a.btn {
    border: 1px solid transparent; border-radius: 9px; padding: 8px 14px;
    font-size: 0.85rem; font-weight: 600; cursor: pointer;
    background: #1C3550; color: #FFFFFF; text-decoration: none;
    display: inline-flex; align-items: center; gap: 6px; transition: all 0.14s ease;
  }
  button:hover, a.btn:hover { filter: brightness(1.06); }
  button.primary, a.btn.primary { background: var(--teal); color: #FFFFFF; }
  button.cyan, a.btn.cyan { background: var(--blue); color: #FFFFFF; }
  button.good { background: var(--green); color: #FFFFFF; }
  button.outline, a.btn.outline { background: #FFFFFF; color: var(--ink); border-color: var(--line-strong); }
  button.outline:hover, a.btn.outline:hover { background: #F3F8FC; filter: none; }
  button.danger-outline { background: #FFFFFF; color: var(--bad-fg); border-color: var(--bad-border); }
  button.danger-outline:hover { background: var(--bad-bg); filter: none; }
  button.sm, a.btn.sm { padding: 5px 10px; font-size: 0.78rem; border-radius: 7px; }
  button:disabled, a.btn.disabled { opacity: 0.45; cursor: not-allowed; pointer-events: none; filter: none; }
  [hidden] { display: none !important; }

  /* Status Toast & Callouts */
  .status-bar {
    padding: 11px 15px; border-radius: 10px; margin-bottom: 16px; font-size: 0.87rem;
    display: none; align-items: center; justify-content: space-between; gap: 10px;
  }
  .status-bar.show { display: flex; }
  .status-bar.info { background: var(--rev-bg); color: var(--rev-fg); border: 1px solid var(--rev-border); }
  .status-bar.ok { background: var(--ok-bg); color: var(--ok-fg); border: 1px solid var(--ok-border); }
  .status-bar.warn { background: var(--warn-bg); color: var(--warn-fg); border: 1px solid var(--warn-border); }
  .status-bar.err { background: var(--bad-bg); color: var(--bad-fg); border: 1px solid var(--bad-border); }

  .callout {
    border-radius: 11px; padding: 13px 16px; margin-bottom: 14px;
    border: 1px solid var(--line); border-left: 4px solid var(--teal); background: #FFFFFF;
  }
  .callout.ok { border-left-color: var(--green); background: #F5FBF7; }
  .callout.warn { border-left-color: #D98A1A; background: #FFFBF2; }
  .callout.bad { border-left-color: #C93A3A; background: #FFF7F7; }
  .callout.info { border-left-color: var(--blue); background: #F4FAFE; }

  /* KPI Strip & Badges */
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 10px; margin-bottom: 14px; }
  .kpi { background: var(--surface-soft); border: 1px solid var(--line); border-radius: 10px; padding: 11px 13px; }
  .kpi .lbl { font-size: 0.71rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; font-weight: 600; }
  .kpi .val { font-size: 1.15rem; font-weight: 700; color: var(--ink); margin-top: 3px; word-break: break-word; }

  .badge { display: inline-flex; align-items: center; padding: 2px 9px; border-radius: 999px; font-size: 0.74rem; font-weight: 600; white-space: nowrap; }
  .b-ok { background: var(--ok-bg); color: var(--ok-fg); }
  .b-warn { background: var(--warn-bg); color: var(--warn-fg); }
  .b-rev { background: var(--rev-bg); color: var(--rev-fg); }
  .b-bad { background: var(--bad-bg); color: var(--bad-fg); }
  .b-muted { background: #ECF1F6; color: #4A5A6D; }

  /* Tables & Technical Expanders */
  .table-wrap { overflow-x: auto; border: 1px solid var(--line); border-radius: 10px; background: #FFFFFF; }
  table { width: 100%; border-collapse: collapse; font-size: 0.85rem; }
  th, td { text-align: left; padding: 9px 11px; border-bottom: 1px solid #EEF3F7; vertical-align: top; }
  th { background: #F7FAFD; font-size: 0.73rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); white-space: nowrap; }
  tr:last-child td { border-bottom: 0; }
  code { font-family: "JetBrains Mono", ui-monospace, Consolas, monospace; font-size: 0.82em; background: #F1F5F9; padding: 1px 5px; border-radius: 4px; }

  details.tech {
    margin-top: 10px; border: 1px solid var(--line); border-radius: 10px;
    padding: 10px 14px; background: var(--surface-soft);
  }
  details.tech > summary { cursor: pointer; font-size: 0.83rem; color: var(--ink); font-weight: 600; }

  .outcome-hero {
    background: var(--surface); border: 1px solid var(--line); border-top: 5px solid var(--teal);
    border-radius: 15px; padding: 24px 26px; margin-bottom: 18px; box-shadow: var(--shadow);
  }
  .outcome-hero.blocked { border-top-color: #D98A1A; }
  .outcome-hero.unavailable { border-top-color: #C93A3A; }
  .outcome-hero h2 { margin: 0 0 6px; font-size: 1.5rem; color: var(--ink); }

  .page-nav-footer {
    display: flex; justify-content: space-between; align-items: center; margin-top: 22px;
    padding-top: 16px; border-top: 1px solid var(--line); gap: 10px; flex-wrap: wrap;
  }

  :root {
    --ink: #142D3A; --muted: #4E6572; --line: #E1E9ED; --surface-soft: #F0F5F7;
    --teal-soft: #E7F5F2; --blue: #2879A7; --blue-soft: #EAF3F9;
    --ok-bg: #EAF6EF; --ok-fg: #176746; --warn-bg: #FFF6E7; --warn-fg: #80500E;
    --bad-bg: #FCEEEE; --bad-fg: #923636; --green: #21845A;
    --shadow: 0 8px 24px rgba(20,45,58,.05);
  }
  body { line-height: 1.6; }
  .app-shell { grid-template-columns: 224px minmax(0,1fr); }
  .main-wrap, .content, .page, .grid-2 > *, .grid-3 > *, .field-grid > *, .study-slot { min-width: 0; }
  .sidebar { padding: 24px 16px; gap: 24px; }
  .brand, .mobile-brand { color: var(--ink); text-decoration: none; display: flex; align-items: center; gap: 12px; }
  .brand { padding: 0 8px 20px; }
  .brand-symbol { display: inline-flex; flex: 0 0 38px; width: 38px; height: 38px; }
  .brand-symbol svg { width: 100%; height: 100%; display: block; }
  .brand-title { font-size: 1.2rem; letter-spacing: -.04em; }
  .nav-item { min-height: 58px; padding: 8px; justify-content: flex-start; text-align: left; }
  .nav-num { width: 26px; height: 26px; }
  .nav-status { display: block; font-size: .72rem; font-weight: 500; color: var(--muted); }
  .sidebar-footer { font-size: .79rem; }
  .mobile-header { display: none; }
  .topbar { position: static; padding: 28px clamp(24px,5vw,72px) 20px; background: var(--bg); }
  .topbar-title h1 { margin: 4px 0; font-size: clamp(1.45rem,3vw,2.15rem); letter-spacing: -.045em; }
  .topbar-title p { max-width: 66ch; font-size: .95rem; }
  .stage-caption { font-size: .76rem; font-weight: 700; text-transform: uppercase; letter-spacing: .09em; color: var(--teal); }
  .topbar-meta { align-self: flex-start; }
  .session-access { position: relative; color: var(--muted); font-size: .83rem; }
  .session-access[open] { z-index: 3; }
  .session-access > div { position: absolute; right: 0; width: max-content; background: white; padding: 12px; border: 1px solid var(--line); border-radius: 12px; box-shadow: var(--shadow); }
  .content { max-width: 1280px; padding: 24px clamp(24px,5vw,72px) 56px; }
  .view-switch { display:flex; flex-wrap:wrap; gap:8px; margin-bottom:24px; }
  .view-switch button { min-height:40px; padding: 6px 14px; }
  .card, .study-card, .outcome-hero { border-radius: 16px; padding: 24px; margin-bottom: 24px; }
  .card-head h3 { font-size: 1.04rem; letter-spacing: -.015em; }
  .kpis { grid-template-columns: repeat(auto-fit, minmax(min(126px,100%),1fr)); }
  .field-grid { grid-template-columns: repeat(auto-fit,minmax(min(160px,100%),1fr)); }
  .kpi { background: var(--surface-soft); }
  .callout a, code { overflow-wrap: anywhere; }
  .welcome-hero { display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(0,1fr); align-items: center; gap:24px;
    border: 1px solid #D5E7E1; background: #EDF6F2; border-radius: 24px; padding: 40px; }
  .welcome-hero h2 { max-width: 18ch; font-size: clamp(1.85rem,4.4vw,3.5rem); font-weight: 650; letter-spacing:-.055em; line-height:1.06; }
  .welcome-hero .lead { font-size: 1rem; max-width: 56ch; }
  .welcome-art { justify-self: end; width: min(100%,285px); }
  .welcome-art svg { display:block; width:100%; height:auto; }
  .workflow-rail { gap:12px; margin:24px 0; }
  .wf-step { background: transparent; border: 0; border-top: 1px solid var(--line); border-radius: 0; padding: 12px 0; }
  .wf-step-num { border-radius: 8px; background: var(--teal-soft); }
  .principles { display:flex; flex-wrap:wrap; gap: 8px 24px; padding:0; list-style:none; }
  .principles li::before { content:'✓'; margin-right:8px; color:var(--teal); font-weight:bold; }
  .study-card-head { margin-bottom:16px; }
  .study-slot { padding:16px; background: #F7FAFB; }
  .study-card .dropzone { padding:16px 12px; }
  .file-state { font-size:.83rem; overflow-wrap:anywhere; }
  .study-card .tech { margin-top:12px; }
  .dropzone { cursor:copy; }
  .dropzone[role="button"] { min-height:64px; }
  .match-meter { display:block; width:100%; height:10px; margin:8px 0 16px; accent-color:var(--teal); }
  .match-preview { margin:16px 0; }
  .preview-badge { display:inline-block; padding:2px 8px; border-radius:8px; background:var(--blue-soft); white-space:nowrap; }
  .decision-panel { border:1px solid var(--line); border-left:4px solid var(--teal); background:#fff; border-radius:16px; padding:24px; margin-bottom:24px; }
  .decision-panel.attention { border-left-color:var(--warn-fg); }
  .decision-panel h2 { margin:0 0 8px; font-size:1.55rem; letter-spacing:-.035em; }
  .pair-filters [aria-pressed="true"] { background:var(--teal-soft); border-color:var(--teal); color:var(--teal); }
  .outcome-hero { border-top:1px solid var(--line); border-left:4px solid var(--teal); }
  .outcome-hero.blocked { border-left-color:var(--warn-fg); }
  .outcome-hero.unavailable { border-left-color:var(--bad-fg); }
  .outcome-hero h2 { font-size: clamp(1.5rem,3vw,2.25rem); letter-spacing:-.045em; }
  .status-list { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(145px,100%),1fr)); gap:12px; margin:20px 0; }
  .status-list > div { border-top:1px solid var(--line); padding-top:8px; }
  .status-list dt { color:var(--muted); font-size:.78rem; }
  .status-list dd { margin:2px 0 0; font-weight:650; overflow-wrap:anywhere; }
  .file-type { color:var(--teal); font-size:.76rem; font-weight:750; letter-spacing:.08em; }
  .download-grid { align-items:start; }
  :focus-visible { outline: 3px solid #2879A7 !important; outline-offset:3px; }
  button, a.btn, select, input:not([type=file]) { min-height:40px; }
  :where(.sidebar,.topbar) summary { cursor:pointer; }
  .skip-link { position:fixed; left:12px; top:8px; z-index:20; transform:translateY(-180%); background:white; padding:8px; }
  .skip-link:focus { transform:none; }
  @media (max-width: 1024px) {
    .app-shell { grid-template-columns: 188px minmax(0,1fr); }
    .sidebar { padding:20px 12px; }
    .welcome-hero { padding:32px; }
  }
  @media (max-width: 760px) {
    .app-shell { display:block; position:relative; }
    .mobile-header { display:flex; min-height:64px; padding:8px 16px; align-items:center; justify-content:space-between; gap:12px; background:white; border-bottom:1px solid var(--line); }
    .mobile-header .brand-symbol { width:34px; height:34px; flex-basis:34px; }
    .sidebar { display:none; position:static; width:100%; height:auto; overflow:visible; padding:12px 16px; border-right:0; border-bottom:1px solid var(--line); }
    .sidebar.menu-open { display:block; position:absolute; inset:64px 0 auto; z-index:50; max-height:calc(100dvh - 64px); overflow:auto; box-shadow:var(--shadow); }
    .sidebar > .brand, .sidebar-footer, .sidebar .nav-group-label { display:none; }
    .topbar, .content { padding-left:16px; padding-right:16px; }
    .topbar { padding-top:18px; padding-bottom:12px; }
    .content { padding-top:12px; }
    .topbar-meta { width:100%; justify-content:space-between; }
    .session-access > div { right:0; }
    .welcome-hero { display:block; padding:24px; }
    .welcome-art { display:none; }
    .card, .study-card, .outcome-hero, .decision-panel { padding:16px; }
    button, a.btn, .view-switch button { min-height:44px; }
    .workflow-rail { grid-template-columns:repeat(2,minmax(0,1fr)); }
    .study-slot { padding:12px; }
    .btns { gap:8px; }
  }


  /* Product color and type roles */
  :root {
    --bg: #eff5fa; --surface: #fcfdff; --surface-soft: #eaf2f8;
    --ink: #172b43; --muted: #47627a; --line: #d3e1ec; --line-strong: #b9ccd9;
    --teal: #096c64; --teal-soft: #e0f3ec; --teal-border: #abdacc;
    --blue: #236da0; --blue-soft:#e6f1fb; --blue-border: #bfd9ee;
    --nav-deep: #142741; --nav-light: #1c3652; --nav-ink: #f1f8ff; --nav-muted: #bfd3e5;
    --green: #217953; --ok-bg: #e5f4ec; --ok-fg: #1b634a;
    --rev-bg: #e7f2fc; --rev-fg: #1e527a;
    --warn-bg: #fff4e2; --warn-fg: #775014;
    --bad-bg: #faebef; --bad-fg: #963850;
    --shadow: 0 9px 22px rgba(24,53,82,.065);
  }
  body {
    background: radial-gradient(ellipse at 97% 0%, #e1edf8 0, transparent 36rem), var(--bg);
    font-family: "Inter", "Segoe UI Variable Text", "Segoe UI", "Noto Sans Arabic", Tahoma, system-ui, sans-serif;
    font-size: 16px; line-height: 1.6;
  }
  button, input, select, summary { font-family: inherit; }
  h1, h2, h3, h4, p { overflow-wrap: break-word; }
  h2 { line-height:1.23; font-size:clamp(1.25rem,2vw,1.55rem); font-weight:700; letter-spacing:-.025em; }
  h3 { line-height:1.3; font-size:1.08rem; font-weight:680; }
  .muted, .lead { line-height:1.62; }
  .muted { font-size:.91rem; }
  label { text-transform:none; letter-spacing:0; font-weight:650; font-size:.87rem; }
  input, select { border-color:var(--line-strong); background:#fff; font-size:.93rem; }
  .badge, .pill { font-size:.77rem; font-weight:650; }
  .kpi .lbl, .status-list dt { text-transform:none; font-size:.81rem; letter-spacing:0; color:var(--muted); }
  .kpi .val, .status-list dd, .match-chip { font-variant-numeric:tabular-nums; }
  .status-list dd { font-size:1rem; font-weight:680; }

  .sidebar { background:linear-gradient(164deg,var(--nav-deep),var(--nav-light) 90%); border-color:#203852; color:var(--nav-ink); }
  .sidebar .brand { color:var(--nav-ink); border-color:#38526b; }
  .sidebar .brand-title { color:inherit; }
  .sidebar .nav-group-label { color:var(--nav-muted); font-size:.75rem; letter-spacing:.1em; }
  .sidebar .nav-item { border:1px solid transparent; color:var(--nav-ink); gap:11px; }
  .sidebar .nav-item:hover { background:#294964; color:#fff; }
  .sidebar .nav-item.active { background:#27516a; color:#fff; border-color:#54878d; }
  .sidebar .nav-num { color:#d8e9f5; background:#2e4b67; }
  .sidebar .nav-item.active .nav-num { color:#113b37; background:#b3ead9; }
  .sidebar .nav-status { color:var(--nav-muted); font-size:.76rem; }
  .sidebar-footer { color:var(--nav-muted); border-color:#38526b; }
  .topbar { background:linear-gradient(90deg,#f6faff,#ebf4fc); border-bottom:1px solid var(--line); backdrop-filter:none; }
  .topbar-title h1 { font-weight:710; line-height:1.15; letter-spacing:-.04em; }
  .topbar-title p { color:var(--muted); }
  .stage-caption { color:#245b83; font-size:.78rem; }
  .view-switch { padding:5px; width:fit-content; max-width:100%; background:#e0edf7; border-radius:12px; gap:4px; }
  .view-switch button { border-color:transparent; background:transparent; color:#2c4d67; min-height:36px; }
  .view-switch button[aria-current] { color:#194f79; background:#fff; box-shadow:0 1px 4px #19324a19; }

  .card, .study-card, .decision-panel, .outcome-hero { background:var(--surface); border-color:var(--line); box-shadow:var(--shadow); }
  .card-head { border-color:var(--line); }
  .study-slot { background:linear-gradient(145deg,#f7fbff,#edf6fc); border-color:var(--line); }
  .study-slot:has(input[id^="file_meta_"]) { background:linear-gradient(145deg,#f8fcfc,#ecf7f3); }
  .dropzone { border-color:#a8c5de; background:#f3f9ff; }
  .dropzone:hover, .dropzone.dragover { background:#e4f1fc; border-color:#5388b2; }
  .kpi { border-color:var(--line); background:#eff6fc; }
  .callout.info { background:#eaf3fc; border-color:#4a83ae; }
  .callout.ok { background:#e8f5ee; border-color:#4c987f; }
  .callout.warn { background:#fff5e5; border-color:#bd8840; }
  .callout.bad { background:#fbeef1; border-color:#af5b6f; }
  details.tech { background:#edf4fa; border-color:var(--line); }
  details.tech > summary { font-size:.89rem; font-weight:650; }
  th { background:#eaf2fa; color:#31566f; }
  .decision-panel { background:linear-gradient(110deg,#f5fbfb,#fff 65%); border-left-color:#369385; }
  .decision-panel.attention { background:linear-gradient(105deg,#fffbf3,#fff 69%); border-left-color:#af782c; }
  .outcome-hero { background:linear-gradient(110deg,#edf8f6,#fff 68%); border-left-color:#318c7f; }
  .outcome-hero.blocked { background:linear-gradient(105deg,#fff7e9,#fff 68%); border-left-color:#af782c; }
  .outcome-hero.unavailable { background:linear-gradient(105deg,#fbebef,#fff 68%); border-left-color:#ad5267; }
  .status-list > div { border-color:#bbd2de; }
  .download-grid > .card { background:linear-gradient(160deg,#f3f8ff 0,#fff 51%); }
  .download-grid > .card:nth-child(2) { background:linear-gradient(160deg,#ecf8f3 0,#fff 55%); }
  .file-type { color:#245b83; }
  button.primary, a.btn.primary { background:#126e65; }
  button.cyan, a.btn.cyan { background:#256b9b; }
  button.outline, a.btn.outline { color:#204e71; border-color:#bbcfdf; }
  :focus-visible { outline-color:#3787bb !important; }

  /* Overview journey and an illustrative, non-numeric integration mark */
  .welcome-hero {
    position:relative; isolation:isolate; overflow:hidden;
    grid-template-columns:minmax(0,1.22fr) minmax(0,1fr); gap:24px; padding:clamp(28px,4.5vw,58px);
    background:linear-gradient(115deg,#162942,#173b54 65%,#185861);
    border-color:#274e65; color:#f4faff; box-shadow:0 16px 32px #13335022;
  }
  .welcome-hero h2 { color:#fff; font-weight:710; font-size:clamp(2rem,4vw,3.4rem); line-height:1.09; letter-spacing:-.05em; }
  .welcome-hero .lead { color:#d2e6f3; font-size:clamp(.95rem,1.45vw,1.06rem); }
  .welcome-hero button.primary { color:#113e38; background:#aee8d6; }
  .welcome-hero button.outline { color:#f2faff; background:#17334d; border-color:#7293ac; }
  .welcome-hero :focus-visible, .sidebar :focus-visible { outline-color:#b9e4ff !important; }
  .welcome-art { width:min(100%,390px); }
  .workflow-journey { margin:28px 0; padding:22px 24px; border:1px solid var(--line); border-radius:18px; background:#edf5fc; }
  .workflow-journey h3 { margin:0 0 16px; }
  .workflow-rail { counter-reset:phase; list-style:none; margin:0; padding:0; gap:12px; }
  .wf-step {
    position:relative; counter-increment:phase; min-width:0; padding:12px;
    border:1px solid #c8dce9; border-radius:12px; background:#f9fcff; box-shadow:none;
  }
  .wf-step:nth-child(even) { background:#edf8f6; border-color:#c0ded6; }
  .wf-step-icon { width:32px; height:32px; display:grid; place-items:center; border-radius:9px; background:#daeaf8; color:#235c83; }
  .wf-step:nth-child(even) .wf-step-icon { background:#d7eee6; color:#12685b; }
  .wf-step-icon svg { width:18px; height:18px; display:block; }
  .wf-step strong { color:var(--ink); font-size:.92rem; line-height:1.3; }
  .wf-step > span:last-child { color:var(--muted); font-size:.84rem; line-height:1.45; }
  .welcome-trust { background:#e8f4ef; border-color:#c5dfd6; }
  .welcome-trust h3 { margin-top:0; }
  .principles { font-size:.94rem; }
  @media(max-width:1160px) {
    .workflow-rail { grid-template-columns:repeat(3,minmax(0,1fr)); }
  }
  @media(max-width:760px) {
    .sidebar.menu-open { border-bottom-color:#254760; }
    .mobile-header { background:#f7fbff; border-color:var(--line); }
    .view-switch button { min-height:44px; }
    .welcome-hero { padding:24px; }
    .welcome-hero h2 { font-size:clamp(1.9rem,8vw,2.6rem); }
    .welcome-art { display:block; width:min(56%,146px); margin:16px auto 0; }
    .workflow-journey { padding:16px; }
    .workflow-rail { grid-template-columns:repeat(2,minmax(0,1fr)); }
    .wf-step { padding:10px; }
  }


  .workflow-nodes { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); list-style:none; gap:12px 24px; padding:0; }
  .workflow-nodes li { position:relative; min-width:0; }
  .workflow-nodes li:not(:nth-child(3n))::after { content:'→'; position:absolute; top:32%; right:-21px; color:#236da0; }
  .workflow-nodes li:nth-child(3n):not(:last-child)::after { content:'↙'; position:absolute; inset:auto 8px -16px auto; color:#236da0; }
  .workflow-node { display:grid; grid-template-columns:auto 1fr; align-items:center; gap:3px 9px; width:100%; min-height:70px; padding:10px; text-align:start; color:#172b43; background:#fcfdff; border:1px solid #b9ccd9; }
  .workflow-node[aria-pressed="true"] { box-shadow:inset 0 0 0 2px #236da0; background:#e6f1fb; }
  .workflow-number { grid-row:span 2; background:#e6f1fb; border-radius:8px; padding:3px 8px; }
  .workflow-state { display:block; color:#47627a; font-size:.82rem; }
  .workflow-node[data-tone="done"] .workflow-state { color:#176746; }
  .workflow-node[data-tone="blocked"] .workflow-state { color:#923636; }
  .workflow-node[data-tone="attention"] .workflow-state { color:#80500e; }
  .workflow-node[data-tone="running"] .workflow-state { color:#1e527a; font-weight:700; }
  .workflow-node[data-tone="skipped"] .workflow-state { font-style:italic; }
  .workflow-target, .workflow-current { color:#194f79; background:#e6f1fb; border-radius:9px; padding:8px 12px; }
  .workflow-branches { border-inline-start:3px solid #369385; padding-inline-start:12px; margin:16px 0 24px; }
  .workflow-branches p { margin:6px 0; }
  .workflow-lesson { padding:12px 16px; background:#fcfdff; border:1px solid #d3e1ec; border-radius:12px; }
  .workflow-lesson h4 { margin:0; }
  .workflow-lesson dt { margin-top:8px; font-weight:700; }
  .workflow-lesson dd { margin-inline-start:0; }
  @media(max-width:600px) {
    .workflow-nodes { grid-template-columns:1fr; gap:16px; }
    .workflow-nodes li:not(:last-child)::after { content:'↓'; position:absolute; inset:auto 12px -19px auto; }
    .workflow-nodes li:nth-child(3n):not(:last-child)::after { content:'↓'; inset:auto 12px -19px auto; }
  }

  .scientific-flowchart { margin:22px 0 0; border-top:1px solid #b9ccd9; padding-top:18px; }
  .flow-status-strip { display:grid; grid-template-columns:repeat(auto-fit,minmax(210px,1fr)); gap:10px; margin:12px 0; }
  .flow-status-item { padding:10px 12px; border-radius:10px; border:1px solid #d3e1ec; background:#fcfdff; font-size:.84rem; display:flex; flex-direction:column; gap:3px; }
  .flow-status-item strong { color:#172b43; }
  .flow-status-item span { color:#47627a; line-height:1.4; }
  .flow-status-active { border-inline-start:4px solid #146c61; background:#f2fbf8; }
  .flow-status-info { border-inline-start:4px solid #236da0; background:#f3f9fe; }
  .flow-status-warn { border-inline-start:4px solid #a36b22; background:#fffaf0; }
  .flow-status-bad { border-inline-start:4px solid #a94959; background:#fdf4f6; }
  .flow-toolbar,.flow-legend { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin:10px 0; }
  .flow-toolbar button[aria-pressed="true"] { background:#e0f3ec; color:#115349; border-color:#369385; }
  .flow-zoom-readout { font-size:.84rem; font-weight:650; color:#294863; padding:3px 8px; background:#f7fbff; border:1px solid #d3e1ec; border-radius:6px; }
  .flow-legend span,.flow-context { background:#f7fbff; color:#294863; padding:4px 8px; border-radius:6px; font-size:.88rem; }
  .flow-legend .flow-selected { color:#146c61; background:#e0f3ec; }
  .flow-legend .flow-warning { color:#80500e; background:#fff2dc; }
  .flow-legend .flow-blocked { color:#923636; background:#faebef; }
  .flow-viewport { overflow:auto; max-height:min(72vh,780px); border:1px solid #b9ccd9; border-radius:12px; background:#f8fbff; cursor:grab; }
  .flow-viewport.grabbing { cursor:grabbing; user-select:none; }
  .flow-svg { display:block; width:max(100%,760px); height:auto; }
  .flow-group rect { fill:rgba(230,241,251,0.34); stroke:#cddde9; stroke-width:1.2; stroke-dasharray:5 4; pointer-events:none; }
  .flow-group text { font-size:11.5px; font-weight:700; fill:#3b5875; letter-spacing:.02em; pointer-events:none; }
  .flow-node,.flow-edge { cursor:pointer; }
  .flow-node > :is(rect,polygon) { fill:#fff; stroke:#718da7; stroke-width:1.6; }
  .flow-io > polygon { fill:#eaf3fc; }
  .flow-decision > polygon { fill:#e4f3ef; }
  .flow-node text { text-anchor:middle; font-size:15px; font-weight:650; fill:#172b43; pointer-events:none; }
  .flow-edge-line { fill:none; stroke:#7791a9; stroke-width:1.8; pointer-events:none; }
  .flow-edge-hit { fill:none; stroke:transparent; stroke-width:12; }
  .flow-edge-label { fill:#f8fbff; stroke:#d3e1ec; }
  .flow-edge text { font-size:13px; text-anchor:middle; fill:#294863; }
  .flow-node[data-tone="active"] > :is(rect,polygon) { fill:#d8f2e9; stroke:#146c61; stroke-width:2.5; }
  .flow-edge[data-tone="active"] .flow-edge-line { stroke:#146c61; stroke-width:2.6; }
  .flow-node[data-tone="warning"] > :is(rect,polygon) { fill:#fff2dc; stroke:#a36b22; }
  .flow-node[data-tone="blocked"] > :is(rect,polygon) { fill:#faebef; stroke:#a94959; }
  .flow-edge[data-tone="blocked"] .flow-edge-line { stroke:#a94959; }
  .flow-node[data-tone="skipped"] > :is(rect,polygon), .flow-edge[data-tone="skipped"] .flow-edge-line { stroke-dasharray:6 4; }
  .flow-node[aria-pressed="true"] > :is(rect,polygon),.flow-node:focus-visible > :is(rect,polygon) { stroke:#236da0; stroke-width:3.5; }
  .flow-edge[aria-pressed="true"] .flow-edge-line,.flow-edge:focus-visible .flow-edge-line { stroke:#236da0; stroke-width:4; }
  .flow-reading { margin-top:14px; padding:16px; background:#fcfdff; border:1px solid #d3e1ec; border-radius:12px; }
  .flow-reading h4 { margin:2px 0 0; font-size:1.12rem; color:#172b43; }
  #flowSelection { color:#194f79; font-weight:650; margin:0 0 12px; }
  .flow-edu-head { display:flex; align-items:flex-start; justify-content:space-between; gap:10px; flex-wrap:wrap; margin-bottom:6px; }
  .flow-stage-kicker { display:block; font-size:.78rem; font-weight:700; text-transform:uppercase; letter-spacing:.04em; color:#146c61; }
  .flow-impl-badge { font-size:.78rem; font-weight:700; padding:4px 10px; border-radius:999px; background:#e6f1fb; color:#194f79; border:1px solid #c3daee; }
  .flow-node-lead { margin:6px 0 10px; color:#294863; font-weight:500; }
  .flow-ar { background:#f2fbf8; border:1px solid #bce4d8; border-inline-start:4px solid #146c61; border-radius:10px; padding:12px 15px; margin:10px 0 14px; font-size:.96rem; line-height:1.75; color:#132a24; }
  .flow-ar-title { font-weight:700; color:#0f584f; margin-bottom:5px; font-size:.94rem; }
  .flow-ar-focus { margin:0 0 6px; font-weight:600; color:#172b43; }
  .flow-ar p { margin:4px 0; }
  .flow-edu-grid { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin:12px 0; }
  .flow-edu-box { background:#fff; border:1px solid #dce7f0; border-radius:10px; padding:12px 14px; }
  .flow-edu-box h5, .flow-edu-card details h5 { margin:8px 0 4px; font-size:.88rem; color:#194f79; }
  .flow-edu-box h5:first-child { margin-top:0; }
  .flow-edu-box p { margin:0 0 10px; font-size:.9rem; color:#2b4158; }
  .flow-edu-box p:last-child { margin-bottom:0; }
  .flow-concepts-list, .flow-trace-list { margin:6px 0 10px 18px; padding:0; font-size:.9rem; color:#2b4158; }
  .flow-concepts-list li, .flow-trace-list li { margin-bottom:5px; }
  .flow-outcomes-list { display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:8px; margin-top:6px; }
  .flow-outcome { padding:9px 11px; border-radius:9px; border:1px solid #d3e1ec; background:#fff; font-size:.85rem; }
  .flow-outcome-tag { display:inline-block; font-weight:700; font-size:.76rem; padding:2px 8px; border-radius:999px; margin-bottom:5px; background:#eaf3fc; color:#194f79; }
  .flow-outcome-active .flow-outcome-tag { background:#d8f2e9; color:#115349; }
  .flow-outcome-warning .flow-outcome-tag { background:#fff2dc; color:#80500e; }
  .flow-outcome-bad .flow-outcome-tag { background:#faebef; color:#923636; }
  .flow-outcome-skipped .flow-outcome-tag { background:#eef3f7; color:#47627a; }
  .flow-viva-item { padding:10px 12px; border-radius:9px; background:#fff; border:1px solid #dce7f0; margin-top:8px; }
  .flow-viva-q { margin:0 0 4px; color:#172b43; font-size:.92rem; }
  .flow-viva-a { margin:0 0 4px; color:#2b4158; font-size:.89rem; }
  .flow-viva-cue { margin:0; color:#115349; font-size:.88rem; }
  @media(max-width:860px) { .flow-edu-grid { grid-template-columns:1fr; } }
  @media(max-width:600px) {
    .flow-reading { padding:11px; }
    .flow-ar { padding:10px 12px; font-size:.92rem; }
    .flow-status-strip, .flow-outcomes-list { grid-template-columns:1fr; }
  }
</style>
</head>
<body>
<a class="skip-link" href="#mainContent">Skip to content</a>
<div class="app-shell">
  <header class="mobile-header">
    <a class="mobile-brand" href="#overview" onclick="goPage('overview'); return false">__BIONEXUS_WORDMARK__</a>
    <button class="outline" id="menuToggle" aria-controls="workflowSidebar" aria-expanded="false" onclick="toggleNavigation()">Workflow</button>
  </header>
  <aside class="sidebar" id="workflowSidebar">
    <a class="brand" href="#overview" onclick="goPage('overview'); return false">__BIONEXUS_WORDMARK__</a>
    <div class="nav-group-label">Workflow</div>
    <nav class="nav-list" id="navList" aria-label="Analysis workflow"></nav>
    <div class="sidebar-footer">Exploratory analysis workspace</div>
  </aside>

  <div class="main-wrap">
    <header class="topbar">
      <div class="topbar-title">
        <div class="stage-caption" id="stageCaption">Scientific workspace</div>
        <h1 id="topTitle">Welcome to BioNexus</h1>
        <p id="topSub">Assess multi-study compatibility and build validated exploratory RNA-seq matrices.</p>
      </div>
      <div class="topbar-meta">
        <span class="pill teal" id="dataClassPill">No studies loaded</span>
        <button class="outline sm" onclick="openScientificWorkflow()">Workflow guide</button>
        <details class="session-access"><summary>Session</summary><div>
          <p class="muted" id="sessionPill">Initializing…</p>
          <button class="outline sm" onclick="newSession()">New Session</button>
        </div></details>
      </div>
    </header>

    <main class="content" id="mainContent" tabindex="-1">
      <nav id="viewSwitch" class="view-switch" aria-label="Stage views" hidden></nav>
      <div id="reassessmentNotice" class="callout warn" role="status" hidden></div>
      <div id="statusBox" class="status-bar" role="status">
        <span id="statusText"></span>
        <button class="outline sm" onclick="hideStatus()">Dismiss</button>
      </div>

      <!-- PAGE 1: WELCOME -->
      <section class="page active" id="page-overview">
        <div class="welcome-hero">
          <div>
            <h2>Bring your RNA-seq studies together — with scientific confidence.</h2>
            <p class="lead">Check which studies can be combined, then build a validated expression matrix for exploratory analysis. Every decision stays linked to its evidence.</p>
            <div class="btns">
              <button class="primary" onclick="startNewAnalysis()">Start Analysis</button>
              <button class="outline" onclick="loadDemo(true)">Try Demo</button>
            </div>
          </div>
          <div class="welcome-art" aria-hidden="true">
            <svg viewBox="0 0 420 285" xmlns="http://www.w3.org/2000/svg">
              <defs>
                <linearGradient id="studyFlow" x2="1" y2="1"><stop stop-color="#284a69"/><stop offset="1" stop-color="#173e51"/></linearGradient>
              </defs>
              <rect x="6" y="12" width="408" height="258" rx="25" fill="url(#studyFlow)" stroke="#50778d"/>
              <path d="M140 34v214m137-214v214" stroke="#799eb4" opacity=".35" stroke-dasharray="4 6"/>
              <g fill="#1e3c56" stroke="#82b2c7">
                <rect x="32" y="58" width="82" height="33" rx="8"/><rect x="32" y="126" width="82" height="33" rx="8"/><rect x="32" y="194" width="82" height="33" rx="8"/>
              </g>
              <g fill="none" stroke-linecap="round" stroke-width="4">
                <path d="M44 70h18m9 0h29M44 80h38m6 0h12" stroke="#88daca"/>
                <path d="M44 138h32m8 0h16M44 148h17m8 0h31" stroke="#96c7f0"/>
                <path d="M44 206h21m9 0h26M44 216h31m9 0h16" stroke="#c0d8f2"/>
              </g>
              <g fill="none" stroke-width="2.5">
                <path d="M114 74c45 0 45 67 71 67" stroke="#88daca"/>
                <path d="M114 142h71" stroke="#96c7f0"/>
                <path d="M114 210c45 0 45-68 71-68" stroke="#c0d8f2"/>
                <path d="M237 142h63" stroke="#88daca"/>
              </g>
              <rect x="184" y="116" width="54" height="53" rx="15" fill="#b3ead9"/>
              <path d="M198 142l9 9 16-18" fill="none" stroke="#114e4b" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
              <rect x="300" y="83" width="86" height="119" rx="12" fill="#d6e8f4"/>
              <path d="M314 103h58m-58 24h58m-58 25h58m-58 25h58m-39-74v74m21-74v74" stroke="#4d82a1" fill="none" stroke-width="2"/>
              <g fill="#528e8e"><rect x="316" y="130" width="14" height="19" rx="2"/><rect x="335" y="155" width="17" height="19" rx="2"/><rect x="356" y="105" width="14" height="19" rx="2"/></g>
            </svg>
          </div>
        </div>

        __BIO_WORKFLOW_GUIDE__
        <div class="card welcome-trust">
          <h3>Designed for trustworthy exploratory analysis</h3>
          <ul class="principles"><li>Evidence before integration</li><li>Original data preserved</li><li>Every result is traceable</li></ul>
          <details class="tech" style="margin-top:14px;">
            <summary>About BioNexus</summary>
            <p>Use BioNexus for exploratory analysis. Technical integration does not establish suitability for pooled differential expression, clinical prediction, or formal meta-analysis.</p>
            <p class="muted" style="margin:10px 0 8px;">Supports human (<em>Homo sapiens</em>) bulk RNA-seq gene-level matrices (<code>.tsv</code>, <code>.csv</code>, <code>.tsv.gz</code>) across <strong>SP-T</strong> (TPM/FPKM/RPKM), <strong>SP-P</strong> (counts/CPM), and uncorrected exact integer <strong>SP-C</strong> counts. Batch correction (<code>B-01</code>–<code>B-04</code>), silent zero-filling, count imputation, and TPM-to-count inversion remain disabled in V1.</p>
            <button class="outline sm" onclick="goPage('export')">Reopen or Verify Existing Bundle (.zip)</button>
          </details>
        </div>
      </section>

      <!-- PAGE 2: MULTI-STUDY INPUTS / MATRIX -->
      <section class="page" id="page-matrix">
        <div class="study-cards-toolbar">
          <div>
            <h2 style="margin:0;font-size:1.15rem;">Your studies</h2>
            <p class="muted" style="margin:3px 0 0;">Add each study separately. BioNexus keeps its expression matrix and sample metadata paired throughout the workflow.</p>
          </div>
          <div class="btns" style="margin-top:0;">
            <button class="primary" onclick="addStudyCard()">+ Add another study</button>
            <button class="cyan" id="btnAutoDiscover" onclick="runAutoDiscovery()">Auto-Discover GEO/SRA Evidence</button>
          </div>
        </div>

        <div id="studyCardsContainer" class="study-cards-list"></div>

        <details class="card tech">
          <summary>Technical Details &middot; Reference Annotation, File Hashes &amp; Raw M1 Intake</summary>
          <div style="margin-top:14px;">
            <div class="card-head">
              <h3>Verified Human Reference Annotation</h3>
              <span class="badge b-ok" id="annStatusBadge">Verified Default</span>
            </div>
            <p class="muted" id="annInfo" style="margin-top:0;">Checking verified human reference...</p>
            <div id="pinnedReferenceBox" style="margin:10px 0;"></div>
            <div class="dropzone" id="dzAnnotation" onclick="document.getElementById('annFile').click()">
              <strong>Drop Custom Annotation (.tsv) or click to browse</strong>
              <span>Optional override only. Original annotation is pinned by SHA-256.</span>
            </div>
            <input type="file" id="annFile" style="display:none;" onchange="handleAnnotationUpload(this.files[0])">
            <div class="field-grid" style="margin-top:10px;">
              <div><label for="annRelease">Annotation Release Label</label><input id="annRelease" value="GRCh38-pinned"></div>
              <div><label for="annGeneCol">Gene ID Column</label><input id="annGeneCol" value="gene_id"></div>
              <div><label for="annSymCol">Symbol Column</label><input id="annSymCol" value="gene_name"></div>
              <div><label for="annEntrezCol">Entrez Column (optional)</label><input id="annEntrezCol" placeholder="e.g. GeneID"></div>
            </div>
          </div>

          <div style="margin-top:18px;padding-top:14px;border-top:1px solid var(--line);">
            <div class="card-head">
              <h3>Study Matrix Inspection &amp; M1 Intake</h3>
              <div class="btns" style="margin-top:0;">
                <label for="inspectStudySelect" style="margin:0;">Inspect Study:</label>
                <select id="inspectStudySelect" style="width:auto;min-width:160px;" onchange="loadStudyPreview()"></select>
                <button class="outline sm" onclick="runSelectedIntake()">Run M1 Intake Check</button>
              </div>
            </div>
            <div id="discoverySummaryBox" style="margin-bottom:12px;"></div>
            <div id="matrixPreviewBox"></div>
            <div id="intakeResultBox" style="margin-top:12px;"></div>
          </div>
        </details>

        <div class="page-nav-footer">
          <button class="outline" onclick="goPage('overview')">&larr; Back: Welcome</button>
          <div class="btns" style="margin-top:0;">
            <button class="outline" onclick="goPage('metadata')">Review Metadata Details</button>
            <button class="primary" onclick="goPage('compatibility')">Continue to Compatibility &rarr;</button>
          </div>
        </div>
      </section>

      <!-- PAGE 3: METADATA -->
      <section class="page" id="page-metadata">
        <div class="card">
          <div class="card-head">
            <h3>Selected Study Metadata &amp; Column Mapping</h3>
            <span class="badge b-rev" id="metaInspectLabel">Select a study</span>
          </div>
          <p class="muted" style="margin-top:0;">Metadata files are stored strictly per study so samples from one study are never mixed with another.</p>
          <div class="field-grid">
            <div><label for="metaStudy">Study</label><select id="metaStudy" onchange="syncMetadataStudySelectors()"></select></div>
          </div>
          <div id="metadataMatchPanel" style="margin:24px 0 16px;">
            <h3>Sample ID matching</h3>
            <div id="metadataMatchKpis" class="kpis"></div>
            <div id="metadataMatchDetails"></div>
          </div>
          <h3>Column mapping</h3>
          <p class="muted">Choose the columns from this study’s metadata. Sample IDs should match the matrix columns exactly unless you supply an approved mapping.</p>
          <datalist id="metadataColumnNames"></datalist>
          <div class="field-grid">
            <div><label for="metaSampleCol">Sample ID Column</label><input id="metaSampleCol" list="metadataColumnNames" value="sample_id"></div>
            <div><label for="metaTissueCol">Tissue Column</label><input id="metaTissueCol" list="metadataColumnNames" value="tissue"></div>
            <div><label for="metaCondCol">Condition Column</label><input id="metaCondCol" list="metadataColumnNames" value="condition"></div>
          </div>
          <div class="dropzone" id="dzMetadata" style="margin-top:12px;" onclick="document.getElementById('metaFile').click()">
            <strong>Drop Sample Metadata (.tsv, .csv) for selected study or click to browse</strong>
            <span>Required context: sample IDs matching matrix columns, tissue, condition, and organism.</span>
          </div>
          <input type="file" id="metaFile" style="display:none;" onchange="handleMetadataUpload(this.files[0])">
          <div class="btns">
            <button class="primary" onclick="saveMetadataColumns()">Save Mapping</button>
          </div>
        </div>

        <div class="card">
          <h3>Sample preview</h3>
          <div id="metadataCompactPreview" class="table-wrap match-preview"></div>
          <details class="tech">
            <summary>Preview Metadata Table &amp; Matching Rows</summary>
            <div id="metadataPreviewTable" class="table-wrap" style="margin-top:10px;"></div>
          </details>
          <details class="tech">
            <summary>Optional Approved Decisions &amp; J-02 Method Claims (.json)</summary>
            <div class="grid-2" style="margin-top:12px;margin-bottom:0;">
              <div>
                <h4 style="margin:0 0 6px;font-size:.92rem;">Approved Metadata Decisions (.json)</h4>
                <p class="muted" style="margin-top:0;">Optional JSON decision artifact when sample IDs or tissue labels need documented mapping.</p>
                <div class="dropzone" id="dzDecisions" onclick="document.getElementById('decFile').click()">
                  <strong>Drop Decision Artifact (.json)</strong>
                  <span>Original metadata stays immutable.</span>
                </div>
                <input type="file" id="decFile" style="display:none;" onchange="handleDecisionsUpload(this.files[0])">
              </div>
              <div>
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
                  <h4 style="margin:0;font-size:.92rem;">J-02 Method Claims (.json)</h4>
                  <span class="badge b-muted" id="claimsStatusBadge">Optional</span>
                </div>
                <p class="muted" style="margin-top:0;">Attach a pinned <code>bionexus.j02_claims.v1</code> JSON for the selected study.</p>
                <div class="dropzone" id="dzClaims" onclick="document.getElementById('claimsFile').click()">
                  <strong>Drop J-02 Claims Artifact (.json)</strong>
                  <span>SHA-256 verified by the engine.</span>
                </div>
                <input type="file" id="claimsFile" style="display:none;" onchange="handleClaimsUpload(this.files[0])">
              </div>
            </div>
          </details>
        </div>

        <div class="card" id="additionalInfoCardMeta" style="display:none;">
          <div class="card-head">
            <h3>Additional Dataset Information</h3>
            <span class="badge b-warn">Contradictions or Optional Refinements Only</span>
          </div>
          <div id="additionalInfoBoxMeta"></div>
        </div>

        <div class="page-nav-footer">
          <button class="outline" onclick="goPage('matrix')">&larr; Back: Study Inputs</button>
          <button class="primary" onclick="goPage('compatibility')">Continue to Compatibility &rarr;</button>
        </div>
      </section>

      <!-- PAGE 4: COMPATIBILITY -->
      <section class="page" id="page-compatibility">
        <div id="compatOutcomeBanner"></div>
        <div id="compatRepresentationReview"></div>

        <div class="card">
          <div class="card-head">
            <h3>Run Compatibility Assessment</h3>
            <span class="badge b-rev">Exploratory Analysis &amp; Pattern Discovery</span>
          </div>
          <p class="muted" style="margin-top:0;">Choose the target integration space matching your studies' expression scales. Missing technical metadata alone will be recorded honestly as a limitation rather than blocking compatible studies.</p>
          <div class="field-grid">
            <div>
              <label for="runSpace">Target Integration Space</label>
              <select id="runSpace" onchange="syncSpaceUi()">
                <option value="SP-T">SP-T: log2(TPM + c_T) &mdash; TPM / FPKM / RPKM</option>
                <option value="SP-P">SP-P: log2(CPM + c_P) &mdash; counts / CPM</option>
                <option value="SP-C">SP-C: Uncorrected exact integer counts</option>
              </select>
            </div>
          </div>
          <details class="tech" style="margin-top:10px;">
            <summary>Technical Details &middot; Log Offset Parameter</summary>
            <div style="margin-top:10px;max-width:260px;">
              <label for="runOffset">Shared Group Log Offset c (SP-T / SP-P)</label>
              <input id="runOffset" type="number" step="0.1" value="1.0" onchange="syncSpaceUi()">
            </div>
          </details>
          <div class="btns">
            <button id="btnAssess" class="primary" onclick="runEngine('assess')">Assess Compatibility Across Studies</button>
          </div>
        </div>

        <div class="card" id="additionalInfoCardCompat" style="display:none;">
          <div class="card-head">
            <h3>Additional Dataset Information</h3>
            <span class="badge b-warn">Contradictions or Optional Refinements</span>
          </div>
          <div id="additionalInfoBoxCompat"></div>
        </div>

        <div class="card">
          <div class="card-head">
            <h3>Pairwise Compatibility Summary</h3>
            <div class="btns" style="margin-top:0;">
              <button class="outline sm" data-pair-filter="all" aria-pressed="false" onclick="setCompatFilter('all')">All</button>
              <button class="outline sm" data-pair-filter="compatible" aria-pressed="false" onclick="setCompatFilter('compatible')">Compatible</button>
              <button class="outline sm" data-pair-filter="compatible_with_warnings" aria-pressed="false" onclick="setCompatFilter('compatible_with_warnings')">Warnings</button>
              <button class="outline sm" data-pair-filter="requires_manual_review" aria-pressed="false" onclick="setCompatFilter('requires_manual_review')">Manual Review</button>
              <button class="outline sm" data-pair-filter="incompatible" aria-pressed="false" onclick="setCompatFilter('incompatible')">Incompatible</button>
            </div>
          </div>
          <div id="compatPairsBox"><p class="muted">Run compatibility assessment above to view study pair results.</p></div>
        </div>

        <div class="card">
          <div class="card-head"><h3 id="compatBlockers" tabindex="-1">Information needed to proceed</h3><span class="muted">Items requiring facts or adjudication</span></div>
          <div id="unlockQuestionsBox"><p class="muted">No unlock questions yet.</p></div>
        </div>

        <div class="page-nav-footer">
          <button class="outline" onclick="goPage('metadata')">&larr; Back: Metadata</button>
        </div>
      </section>

      <!-- PAGE 5: PREPARATION -->
      <section class="page" id="page-transform">
        <div class="card">
          <div class="card-head">
            <h3>Preparation &amp; Transformation Plan</h3>
            <div style="display:flex;align-items:center;gap:8px;">
              <label for="prepSpaceView" style="margin:0;">Target Space:</label>
              <select id="prepSpaceView" style="width:auto;" onchange="onPrepSpaceChange()">
                <option value="SP-T">SP-T (TPM / FPKM / RPKM)</option>
                <option value="SP-P">SP-P (Counts / CPM)</option>
                <option value="SP-C">SP-C (Exact Raw Counts)</option>
              </select>
            </div>
          </div>
          <div id="prepPlanVisual"></div>
          <details class="tech" style="margin-top:14px;">
            <summary>Technical Details &middot; Rules Register, Formulas &amp; Rule Identifiers</summary>
            <div id="transformTableBox" class="table-wrap" style="margin-top:10px;"></div>
          </details>
        </div>
        <div class="page-nav-footer">
          <button class="outline" onclick="goPage('compatibility')">&larr; Back: Compatibility</button>
          <button class="primary" id="btnContinueIntegration" onclick="goPage('integrate')">Continue to Integration &rarr;</button>
        </div>
      </section>

      <!-- PAGE 6: INTEGRATION -->
      <section class="page" id="page-integrate">
        <div class="card">
          <div class="card-head">
            <h3>Integration Workspace</h3>
            <span class="badge b-rev" id="integrateDataClassBadge">Awaiting Datasets</span>
          </div>
          <div id="integrateEligibilityBox"></div><div id="integrationProgress" class="callout info" role="status" hidden></div>
          <details class="tech" style="margin-top:12px;">
            <summary>Optional Owner Authorization &amp; Technical Notes</summary>
            <div style="margin-top:10px;">
              <label for="ownerAuth">Owner Authorization Text (required only for reserved project fixtures A1–A6 / U1–U3)</label>
              <input id="ownerAuth" placeholder="Leave blank for normal user datasets">
            </div>
            <p class="muted" style="margin:10px 0 0;"><button class="outline sm" onclick="goPage('transform')">Review preparation rules</button></p>
          </details>
          <div class="btns" style="margin-top:16px;">
            <button class="good" id="btnExecuteIntegrate" onclick="confirmAndRunIntegration()">Build and Validate Matrix</button>
            <button class="outline" id="btnReviewIntegrationCompatibility" onclick="goPage('compatibility')">Review compatibility</button>
          </div>
        </div>
        <div class="page-nav-footer">
          <button class="outline" onclick="goPage('transform')">&larr; Back: Preparation</button>
          <button class="outline" onclick="goPage('results')">View Results &rarr;</button>
        </div>
      </section>

      <!-- PAGE 7: RESULTS -->
      <section class="page" id="page-results">
        <div id="resultsKpis"></div>
        <div class="card" id="resultsWarnings" hidden>
          <div class="card-head">
            <h3>Warnings, Scientific Limitations &amp; Scope</h3>
            <span class="badge b-rev">Exploratory Analysis &amp; Pattern Discovery</span>
          </div>
          <div id="limitationsBox"></div>
        </div>
        <div id="resultsDetails" hidden>
          <details class="card tech" id="matrixPreviewDetails">
            <summary>Technical Details &middot; Integrated Matrix Preview</summary>
            <div style="margin:10px 0;max-width:300px;">
              <label for="matrixSearchInput">Filter by Gene ID</label>
              <input id="matrixSearchInput" oninput="renderIntegratedMatrixPreview()" placeholder="Filter by the displayed gene identifier">
            </div>
            <div id="integratedMatrixBox" class="table-wrap"></div>
          </details>
          <details class="card tech" id="resultTechnical">
            <summary>Technical Details &middot; Transformations, Validation &amp; Provenance</summary>
            <h4 style="margin:12px 0 6px;">Steps performed</h4><div id="performedList"></div>
            <h4 style="margin:12px 0 6px;">Scope and unperformed steps</h4><div id="notPerformedList"></div>
            <h4 style="margin:12px 0 6px;">Validation and verification records</h4>
            <pre id="validationDetails" style="white-space:pre-wrap;background:#fff;padding:10px;border-radius:8px;border:1px solid var(--line);font-size:0.8rem;"></pre>
            <h4 style="margin:12px 0 6px;">Exclusions and sample ledger</h4><div id="exclusionsAndLedgerBox"></div>
          </details>
        </div>
        <div class="page-nav-footer">
          <button class="outline" onclick="goPage('integrate')">&larr; Back: Integration Workspace</button>
        </div>
      </section>

      <!-- PAGE 8: EXPORT & DOWNLOADS -->
      <section class="page" id="page-export">
        <div id="exportAvailabilityBanner"></div>
        <div class="grid-2 download-grid">
          <div class="card">
            <span class="file-type">XLSX</span>
            <div class="card-head">
              <h3>Excel Workbook (.xlsx)</h3>
              <span class="badge b-muted" id="xlsxAvailBadge">Checking availability</span>
            </div>
            <p class="muted">Multi-sheet Excel workbook with frozen headers, full precision, compatibility outcomes, warnings, transformations, and validation records.</p>
            <div class="btns">
              <button class="primary" id="btnExportXlsx" onclick="exportXlsx()">Generate Excel Workbook</button>
            </div>
            <div id="xlsxExportResult" style="margin-top:12px;"></div>
          </div>

          <div class="card">
            <span class="file-type">ZIP</span>
            <div class="card-head">
              <h3>Verified ZIP Bundle</h3>
              <span class="badge b-muted" id="zipAvailBadge">Checking availability</span>
            </div>
            <p class="muted">Package all verified run files, the report and SHA-256 manifests.</p>
            <div class="btns">
              <button class="cyan" id="btnExportBundle" onclick="exportBundle()">Build Verified ZIP Bundle</button>
              
            </div>
            <div id="zipExportResult" style="margin-top:12px;"></div>
          </div>
        </div>

        <div class="grid-2 download-grid">
          <div class="card"><span class="file-type">HTML</span><h3>Standalone HTML Report</h3>
            <p class="muted">Open a self-contained summary with run outcomes, evidence and limitations.</p>
            <p id="reportAvailability" class="muted"></p>
            <a class="btn outline" id="btnOpenReport" href="#" target="_blank" rel="noopener" style="display:none;">Open HTML Report</a>
          </div>
          <details class="card tech"><summary>Machine-readable artifacts</summary>
            <div id="artifactDownloadsBox" class="table-wrap" style="margin-top:12px;"></div>
          </details>
        </div>
        <details class="card tech">
          <summary>Verify an existing ZIP bundle</summary>
          <div style="margin-top:12px;">
            <div style="padding-top:14px;border-top:1px solid var(--line);">
              <h4 style="margin:0 0 8px;">Verify Exported Bundle (.zip)</h4>
              <div class="field-grid">
                <div><label for="verifyBundleFile">Select Exported .zip Bundle</label><input id="verifyBundleFile" type="file" accept=".zip"></div>
              </div>
              <div class="btns">
                <button class="outline" onclick="verifyUploadedBundle()">Verify Selected Bundle (.zip)</button>
              </div>
              <div id="verifyBundleResult" style="margin-top:12px;"></div>
            </div>
          </div>
        </details>

        <div class="page-nav-footer">
          <button class="outline" onclick="goPage('results')">&larr; Back: Results</button>
          <button class="outline" onclick="goPage('overview')">Return to Welcome</button>
        </div>
      </section>
    </main>
  </div>
</div>

<script>
const PAGES = [
  { id: 'overview', label: 'Welcome', title: 'Welcome to BioNexus', sub: 'Understand BioNexus scope and start an analysis.' },
  { id: 'matrix', label: 'Study Inputs', title: 'Your Studies', sub: 'Add each study separately. BioNexus keeps its expression matrix and sample metadata paired throughout the workflow.' },
  { id: 'metadata', label: 'Metadata', title: 'Sample Metadata', sub: 'Match each study’s sample identifiers and identify the columns containing the information needed for assessment.' },
  { id: 'compatibility', label: 'Compatibility', title: 'Can These Studies Be Integrated?', sub: 'BioNexus evaluates the available evidence and explains which studies can safely proceed together.' },
  { id: 'transform', label: 'Preparation', title: 'Prepare Your Data', sub: 'Review the transformations and scientific limitations that apply to the selected integration group.' },
  { id: 'integrate', label: 'Integration', title: 'Build Your Integrated Matrix', sub: 'Review the selected study group and build a validated exploratory expression matrix.' },
  { id: 'results', label: 'Results', title: 'Your Results', sub: 'Examine matrix outcome, separate verification states, limitations, and previews.' },
  { id: 'export', label: 'Export', title: 'Export Your Results', sub: 'Download the available outputs and verify their integrity.' },
];

const APP = {
  page: 'overview',
  running: null,
  preparationReviewed: false,
  needsAssessment: null,
  uploadStates: new Map(),
  collapsedStudies: new Set(),
  sessionId: null,
  sessionState: null,
  rulesStatus: null,
  pinnedReferences: [],
  additionalInfoRequests: [],
  editingStudyIds: new Set(),
  lastIntake: null,
  lastRun: null,
  lastResults: null,
  attemptOutcome: null,
  lastXlsx: null,
  lastExport: null,
  compatFilter: 'all',
  matrixPreview: null,
};

function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function safeHttpUrl(url) {
  const s = String(url || '').trim();
  return (s.startsWith('https://') || s.startsWith('http://')) ? s : '';
}

function setStatus(msg, cls = 'info') {
  const el = document.getElementById('statusBox');
  document.getElementById('statusText').textContent = msg;
  el.className = 'status-bar show ' + cls;
}
function hideStatus() { document.getElementById('statusBox').className = 'status-bar'; }

const COMPAT_LABELS = {
  compatible: 'Compatible',
  compatible_with_warnings: 'Compatible with warnings',
  requires_manual_review: 'Needs manual review',
  incompatible: 'Incompatible',
};

function stateBadge(st) {
  const map = {
    compatible: 'b-ok', compatible_with_warnings: 'b-warn', requires_manual_review: 'b-rev',
    incompatible: 'b-bad', admitted: 'b-ok', excluded: 'b-bad',
  };
  return `<span class="badge ${map[st] || 'b-muted'}">${esc(COMPAT_LABELS[st] || st)}</span>`;
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  });
  const ct = res.headers.get('Content-Type') || '';
  const data = ct.includes('application/json') ? await res.json() : await res.text();
  if (!res.ok) {
    const msg = (data && data.error) ? data.error : ('HTTP ' + res.status);
    throw Object.assign(new Error(msg), {code: data && data.code});
  }
  return data;
}

function goPage(pageId, { updateHash = true } = {}) {
  const valid = PAGES.some(p => p.id === pageId) ? pageId : 'overview';
  if (APP.page !== valid && !APP.running) hideStatus();
  APP.page = valid;
  toggleNavigation(false);
  try { localStorage.setItem('bionexus_v1_page', valid); } catch (e) {}
  if (updateHash && window.location.hash !== '#' + valid) {
    try { history.replaceState(null, '', '#' + valid); } catch (e) {}
  }
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  const target = document.getElementById('page-' + valid);
  if (target) target.classList.add('active');
  const meta = PAGES.find(p => p.id === valid) || PAGES[0];
  document.getElementById('topTitle').textContent = meta.title;
  document.getElementById('topSub').textContent = meta.sub;
  renderSidebar();
  if (valid === 'compatibility') renderCompatibilityPage();
  if (valid === 'transform') { APP.preparationReviewed = eligiblePlan(); renderTransformPage(); renderSidebar(); }
  if (valid === 'integrate') renderIntegratePage();
  if (valid === 'results') renderResultsPage();
  if (valid === 'export') renderExportPage();
  window.scrollTo({ top: 0, behavior: 'instant' });
}


const STAGES = [
  {label:'Inputs', pages:['matrix','metadata']},
  {label:'Compatibility', pages:['compatibility']},
  {label:'Preparation', pages:['transform']},
  {label:'Integration', pages:['integrate']},
  {label:'Results & Export', pages:['results','export']},
];

function currentSpace() {
  return document.getElementById('runSpace').value;
}

function currentOffset() {
  return Number(document.getElementById('runOffset').value || '1');
}

function savedPlanMatches(summary) {
  if (!summary || summary.space !== currentSpace()) return false;
  const offsetKey = summary.space === 'SP-P' ? 'offset_c_P' : 'offset_c_T';
  return summary.space === 'SP-C' || Number(summary[offsetKey] ?? 1) === currentOffset();
}

function eligiblePlan() {
  return Boolean(APP.lastResults?.outcome?.verification === 'VERIFIED' &&
    savedPlanMatches(APP.lastRun?.summary) && APP.lastRun.summary.planned_groups?.length);
}

function refreshWorkflow() {
  renderCompatibilityPage();
  renderTransformPage();
  renderIntegratePage();
  renderResultsPage();
  renderExportPage();
  renderSidebar();
}

function markReassessment(message) {
  clearRunView();
  APP.needsAssessment = message;
  refreshWorkflow();
}

function toggleNavigation(open) {
  const button = document.getElementById('menuToggle');
  const expanded = open ?? button.getAttribute('aria-expanded') !== 'true';
  button.setAttribute('aria-expanded', String(expanded));
  document.getElementById('workflowSidebar').classList.toggle('menu-open', expanded);
}

function renderSidebar() {
  renderScientificWorkflow();
  const studies = APP.sessionState?.studies || [];
  const outcome = APP.attemptOutcome || APP.lastResults?.outcome;
  const states = [
    !studies.length ? 'Not started' : studies.every(st => st.matrix_path && st.metadata_path) ? 'Complete' : 'In progress',
    APP.running === 'assess' ? 'In progress' : eligiblePlan() ? 'Complete' : APP.lastRun || APP.needsAssessment ? 'Needs attention' : 'Not started',
    eligiblePlan() ? (APP.preparationReviewed ? 'Complete' : 'In progress') : 'Not started',
    APP.running === 'integrate' ? 'In progress' : outcome?.execution === 'BLOCKED' || (APP.lastRun && !eligiblePlan()) ? 'Blocked'
      : outcome?.validation === 'PASS' ? 'Complete' : outcome?.execution === 'FAILED' || outcome?.matrix === 'Matrix built' ? 'Needs attention' : 'Not started',
    APP.lastXlsx || APP.lastExport ? 'Complete' : outcome ? 'In progress' : 'Not started',
  ];
  const index = STAGES.findIndex(stage => stage.pages.includes(APP.page));
  document.getElementById('stageCaption').textContent = index < 0 ? 'Scientific workspace' : 'Step ' + (index + 1) + ' of ' + STAGES.length;
  document.getElementById('navList').innerHTML = STAGES.map((stage, i) => `
    <button class="nav-item ${i === index ? 'active' : ''}" ${i === index ? 'aria-current="step"' : ''} onclick="goPage('${stage.pages[0]}')">
      <span class="nav-num">${i + 1}</span><span>${esc(stage.label)}<span class="nav-status">${states[i]}</span></span>
    </button>`).join('');
  const views = APP.page === 'matrix' || APP.page === 'metadata' ? [['matrix','Your studies'],['metadata','Sample metadata']]
    : APP.page === 'export' || APP.page === 'results' ? [['results','Results'],['export','Exports']] : [];
  const viewNav = document.getElementById('viewSwitch');
  viewNav.hidden = !views.length;
  viewNav.innerHTML = views.map(([id,label]) => `<button class="${APP.page === id ? 'primary' : 'outline'}" ${APP.page === id ? 'aria-current="page"' : ''} onclick="goPage('${id}')">${label}</button>`).join('');
  const notice = document.getElementById('reassessmentNotice');
  notice.hidden = !APP.needsAssessment || APP.page === 'overview';
  notice.innerHTML = APP.needsAssessment ? '<strong>Reassessment required.</strong> ' + esc(APP.needsAssessment) : '';
}

function applyTargetSelection(space, offset = currentOffset()) {
  const run = document.getElementById('runSpace');
  run.value = space;
  document.getElementById('prepSpaceView').value = space;
  document.getElementById('runOffset').value = offset;
}

function syncSpaceUi() {
  applyTargetSelection(currentSpace());
  try { localStorage.setItem('bionexus_target', JSON.stringify([currentSpace(), currentOffset()])); } catch (e) {}
  APP.preparationReviewed = false;
  if (APP.lastRun && !savedPlanMatches(APP.lastRun.summary)) {
    markReassessment('The target or log offset changed. Assess compatibility again for the selected settings.');
  } else renderTransformPage();
  renderScientificWorkflow();
}

function onPrepSpaceChange() {
  applyTargetSelection(document.getElementById('prepSpaceView').value);
  syncSpaceUi();
}


async function initApp() {
  renderSidebar();
  try { APP.rulesStatus = await api('/api/rules-status'); } catch (e) {}
  try {
    const refsDoc = await api('/api/references');
    APP.pinnedReferences = refsDoc.references || [];
    renderPinnedReferences();
  } catch (e) {}
  let restored = false;
  let savedSid = null;
  let savedPage = null;
  let target = null;
  try {
    target = JSON.parse(localStorage.getItem('bionexus_target') || 'null');
    savedSid = localStorage.getItem('bionexus_v1_session_id');
    savedPage = (window.location.hash || '').replace(/^#/, '') || localStorage.getItem('bionexus_v1_page');
  } catch (e) {}
  if (savedSid) {
    try {
      const s = await api(`/api/sessions/${encodeURIComponent(savedSid)}`);
      APP.sessionId = s.session_id;
      updateSessionUI(s);
      if (s.studies && s.studies.length) await loadStudyPreview();
      if (target && ['SP-T','SP-P','SP-C'].includes(target[0])) applyTargetSelection(...target);
      if (s.engine_runs?.length) {
        const lastMeta = s.engine_runs[s.engine_runs.length - 1];
        if (!target) applyTargetSelection(lastMeta.space, lastMeta.offset_c ?? 1);
        const res = await api(`/api/sessions/${encodeURIComponent(s.session_id)}/runs/${encodeURIComponent(lastMeta.run_id)}/results`);
        APP.lastResults = res;
        APP.lastRun = {
          run_id: res.run_id, exit_code: lastMeta.exit_code, verification: res.verify_run,
          summary: res.run_manifest?.summary || lastMeta.summary, study_runs: res.study_runs,
          compatibility: res.compatibility, groups: res.groups, questions: res.questions, exclusions: res.exclusions,
        };
        if (!savedPlanMatches(APP.lastRun.summary)) markReassessment('The stored run used different settings. Assess this target again.');
      }
      if (s.has_previous_runs && !s.engine_runs.length) APP.needsAssessment = 'Inputs changed after the previous run. Assess the current inputs again.';
      restored = true;
      setStatus(`Restored session ${s.session_id}.`, 'info');
    } catch (e) { restored = false; }
  }
  if (!restored) {
    await newSession();
    if (APP.sessionId) hideStatus();
  }
  goPage(savedPage || "overview", { updateHash: false });
}

async function startNewAnalysis() {
  await newSession();
  try {
    const res = await api(`/api/sessions/${APP.sessionId}/studies/create`, {
      method: 'POST', body: JSON.stringify({ study_id: 'Study_1', display_name: 'Study 1' }),
    });
    updateSessionUI(res.session);
  } catch (e) {}
  goPage('matrix');
}

async function newSession() {
  try {
    const s = await api('/api/sessions', { method: 'POST', body: '{}' });
    APP.sessionId = s.session_id;
    APP.editingStudyIds.clear();
    APP.collapsedStudies.clear();
    APP.uploadStates.clear();
    APP.needsAssessment = null;
    try { localStorage.setItem('bionexus_v1_session_id', s.session_id); } catch (e) {}
    APP.lastIntake = null; clearRunView();
    APP.lastXlsx = null; APP.lastExport = null; APP.matrixPreview = null;
    const vbBox = document.getElementById('verifyBundleResult'); if (vbBox) vbBox.innerHTML = '';
    const inBox = document.getElementById('intakeResultBox'); if (inBox) inBox.innerHTML = '';
    updateSessionUI(s);
    renderCompatibilityPage();
    renderTransformPage();
    renderIntegratePage();
    renderResultsPage();
    renderExportPage();
    setStatus('New session ready. Add your studies or try the demo.', 'info');
  } catch (e) { setStatus(e.message, 'err'); }
}

async function loadDemo(navigate = false) {
  try {
    APP.lastXlsx = null; APP.lastExport = null;
    clearRunView();
    setStatus('Loading reproducible synthetic demo studies...', 'info');
    const s = await api(`/api/sessions/${APP.sessionId}/load-demo`, { method: 'POST', body: '{}' });
    updateSessionUI(s);
    setStatus('Loaded synthetic demo cohort (6 studies + verified reference).', 'ok');
    await loadStudyPreview();
    if (navigate) goPage('matrix');
  } catch (e) { setStatus(e.message, 'err'); }
}

function studyCardStatus(st) {
  if (!st.matrix_path && !st.metadata_path) {
    return { cls: 'incomplete', badgeCls: 'b-warn', label: 'Incomplete — matrix & metadata needed',
      fix: 'Upload both an expression matrix and sample metadata for this study.' };
  }
  if (!st.matrix_path) {
    return { cls: 'incomplete', badgeCls: 'b-warn', label: 'Incomplete — missing expression matrix',
      fix: 'Upload a gene-level expression matrix (.tsv, .csv, or .tsv.gz) for this study.' };
  }
  if (!st.metadata_path) {
    return { cls: 'incomplete', badgeCls: 'b-warn', label: 'Incomplete — missing metadata',
      fix: 'Upload the matching sample metadata table (.tsv or .csv) belonging to this study.' };
  }
  if (st.representation_review && st.representation_review.status !== 'confirmed') {
    return { cls: 'needs-review', badgeCls: 'b-rev', label: 'Review needed — representation check',
      fix: 'Detected evidence requires review before integrating this study. Continue to Compatibility to resolve.' };
  }
  const matches = st.sample_matching_summary;
  if (!matches?.matrix_total || matches.missing_count || matches.duplicate_count || matches.invalid_count) {
    return { cls:'needs-review', badgeCls:'b-warn', label:'Sample matching needs attention',
      fix:'Review the selected sample ID column and check the unmatched or invalid identifiers.' };
  }
  return { cls: 'ready', badgeCls: 'b-ok', label: 'Ready for assessment', fix: '' };
}

function renderStudyCards(studies) {
  const container = document.getElementById('studyCardsContainer');
  if (!container) return;
  if (!studies.length) {
    container.innerHTML = `
      <div class="card" style="text-align:center;padding:34px 22px;">
        <h3 style="margin:0 0 8px;">No studies added yet</h3>
        <p class="muted" style="max-width:520px;margin:0 auto 16px;">Create your first independent Study Card to upload an expression matrix and its matching sample metadata, or load the synthetic demo cohort.</p>
        <div class="btns" style="justify-content:center;">
          <button class="primary" onclick="addStudyCard()">+ Add first study</button>
          <button class="outline" onclick="loadDemo(false)">Try Demo</button>
        </div>
      </div>`;
    return;
  }

  container.innerHTML = studies.map((st, idx) => {
    const sid = st.study_id;
    const status = studyCardStatus(st);
    const matInfo = st.inspection?.matrix?.observed_numeric_properties || {};
    const sm = st.sample_matching_summary || {};
    const isEditing = APP.editingStudyIds.has(sid);
    const collapsed = APP.collapsedStudies.has(sid);
    const repLabel = st.representation && st.representation !== 'unknown' ? st.representation : 'Auto / unverified';
    const matName = st.matrix_filename || (st.matrix_path ? st.matrix_path.split(/[\\/]/).pop() : '');
    const metaName = st.metadata_filename || (st.metadata_path ? st.metadata_path.split(/[\\/]/).pop() : '');

    return `
      <div class="study-card ${status.cls}" data-study-id="${esc(sid)}">
        <div class="study-card-head">
          <div class="study-title-row">
            <span class="study-index">Study ${idx + 1}</span>
            <span class="study-name">${esc(st.display_name || sid)}</span>
            ${st.display_name && st.display_name !== sid ? `<code>${esc(sid)}</code>` : ''}
            <span class="badge ${status.badgeCls}">${esc(status.label)}</span>
          </div>
          <div class="btns" style="margin-top:0;">
            <button class="outline sm" type="button" aria-expanded="${!collapsed}" data-card-action="collapse">${collapsed ? 'Expand' : 'Collapse'}</button>
            <button class="outline sm" onclick="toggleEditStudy(this.closest('[data-study-id]').dataset.studyId)">${isEditing ? 'Close edit' : 'Edit study details'}</button>
            <button class="danger-outline sm" onclick="removeStudyCard(this.closest('[data-study-id]').dataset.studyId)">Remove study</button>
          </div>
        </div>

        ${status.fix ? `<div class="callout warn" style="padding:10px 14px;"><strong>Action needed:</strong> ${esc(status.fix)}</div>` : ''}

        <div ${collapsed ? 'hidden' : ''}>
        ${isEditing ? `
          <div class="edit-panel">
            <div class="field-grid">
              <div><label>Study ID / GEO Accession</label><input id="edit_id_${esc(sid)}" value="${esc(sid)}" placeholder="e.g. GSE207202"></div>
              <div><label>Display Label</label><input id="edit_name_${esc(sid)}" value="${esc(st.display_name || sid)}"></div>
              <div>
                <label>Expression Representation</label>
                <select id="edit_rep_${esc(sid)}">
                  <option value="unknown" ${!st.representation || st.representation === 'unknown' ? 'selected' : ''}>Leave unverified / auto-detect</option>
                  <option value="TPM" ${st.representation === 'TPM' ? 'selected' : ''}>TPM (SP-T)</option>
                  <option value="FPKM" ${st.representation === 'FPKM' ? 'selected' : ''}>FPKM (SP-T)</option>
                  <option value="RPKM" ${st.representation === 'RPKM' ? 'selected' : ''}>RPKM (SP-T)</option>
                  <option value="counts" ${st.representation === 'counts' ? 'selected' : ''}>Raw Counts (SP-C or SP-P)</option>
                  <option value="estimated_counts" ${st.representation === 'estimated_counts' ? 'selected' : ''}>Estimated Counts (SP-P)</option>
                  <option value="CPM" ${st.representation === 'CPM' ? 'selected' : ''}>CPM (SP-P)</option>
                </select>
              </div>
              <div>
                <label>Gene ID Namespace</label>
                <select id="edit_ns_${esc(sid)}">
                  <option value="ensembl_gene" ${st.id_namespace === 'ensembl_gene' ? 'selected' : ''}>ensembl_gene</option>
                  <option value="symbol" ${st.id_namespace === 'symbol' ? 'selected' : ''}>symbol</option>
                  <option value="entrez_gene" ${st.id_namespace === 'entrez_gene' ? 'selected' : ''}>entrez_gene</option>
                </select>
              </div>
            </div>
            <div class="btns">
              <button class="primary sm" onclick="saveStudyDetails(this.closest('[data-study-id]').dataset.studyId)">Save study details</button>
              <button class="outline sm" onclick="toggleEditStudy(this.closest('[data-study-id]').dataset.studyId)">Cancel</button>
            </div>
          </div>
        ` : ''}

        <div class="grid-2" style="margin-bottom:0;">
          <div class="study-slot">
            <div class="study-slot-head">
              <span class="study-slot-title">Expression Matrix</span>
              ${st.matrix_path ? '<span class="badge b-ok">Uploaded</span>' : '<span class="badge b-bad">Missing</span>'}
            </div>
            ${st.matrix_path ? `
              <div>
                <div style="font-size:0.86rem;font-weight:600;word-break:break-all;">${esc(matName)}</div>
                <div class="muted" style="font-size:0.81rem;">
                  ${matInfo.n_genes ? `${esc(matInfo.n_genes)} genes &times; ${esc(matInfo.n_samples)} samples &middot; ` : ''}
                  Scale: <strong>${esc(repLabel)}</strong> &middot; IDs: <code>${esc(st.id_namespace || 'auto')}</code>
                </div>
              </div>
            ` : '<div class="muted" style="font-size:0.83rem;">No matrix uploaded yet for this study.</div>'}
            <div class="dropzone card-dropzone" data-study="${esc(sid)}" data-role="matrix" onclick="triggerStudyFile(this.dataset.study, 'matrix')">
              <strong>${st.matrix_path ? 'Replace matrix file' : 'Drop matrix (.tsv, .csv, .tsv.gz) or click to upload'}</strong>
              <span>Hashed with SHA-256; original bytes never modified.</span>
            </div>
            <input type="file" id="file_mat_${esc(sid)}" style="display:none;" onchange="handleCardFileUpload(this.closest('[data-study-id]').dataset.studyId, 'matrix', this.files[0])">
            <div class="file-state" role="status" data-file-status="matrix">${esc(fileStatus(sid,'matrix'))}</div>
            ${st.matrix_path ? `<button class="outline sm" data-card-action="detach-matrix">Detach matrix</button>` : ''}
          </div>

          <div class="study-slot">
            <div class="study-slot-head">
              <span class="study-slot-title">Sample Metadata</span>
              ${st.metadata_path ? '<span class="badge b-ok">Uploaded</span>' : '<span class="badge b-warn">Missing</span>'}
            </div>
            ${st.metadata_path ? `
              <div>
                <div style="font-size:0.86rem;font-weight:600;word-break:break-all;">${esc(metaName)}</div>
                ${sm.matrix_total ? `
                  <div class="match-chips" style="margin-top:6px;">
                    <span class="match-chip">Matched: ${esc(sm.matched_count || 0)} / ${esc(sm.matrix_total)}</span>
                    <span class="match-chip">Missing: ${esc(sm.missing_count || 0)}</span>
                    <span class="match-chip">Duplicate: ${esc(sm.duplicate_count || 0)}</span>
                    <span class="match-chip">Invalid: ${esc(sm.invalid_count || 0)}</span>
                  </div>
                ` : '<div class="muted" style="font-size:0.81rem;">Uploaded for this study.</div>'}
              </div>
            ` : '<div class="muted" style="font-size:0.83rem;">No metadata attached yet for this study.</div>'}
            <div class="dropzone card-dropzone" data-study="${esc(sid)}" data-role="metadata" onclick="triggerStudyFile(this.dataset.study, 'metadata')">
              <strong>${st.metadata_path ? 'Replace metadata file' : 'Drop metadata (.tsv, .csv) or click to upload'}</strong>
              <span>Paired exclusively with ${esc(st.display_name || sid)}.</span>
            </div>
            <input type="file" id="file_meta_${esc(sid)}" style="display:none;" onchange="handleCardFileUpload(this.closest('[data-study-id]').dataset.studyId, 'metadata', this.files[0])">
            <div class="file-state" role="status" data-file-status="metadata">${esc(fileStatus(sid,'metadata'))}</div>
            ${st.metadata_path ? `<button class="outline sm" data-card-action="detach-metadata">Detach metadata</button>` : ''}
            ${st.metadata_path ? `<div><button class="outline sm" onclick="openMetadataForStudy(this.closest('[data-study-id]').dataset.studyId)">Review sample matching</button></div>` : ''}
          </div>
        </div>

        <details class="tech">
          <summary>Technical Details &middot; SHA-256 Pins &amp; Intake Inspection</summary>
          <div class="muted" style="font-size:0.8rem;margin-top:8px;">
            Matrix SHA-256: <code>${esc(st.matrix_sha256 || 'none')}</code><br>
            Metadata SHA-256: <code>${esc(st.metadata_sha256 || 'none')}</code>
            ${st.claims_sha256 ? `<br>Claims SHA-256: <code>${esc(st.claims_sha256)}</code>` : ''}
          </div>
          <div class="btns" style="margin-top:8px;">
            <button class="outline sm" onclick="inspectStudyOnMatrixPage(this.closest('[data-study-id]').dataset.studyId)">Inspect matrix preview</button>
          </div>
        </details>
        </div>
      </div>
    `;
  }).join('');

  wireStudyCardDropzones();
}

function enableKeyboardDropzone(element) {
  element.setAttribute('role', 'button');
  element.tabIndex = 0;
  element.addEventListener('keydown', event => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      element.click();
    }
  });
}

function wireStudyCardDropzones() {
  document.querySelectorAll('[data-card-action]').forEach(button => {
    button.addEventListener('click', () => {
      const sid = button.closest('[data-study-id]').dataset.studyId;
      const action = button.dataset.cardAction;
      if (action === 'collapse') {
        if (APP.collapsedStudies.has(sid)) APP.collapsedStudies.delete(sid);
        else APP.collapsedStudies.add(sid);
        renderStudyCards(APP.sessionState.studies);
        document.querySelector(`[data-study-id="${CSS.escape(sid)}"] [data-card-action="collapse"]`)?.focus();
      } else detachStudyFile(sid, action.slice('detach-'.length));
    });
  });
  document.querySelectorAll('.card-dropzone').forEach(el => {
    enableKeyboardDropzone(el);
    el.addEventListener('dragover', e => { e.preventDefault(); el.classList.add('dragover'); });
    el.addEventListener('dragleave', () => el.classList.remove('dragover'));
    el.addEventListener('drop', e => {
      e.preventDefault();
      el.classList.remove('dragover');
      const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (file) handleCardFileUpload(el.dataset.study, el.dataset.role, file);
    });
  });
}

function triggerStudyFile(studyId, role) {
  const prefix = role === 'matrix' ? 'file_mat_' : 'file_meta_';
  const el = document.getElementById(prefix + studyId);
  if (el) { el.value = ""; el.click(); }
}

async function addStudyCard() {
  if (!APP.sessionId) return;
  try {
    const res = await api(`/api/sessions/${APP.sessionId}/studies/create`, {
      method: 'POST', body: JSON.stringify({}),
    });
    updateSessionUI(res.session);
    setStatus(`Added ${res.study.display_name || res.study.study_id}. Upload its matrix and metadata below.`, 'info');
  } catch (e) { setStatus(e.message, 'err'); }
}

function toggleEditStudy(studyId) {
  if (APP.editingStudyIds.has(studyId)) APP.editingStudyIds.delete(studyId);
  else {
    APP.collapsedStudies.delete(studyId);
    APP.editingStudyIds.add(studyId);
  }
  renderStudyCards((APP.sessionState && APP.sessionState.studies) || []);
}

async function saveStudyDetails(studyId) {
  const newId = (document.getElementById('edit_id_' + studyId)?.value || '').trim();
  const displayName = (document.getElementById('edit_name_' + studyId)?.value || '').trim();
  const rep = document.getElementById('edit_rep_' + studyId)?.value || 'unknown';
  const ns = document.getElementById('edit_ns_' + studyId)?.value || 'ensembl_gene';
  try {
    const updated = await api(`/api/sessions/${APP.sessionId}/studies`, {
      method: 'POST',
      body: JSON.stringify({
        study_id: studyId,
        new_study_id: newId && newId !== studyId ? newId : undefined,
        display_name: displayName || newId || studyId,
        representation: rep,
        id_namespace: ns,
      }),
    });
    APP.editingStudyIds.delete(studyId);
    const s = await api(`/api/sessions/${APP.sessionId}`);
    updateSessionUI(s);
    setStatus(`Saved details for ${updated.display_name || updated.study_id}.`, 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

async function removeStudyCard(studyId) {
  const st = (APP.sessionState?.studies || []).find(item => item.study_id === studyId);
  if (st && (st.matrix_path || st.metadata_path)) {
    if (!window.confirm(`Remove study "${st.display_name || studyId}" from this workspace? Uploaded files stay preserved on disk.`)) {
      return;
    }
  }
  try {
    const s = await api(`/api/sessions/${APP.sessionId}/studies/${encodeURIComponent(studyId)}/remove`, {
      method: 'POST', body: '{}',
    });
    APP.editingStudyIds.delete(studyId);
    updateSessionUI(s);
    setStatus(`Removed study ${studyId}.`, 'info');
  } catch (e) { setStatus(e.message, 'err'); }
}

function fileStatus(sid, role) {
  return APP.uploadStates.get(JSON.stringify([sid,role])) || '';
}

function setFileStatus(sid, role, message) {
  APP.uploadStates.set(JSON.stringify([sid,role]), message);
  const element = document.querySelector(`[data-study-id="${CSS.escape(sid)}"] [data-file-status="${role}"]`);
  if (element) element.textContent = message;
}

async function detachStudyFile(sid, role) {
  if (!window.confirm('Detach this file from the study? The original file and previous run records are preserved.')) return;
  try {
    await api(`/api/sessions/${APP.sessionId}/studies`, {method:'POST', body:JSON.stringify({study_id:sid, remove_role:role})});
    setFileStatus(sid, role, 'File detached.');
    updateSessionUI(await api(`/api/sessions/${APP.sessionId}`));
    await loadStudyPreview(sid);
    setStatus('File detached from the study.', 'info');
  } catch (e) { setFileStatus(sid, role, e.message); setStatus(e.message, 'err'); }
}

async function handleCardFileUpload(studyId, role, file) {
  if (!file) return;
  const st = (APP.sessionState?.studies || []).find(item => item.study_id === studyId);
  if (st?.[role + '_path'] && !window.confirm('Replace this file? BioNexus preserves the original and requires a fresh assessment.')) return;
  try {
    setFileStatus(studyId, role, 'Uploading ' + file.name + '…');
    setStatus(`Uploading ${role} "${file.name}" for ${studyId}...`, 'info');
    const b64 = arrayBufferToBase64(await file.arrayBuffer());
    const body = { role, study_id: studyId, filename: file.name, content_base64: b64 };
    if (role === 'matrix' && st) {
      if (st.representation && st.representation !== 'unknown') body.representation = st.representation;
      if (st.id_namespace) body.id_namespace = st.id_namespace;
    }
    if (role === 'metadata' && st) {
      if (st.sample_column) body.sample_column = st.sample_column;
      if (st.tissue_column) body.tissue_column = st.tissue_column;
      if (st.condition_column) body.condition_column = st.condition_column;
    }
    const res = await api(`/api/sessions/${APP.sessionId}/upload`, { method: 'POST', body: JSON.stringify(body) });
    const s = await api(`/api/sessions/${APP.sessionId}`);
    updateSessionUI(s);
    document.getElementById('inspectStudySelect').value = studyId;
    document.getElementById('metaStudy').value = studyId;
    updateSelectedStudyBadges();
    setFileStatus(studyId, role, 'Upload saved. Checking sample matching…');
    await loadStudyPreview(studyId);
    setFileStatus(studyId, role, 'Upload saved.');
    setStatus(`Uploaded ${role} "${file.name}" for ${studyId} (SHA-256 ${res.sha256.slice(0, 12)}...).`, 'ok');
  } catch (e) { setFileStatus(studyId, role, 'Upload failed. ' + e.message); setStatus(e.message, 'err'); }
}

function openMetadataForStudy(studyId) {
  document.getElementById('metaStudy').value = studyId;
  syncMetadataStudySelectors();
  goPage('metadata');
}

async function inspectStudyOnMatrixPage(studyId) {
  document.getElementById('inspectStudySelect').value = studyId;
  await loadStudyPreview(studyId);
  setStatus(`Loaded preview for ${studyId} in Technical Details below.`, 'info');
}

function updateSessionUI(state) {
  const previous = APP.sessionState;
  const invalidated = previous?.session_id === state.session_id && previous.input_revision !== state.input_revision
    && (APP.lastRun || state.has_previous_runs);
  APP.sessionState = state;
  if (invalidated) markReassessment('The study inputs or evidence changed. Results from the previous inputs have been cleared.');
  document.getElementById('sessionPill').textContent = 'Session: ' + (state.session_id || '-');
  const studies = state.studies || [];
  const ann = state.annotation;
  const allDemo = ann && ann.origin === 'server_synthetic_demo' && studies.length && studies.every(s => s.origin === 'server_synthetic_demo');
  const dcPill = document.getElementById('dataClassPill');
  const integBadge = document.getElementById('integrateDataClassBadge');
  if (!studies.length) {
    dcPill.textContent = 'No Datasets Loaded'; dcPill.className = 'pill';
    if (integBadge) integBadge.textContent = 'Awaiting Datasets';
  } else if (allDemo) {
    dcPill.textContent = 'Synthetic Demo'; dcPill.className = 'pill teal';
    if (integBadge) integBadge.textContent = 'Synthetic Demo';
  } else {
    dcPill.textContent = `${studies.length} Study Card${studies.length === 1 ? '' : 's'}`; dcPill.className = 'pill teal';
    if (integBadge) integBadge.textContent = `${studies.length} User Stud${studies.length === 1 ? 'y' : 'ies'}`;
  }

  const annErr = state.default_reference_error;
  if (ann) {
    const verStatus = ann.verification_status || (ann.origin === 'verified_default_reference' ? 'verified_sha256' : ann.origin);
    document.getElementById('annInfo').innerHTML = `
      <div class="callout ok" style="margin-bottom:0;padding:10px 12px;">
        <strong>${esc(ann.label || ann.release)}</strong><br>
        <span class="muted" style="font-size:0.8rem;">
          Assembly: <strong>${esc(ann.assembly || ann.release)}</strong> &middot;
          Status: <strong>${esc(verStatus)}</strong> &middot;
          SHA-256: <code>${esc((ann.sha256 || '').slice(0, 16))}...</code>
          ${ann.entrez_column ? ` &middot; Entrez: <code>${esc(ann.entrez_column)}</code>` : ''}
        </span>
      </div>`;
    document.getElementById('annStatusBadge').textContent = ann.origin === 'verified_default_reference' ? 'Verified Default' : 'Pinned';
    document.getElementById('annStatusBadge').className = 'badge b-ok';
  } else {
    document.getElementById('annInfo').innerHTML = annErr
      ? `<div class="callout bad" style="margin-bottom:0;"><strong>Default Reference Verification Failed:</strong> ${esc(annErr)}</div>`
      : 'Annotation: none loaded yet.';
    document.getElementById('annStatusBadge').textContent = annErr ? 'Verification Failed' : 'Required';
    document.getElementById('annStatusBadge').className = 'badge ' + (annErr ? 'b-bad' : 'b-rev');
  }

  const selA = document.getElementById('inspectStudySelect');
  const selB = document.getElementById('metaStudy');
  const prevA = selA.value;
  const prevB = selB.value;
  const opts = studies.map(st => `<option value="${esc(st.study_id)}">${esc(st.display_name || st.study_id)} (${esc(st.representation || 'unverified')})</option>`).join('');
  selA.innerHTML = opts || '<option value="">(no studies yet)</option>';
  selB.innerHTML = opts || '<option value="">(no studies yet)</option>';
  if (prevA && studies.some(s => s.study_id === prevA)) selA.value = prevA;
  if (prevB && studies.some(s => s.study_id === prevB)) selB.value = prevB;

  renderStudyCards(studies);
  if (!studies.length) loadStudyPreview();
  updateSelectedStudyBadges();
  APP.additionalInfoRequests = state.additional_info_requests || [];
  renderDiscoverySummary();
  renderAdditionalInfo();
  renderSidebar();
}

function renderPinnedReferences() {
  const box = document.getElementById('pinnedReferenceBox');
  if (!box) return;
  const refs = APP.pinnedReferences || [];
  if (!refs.length) {
    box.innerHTML = '<div class="muted" style="font-size:0.8rem;">No local pinned reference catalog found; upload custom annotation below if needed.</div>';
    return;
  }
  box.innerHTML = refs.map(ref => `
    <div class="callout ok" style="margin-bottom:8px;padding:10px 12px;">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <div>
          <strong>${esc(ref.label)}</strong><br>
          <span class="muted" style="font-size:0.78rem;">Release: <code>${esc(ref.release)}</code> &middot; SHA-256: <code>${esc((ref.sha256 || '').slice(0, 16))}...</code></span>
        </div>
        <button class="cyan sm" onclick="selectPinnedReference('${esc(ref.reference_id)}')">Use Verified Human Reference</button>
      </div>
    </div>
  `).join('');
}

async function selectPinnedReference(referenceId) {
  try {
    setStatus('Pinning locally verified human annotation...', 'info');
    await api(`/api/sessions/${APP.sessionId}/select-reference`, {
      method: 'POST', body: JSON.stringify({ reference_id: referenceId }),
    });
    const s = await api(`/api/sessions/${APP.sessionId}`);
    updateSessionUI(s);
    setStatus('Pinned locally verified human annotation with SHA-256 verification.', 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

async function runAutoDiscovery() {
  if (!APP.sessionId) return;
  try {
    setStatus('Discovering GEO/SRA evidence and checking expression scales...', 'info');
    const res = await api(`/api/sessions/${APP.sessionId}/discover`, { method: 'POST', body: '{}' });
    const s = await api(`/api/sessions/${APP.sessionId}`);
    s.additional_info_requests = res.additional_info_requests || [];
    updateSessionUI(s);
    if ((s.studies || []).length) await loadStudyPreview();
    const hasMismatch = (s.studies || []).some(st => st.representation_review && st.representation_review.status === 'mismatch');
    if (hasMismatch) {
      setStatus('Discovery detected a representation mismatch. Please review it on Compatibility.', 'warn');
    } else {
      setStatus('Evidence lookup finished. Available and unavailable evidence is recorded in Technical details.', 'ok');
    }
  } catch (e) { setStatus(e.message, 'err'); }
}

function representationReviews() {
  const studies = APP.sessionState?.studies || [];
  return studies.filter(st => st.representation_review || st.representation_resolution).map(st => {
    const choice = st.representation_resolution;
    if (!st.representation_review && choice) {
      const url = safeHttpUrl(choice.source_url || choice.source);
      return `<details class="tech" style="margin-bottom:14px;"><summary>Representation confirmed &middot; ${esc(st.study_id)} &middot; ${esc(choice.detected)}</summary>
        <p class="muted" style="margin:8px 0 4px;">Original user declaration: <strong>${esc(choice.declared)}</strong> &rarr; Confirmed detected representation: <strong>${esc(choice.detected)}</strong>.</p>
        <p class="muted" style="margin:4px 0;">Source: ${esc(choice.source_name || 'Authoritative source')}
          ${url ? ` &middot; <a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(url)}</a>` : ''}</p>
        <p class="muted" style="margin:4px 0;">The confirmed representation is active for this session. Scientific gates still determine eligibility.</p>
        <code>${esc(choice.sha256)}</code></details>`;
    }
    const r = st.representation_review;
    const url = safeHttpUrl(r.source_url || r.source);
    if (r.status === 'uncertain') {
      return `<div class="callout warn">
        <strong>Detected Data Information &middot; ${esc(st.study_id)} (Uncertain)</strong>
        <p style="margin:6px 0;">User-declared representation: <strong>${esc(r.declared)}</strong> &middot; Detected representation: <strong>Uncertain</strong></p>
        <p class="muted" style="margin:4px 0;">${esc(r.reason || 'No authoritative source verified this file unambiguously.')} Review the original file and its provenance before continuing.</p>
      </div>`;
    }
    return `<div class="callout warn">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <strong>Representation Mismatch &middot; Detected Data Information (${esc(st.study_id)})</strong>
        <span class="badge b-rev">${esc(r.verification_status || 'source_verified')}</span>
      </div>
      <div class="kpis" style="margin-top:10px;">
        <div class="kpi"><div class="lbl">User-declared type</div><div class="val">${esc(r.declared)}</div></div>
        <div class="kpi"><div class="lbl">Detected type</div><div class="val">${esc(r.detected)}</div></div>
        <div class="kpi"><div class="lbl">Source</div><div class="val" style="font-size:0.95rem;">${esc(r.source_name || 'NCBI GEO rnaseq_counts')}</div></div>
        <div class="kpi"><div class="lbl">Confidence / Verification</div><div class="val" style="font-size:0.95rem;">${esc(r.verification_status || 'source_verified')}</div></div>
      </div>
      <p style="margin:6px 0;"><strong>Supporting evidence:</strong> ${esc(r.evidence_statement || ('File SHA-256 matches authoritative source labeled ' + r.detected + '.'))}
        ${url ? `<br>Source URL: <a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(url)}</a>` : ''}</p>
      <p class="muted" style="margin:4px 0;">Expression units determine which transformations are safe. Confirm the verified units to reassess this study, or keep your declaration for manual review. Your uploaded file stays unchanged.</p>
      ${r.status === 'kept' ? '<p><strong>Status:</strong> Current declaration kept; the mismatch remains unresolved for safety.</p>' : ''}
      <details class="tech" style="margin:6px 0 10px;"><summary>File SHA-256 Pin</summary><code>${esc(r.sha256)}</code></details>
      <div class="btns">
        <button class="primary" data-review-id="${esc(st.study_id)}" onclick="resolveRepresentation(this, 'confirm')">Use detected representation and reassess</button>
        <button class="outline" data-review-id="${esc(st.study_id)}" onclick="resolveRepresentation(this, 'keep')">Keep my original declaration</button>
      </div>
    </div>`;
  }).join('');
}

async function resolveRepresentation(button, action) {
  const studyId = button.dataset.reviewId;
  const review = APP.sessionState?.studies.find(st => st.study_id === studyId)?.representation_review;
  if (!review) return;
  button.disabled = true;
  try {
    const state = await api(`/api/sessions/${APP.sessionId}/representation-review`, {
      method: 'POST',
      body: JSON.stringify({
        study_id: studyId, action, declared: review.declared, detected: review.detected, sha256: review.sha256,
      }),
    });
    if (action === 'confirm') clearRunView();
    updateSessionUI(state);
    renderCompatibilityPage();
    if (action === 'keep') {
      setStatus('Kept your current declaration. Mismatch stays flagged for review.', 'warn');
      return;
    }
    goPage('compatibility');
    await runEngine('assess');
  } catch (e) { setStatus(e.message, 'err'); }
  finally { button.disabled = false; }
}

function renderDiscoverySummary() {
  const box = document.getElementById('discoverySummaryBox');
  if (!box) return;
  const studies = (APP.sessionState && APP.sessionState.studies) || [];
  const withDisc = studies.filter(s => s.discovery_provenance);
  if (!withDisc.length) {
    box.innerHTML = '<p class="muted" style="margin:0;">Run Auto-Discover GEO/SRA Evidence to populate repository provenance.</p>';
    return;
  }
  box.innerHTML = withDisc.map(st => {
    const dp = st.discovery_provenance || {};
    return `<div class="callout info" style="padding:10px 12px;margin-bottom:8px;">
      <strong><code>${esc(st.study_id)}</code></strong>
      ${dp.gse ? ` &middot; GEO: <code>${esc(dp.gse)}</code>` : ''}
      ${dp.bioproject ? ` &middot; BioProject: <code>${esc(dp.bioproject)}</code>` : ''}
      &middot; Scale: <strong>${esc(dp.expression_scale_status || st.representation || 'unknown')}</strong> (${esc(dp.expression_scale_verification || 'unavailable')})
    </div>`;
  }).join('');
}

function additionalInfoQuestions() {
  const reviews = APP.sessionState?.studies || [];
  return (APP.additionalInfoRequests || []).filter(item => item.field !== 'representation'
    || !reviews.some(st => st.study_id === item.study_id && st.representation_review
      && (st.representation_review.status !== 'uncertain' || st.policy_triggers?.scale_contradicted)));
}

function renderAdditionalInfo() {
  const reqs = additionalInfoQuestions();
  for (const [cardId, boxId, prefix] of [
    ['additionalInfoCardMeta', 'additionalInfoBoxMeta', 'aiMeta'],
    ['additionalInfoCardCompat', 'additionalInfoBoxCompat', 'aiCompat'],
  ]) {
    const card = document.getElementById(cardId);
    const box = document.getElementById(boxId);
    if (!card || !box) continue;
    if (!reqs.length) { card.style.display = 'none'; box.innerHTML = ''; continue; }
    card.style.display = 'block';
    box.innerHTML = reqs.map((item, idx) => {
      const inpId = `${prefix}_val_${idx}`;
      const ratId = `${prefix}_rat_${idx}`;
      const optsHtml = (item.options || []).map(op =>
        `<option value="${esc(op)}" ${op === item.suggested_value ? 'selected' : ''}>${esc(op)}</option>`
      ).join('');
      return `<div class="callout warn" style="margin-bottom:10px;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <strong>${esc(item.title)}</strong>
          <span class="badge b-rev">${esc(item.category)} &middot; ${esc(item.study_id)}</span>
        </div>
        <p style="margin:6px 0;">${esc(item.why_needed)}</p>
        <div class="field-grid">
          <div><label for="${inpId}">Selection</label><select id="${inpId}">${optsHtml}</select></div>
          <div><label for="${ratId}">Optional Note</label><input id="${ratId}" placeholder="Recorded in provenance"></div>
        </div>
      </div>`;
    }).join('') + `<div class="btns"><button class="primary" onclick="submitAdditionalInfo('${prefix}')">Save Dataset Information</button></div>`;
  }
}

async function submitAdditionalInfo(prefix) {
  const reqs = additionalInfoQuestions();
  if (!reqs.length) return;
  const answers = reqs.map((item, idx) => ({
    item_id: item.item_id, study_id: item.study_id, field: item.field,
    value: document.getElementById(`${prefix}_val_${idx}`)?.value || item.suggested_value,
    rationale: (document.getElementById(`${prefix}_rat_${idx}`)?.value || '').trim(),
    skipped: false,
  }));
  try {
    setStatus('Saving dataset clarifications...', 'info');
    const res = await api(`/api/sessions/${APP.sessionId}/additional-info`, {
      method: 'POST', body: JSON.stringify({ answers }),
    });
    const s = await api(`/api/sessions/${APP.sessionId}`);
    s.additional_info_requests = res.additional_info_requests || [];
    updateSessionUI(s);
    setStatus('Saved additional information cleanly.', 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

function wireDropzone(id, callback) {
  const el = document.getElementById(id);
  if (!el) return;
  enableKeyboardDropzone(el);
  el.addEventListener('dragover', e => { e.preventDefault(); el.classList.add('dragover'); });
  el.addEventListener('dragleave', () => el.classList.remove('dragover'));
  el.addEventListener('drop', e => {
    e.preventDefault(); el.classList.remove('dragover');
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) callback(e.dataTransfer.files[0]);
  });
}

function arrayBufferToBase64(buf) {
  const bytes = new Uint8Array(buf);
  let bin = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  return btoa(bin);
}

async function handleAnnotationUpload(file) {
  if (!file) return;
  try {
    const b64 = arrayBufferToBase64(await file.arrayBuffer());
    const body = {
      role: 'annotation',
      filename: file.name,
      content_base64: b64,
      release: document.getElementById('annRelease').value.trim() || 'custom-annotation',
      gene_id_column: document.getElementById('annGeneCol').value.trim() || 'gene_id',
      symbol_column: document.getElementById('annSymCol').value.trim() || 'gene_name',
    };
    const entrezCol = document.getElementById('annEntrezCol').value.trim();
    if (entrezCol) body.entrez_column = entrezCol;
    const res = await api(`/api/sessions/${APP.sessionId}/upload`, { method: 'POST', body: JSON.stringify(body) });
    const s = await api(`/api/sessions/${APP.sessionId}`);
    updateSessionUI(s);
    setStatus(`Pinned annotation "${file.name}" (SHA-256 ${res.sha256.slice(0, 12)}...).`, 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

async function handleMetadataUpload(file) {
  if (!file) return;
  const sid = document.getElementById('metaStudy').value;
  if (!sid) { setStatus('Add or select a study first before uploading metadata.', 'err'); return; }
  try {
    const b64 = arrayBufferToBase64(await file.arrayBuffer());
    await api(`/api/sessions/${APP.sessionId}/upload`, {
      method: 'POST',
      body: JSON.stringify({
        role: 'metadata', study_id: sid, filename: file.name, content_base64: b64,
        sample_column: document.getElementById('metaSampleCol').value.trim() || 'sample_id',
        tissue_column: document.getElementById('metaTissueCol').value.trim() || 'tissue',
        condition_column: document.getElementById('metaCondCol').value.trim() || 'condition',
      }),
    });
    const s = await api(`/api/sessions/${APP.sessionId}`);
    updateSessionUI(s);
    await loadStudyPreview(sid);
    setStatus(`Uploaded metadata "${file.name}" for ${sid}.`, 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

async function handleDecisionsUpload(file) {
  if (!file) return;
  const sid = document.getElementById('metaStudy').value;
  if (!sid) { setStatus('Select a study first before uploading a Decision Artifact.', 'err'); return; }
  try {
    const b64 = arrayBufferToBase64(await file.arrayBuffer());
    await api(`/api/sessions/${APP.sessionId}/upload`, {
      method: 'POST', body: JSON.stringify({ role: 'decisions', study_id: sid, filename: file.name, content_base64: b64 }),
    });
    updateSessionUI(await api(`/api/sessions/${APP.sessionId}`));
    setStatus(`Uploaded Decision Artifact for ${sid}.`, 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

async function handleClaimsUpload(file) {
  if (!file) return;
  const sid = document.getElementById('metaStudy').value;
  if (!sid) { setStatus('Select a study first before uploading a J-02 Claims Artifact.', 'err'); return; }
  try {
    const b64 = arrayBufferToBase64(await file.arrayBuffer());
    const res = await api(`/api/sessions/${APP.sessionId}/upload`, {
      method: 'POST', body: JSON.stringify({ role: 'claims', study_id: sid, filename: file.name, content_base64: b64 }),
    });
    updateSessionUI(await api(`/api/sessions/${APP.sessionId}`));
    setStatus(`Pinned J-02 claims "${file.name}" for ${sid} (SHA-256 ${res.sha256.slice(0, 12)}...).`, 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

function updateSelectedStudyBadges() {
  const badge = document.getElementById('claimsStatusBadge');
  if (!badge) return;
  const sid = document.getElementById('metaStudy').value;
  const st = (APP.sessionState && APP.sessionState.studies || []).find(item => item.study_id === sid);
  const hasClaims = Boolean(st && (st.claims_path || (st.j02_claims && Object.keys(st.j02_claims).length)));
  badge.textContent = hasClaims ? 'Pinned' : 'Optional';
  badge.className = 'badge ' + (hasClaims ? 'b-ok' : 'b-muted');
}

async function saveMetadataColumns() {
  const sid = document.getElementById('metaStudy').value;
  if (!sid) return;
  try {
    await api(`/api/sessions/${APP.sessionId}/studies`, {
      method: 'POST',
      body: JSON.stringify({
        study_id: sid,
        sample_column: document.getElementById('metaSampleCol').value.trim() || 'sample_id',
        tissue_column: document.getElementById('metaTissueCol').value.trim() || 'tissue',
        condition_column: document.getElementById('metaCondCol').value.trim() || 'condition',
      }),
    });
    updateSessionUI(await api(`/api/sessions/${APP.sessionId}`));
    await loadStudyPreview(sid);
    setStatus(`Updated metadata column mapping for ${sid}.`, 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}

async function syncMetadataStudySelectors() {
  const sid = document.getElementById('metaStudy').value;
  updateSelectedStudyBadges();
  if (!sid) { await loadStudyPreview(); return; }
  document.getElementById('inspectStudySelect').value = sid;
  document.getElementById('metadataMatchDetails').textContent = 'Checking sample matching…';
  document.getElementById('metadataCompactPreview').replaceChildren();
  await loadStudyPreview(sid);
}

async function loadStudyPreview(explicitSid = null) {
  const sid = explicitSid || document.getElementById('inspectStudySelect').value;
  const requestId = (APP.previewRequest || 0) + 1;
  APP.previewRequest = requestId;
  if (!sid) {
    renderMetadataInspection({study:{study_id:'', display_name:'No study selected'},metadata:null});
    document.getElementById('matrixPreviewBox').replaceChildren();
    return;
  }
  document.getElementById('inspectStudySelect').value = sid;
  document.getElementById('metaStudy').value = sid;
  updateSelectedStudyBadges();
  try {
    const data = await api(`/api/sessions/${APP.sessionId}/studies/${encodeURIComponent(sid)}/preview`);
    if (APP.previewRequest !== requestId) return;
    renderMatrixInspection(data);
    renderMetadataInspection(data);
  } catch (e) {
    document.getElementById('matrixPreviewBox').innerHTML = `<div class="callout warn">${esc(e.message)}</div>`;
  }
}

function renderMatrixInspection(d) {
  const box = document.getElementById('matrixPreviewBox');
  const m = d.matrix;
  if (!m) { box.innerHTML = '<p class="muted">No matrix uploaded for this study.</p>'; return; }
  if (m.parse_error) { box.innerHTML = `<div class="callout bad"><strong>Detected Problem:</strong> ${esc(m.parse_error)}</div>`; return; }
  const nf = m.numeric_facts || {};
  let html = `<div class="kpis">
    <div class="kpi"><div class="lbl">Dimensions</div><div class="val">${esc(m.rows)} &times; ${esc(m.cols)}</div></div>
    <div class="kpi"><div class="lbl">Format</div><div class="val">${esc(m.format)}</div></div>
    <div class="kpi"><div class="lbl">Numeric Values</div><div class="val" style="font-size:0.95rem;">${nf.all_integers ? 'Exact integers' : 'Decimals'}</div></div>
    <div class="kpi"><div class="lbl">Missing (NA)</div><div class="val">${esc(nf.na_count || 0)}</div></div>
  </div>`;
  if (m.preview_rows && m.preview_rows.length) {
    html += `<div class="table-wrap"><table><thead><tr><th>Gene ID</th>` +
      m.preview_headers.map(h => `<th>${esc(h)}</th>`).join('') + `</tr></thead><tbody>` +
      m.preview_rows.slice(0, 12).map(r => `<tr><td><code>${esc(r.gene_id)}</code></td>` +
        r.values.map(v => `<td>${esc(v)}</td>`).join('') + `</tr>`).join('') + `</tbody></table></div>`;
  }
  box.innerHTML = html;
}

function renderMetadataInspection(d) {
  document.getElementById('metaInspectLabel').textContent = 'Study: ' + (d.study.display_name || d.study.study_id);
  document.getElementById('metaSampleCol').value = d.study.sample_column || 'sample_id';
  document.getElementById('metaTissueCol').value = d.study.tissue_column || 'tissue';
  document.getElementById('metaCondCol').value = d.study.condition_column || 'condition';
  const md = d.metadata;
  const compact = document.getElementById('metadataCompactPreview');
  compact.replaceChildren();
  document.getElementById('metadataColumnNames').innerHTML = (md?.columns || []).map(col => '<option value="' + esc(col) + '"></option>').join('');
  const kpiBox = document.getElementById('metadataMatchKpis');
  const detBox = document.getElementById('metadataMatchDetails');
  const tblBox = document.getElementById('metadataPreviewTable');
  if (!md) {
    kpiBox.innerHTML = ''; detBox.innerHTML = '<div class="callout warn">No metadata uploaded yet for this study.</div>';
    tblBox.innerHTML = ''; return;
  }
  if (md.error) { tblBox.replaceChildren(); kpiBox.innerHTML = ''; detBox.innerHTML = `<div class="callout bad">${esc(md.error)}</div>`; tblBox.innerHTML = ''; return; }
  const sm = md.sample_matching || {};
  const dups = (sm.duplicate_metadata_ids || []).length;
  const blanks = sm.blank_metadata_ids || 0;
  const extra = (sm.metadata_only || []).length;
  const missing = (sm.matrix_only || []).length;
  kpiBox.innerHTML = `
    <div class="kpi"><div class="lbl">Matrix samples</div><div class="val">${esc(sm.matrix_total || d.matrix?.cols || 0)}</div></div>
    <div class="kpi"><div class="lbl">Metadata rows</div><div class="val">${esc(md.row_count ?? sm.metadata_total ?? 0)}</div></div>
    <div class="kpi"><div class="lbl">Matched</div><div class="val">${esc(sm.matched_count || 0)} / ${esc(sm.matrix_total || 0)}</div></div>
    <div class="kpi"><div class="lbl">Missing</div><div class="val">${esc(missing)}</div></div>
    <div class="kpi"><div class="lbl">Duplicate</div><div class="val">${esc(dups)}</div></div>
    <div class="kpi"><div class="lbl">Invalid</div><div class="val">${esc(dups + blanks + extra)}</div></div>
  `;
  detBox.innerHTML = !d.matrix ? '<div class="callout info">Upload this study’s expression matrix to compare sample IDs.</div>' : (missing || extra || dups || blanks)
    ? `<div class="callout warn"><strong>Sample Matching Notice:</strong> ${missing} matrix sample(s) missing from metadata, ${extra} unmatched metadata row(s), ${dups} duplicate ID(s), ${blanks} blank ID(s). BioNexus never discards or guesses sample identities.</div>`
    : `<div class="callout ok">All matrix samples matched cleanly under column <code>${esc(d.study.sample_column)}</code>.</div>`;
  if (sm.matrix_total) detBox.insertAdjacentHTML('beforeend', '<progress class="match-meter" aria-label="Matched samples" max="' + esc(sm.matrix_total) + '" value="' + esc(sm.matched_count || 0) + '"></progress>');
  const sampleCol = d.study.sample_column || 'sample_id';
  const visibleCols = [sampleCol, d.study.tissue_column, d.study.condition_column]
    .filter((col,i,cols) => md.columns.includes(col) && cols.indexOf(col) === i);
  const compactCols = visibleCols.length ? visibleCols : md.columns.slice(0,3);
  const matchStatus = row => {
    const id = (row[sampleCol] || '').trim();
    if (!md.columns.includes(sampleCol)) return 'Mapping needed';
    if (!id) return 'Invalid (blank)';
    if ((sm.duplicate_metadata_ids || []).includes(id)) return 'Duplicate';
    if ((sm.metadata_only || []).includes(id)) return 'No matrix match';
    return sm.matrix_total ? 'Matched' : 'Matrix needed';
  };
  if (compactCols.length) compact.innerHTML = '<table><thead><tr>' +
    compactCols.map(col => '<th>' + esc(col) + '</th>').join('') + '<th>Sample ID status</th></tr></thead><tbody>' +
    md.preview_rows.slice(0,5).map(row => '<tr>' + compactCols.map(col => '<td>' + esc(row[col]) + '</td>').join('')
      + '<td><span class="preview-badge">' + esc(matchStatus(row)) + '</span></td></tr>').join('') + '</tbody></table>';
  tblBox.innerHTML = md.columns.length
    ? `<table><thead><tr>${md.columns.map(c => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>` +
      md.preview_rows.map(row => `<tr>${md.columns.map(c => `<td>${esc(row[c])}</td>`).join('')}</tr>`).join('') + `</tbody></table>`
    : '<p class="muted" style="padding:10px;">Empty metadata table.</p>';
}

async function runSelectedIntake() {
  const sid = document.getElementById('inspectStudySelect').value;
  if (!sid) return;
  try {
    setStatus(`Running M1 Intake checks on ${sid}...`, 'info');
    const r = await api(`/api/sessions/${APP.sessionId}/intake`, { method: 'POST', body: JSON.stringify({ study_id: sid }) });
    APP.lastIntake = r;
    const rows = (r.records || []).map(rec => `<tr>
      <td><code>${esc(rec.check_id)}</code></td><td><code>${esc(rec.rule_id)}</code></td>
      <td>${stateBadge(rec.outcome)}</td><td>${esc(rec.decision_basis)}</td>
    </tr>`).join('');
    document.getElementById('intakeResultBox').innerHTML = `
      <div class="callout"><strong>M1 Intake (${esc(r.study_id)}):</strong> ${stateBadge(r.state)}</div>
      <div class="table-wrap"><table><thead><tr><th>Check ID</th><th>Rule</th><th>Outcome</th><th>Decision Basis</th></tr></thead><tbody>${rows}</tbody></table></div>
    `;
    setStatus(`Intake completed for ${sid}: ${r.state}.`, 'info');
  } catch (e) { setStatus(e.message, 'err'); }
}

function clearRunView() {
  APP.lastRun = null; APP.lastResults = null; APP.attemptOutcome = null; APP.lastXlsx = null; APP.lastExport = null;
  APP.assessmentError = null;
  APP.preparationReviewed = false;
  APP.exportAttempts = {};
  const xl = document.getElementById('xlsxExportResult'); if (xl) xl.replaceChildren();
  const zp = document.getElementById('zipExportResult'); if (zp) zp.replaceChildren();
}

function integrationNotice(outcome) {
  if (outcome.execution === 'BLOCKED') return ['Integration blocked — no matrix was built.', 'warn'];
  if (outcome.validation === 'FAIL') return ['Matrix validation failed.', 'err'];
  if (outcome.verification === 'FAILED') return ['Run-file verification failed. Matrix status unavailable.', 'err'];
  if (outcome.matrix === 'Matrix built' && outcome.validation === 'PASS' && outcome.verification === 'VERIFIED') return ['Matrix built and validated.', 'ok'];
  if (outcome.matrix === 'Matrix not built') return ['Integration finished; no matrix was built.', 'info'];
  return ['Integration finished. Check matrix and validation status below.', 'info'];
}

async function runEngine(mode) {
  if (APP.running) return;
  if (mode === 'integrate' && !eligiblePlan()) {
    setStatus('Assess compatibility for the current inputs and target before building.', 'warn');
    return;
  }
  const body = {
    mode, space: currentSpace(),
    input_revision: APP.sessionState?.input_revision,
    offset_c: currentOffset(),
  };
  const ownerAuth = document.getElementById('ownerAuth').value.trim();
  if (ownerAuth) body.owner_authorization = ownerAuth;
  if (mode === 'integrate') body.assessment_run_id = APP.lastRun.run_id;
  const requestSession = APP.sessionId;
  const {annotation, studies = []} = APP.sessionState || {};
  if (annotation?.origin === 'server_synthetic_demo' && studies.length
      && studies.every(study => study.origin === 'server_synthetic_demo')) body.data_class = 'synthetic';
  const controls = [document.getElementById('btnAssess'), document.getElementById('btnExecuteIntegrate')];
  controls.forEach(button => { if (button) button.disabled = true; });
  APP.running = mode;
  APP.assessmentError = null;
  clearRunView();
  renderSidebar();
  renderIntegratePage();
  let completed = false;
  try {
    setStatus(mode === 'assess' ? 'Assessing compatibility across studies...' : 'Building and validating matrix...', 'info');
    const r = await api(`/api/sessions/${APP.sessionId}/run`, {method: 'POST', body: JSON.stringify(body)});
    completed = true;
    const result = await api(`/api/sessions/${requestSession}/runs/${r.run_id}/results`);
    const state = await api(`/api/sessions/${requestSession}`);
    if (requestSession !== APP.sessionId) return;
    updateSessionUI(state);
    if (!state.engine_runs.some(run => run.run_id === r.run_id) || !savedPlanMatches(r.summary)) {
      markReassessment('Inputs or target settings changed while the run was in progress.');
      return;
    }
    APP.lastRun = r;
    APP.lastResults = result;
    APP.needsAssessment = null;
    const outcome = APP.lastResults.outcome;
    if (mode === 'integrate') {
      goPage('results');
      setStatus(...integrationNotice(outcome));
    } else {
      const failed = outcome.verification === 'FAILED';
      setStatus(failed ? 'Assessment verification failed.' : 'Compatibility assessment complete.', failed ? 'err' : 'info');
    }
  } catch (e) {
    if (requestSession !== APP.sessionId) return;
    if (e.code === 'STALE_INPUTS' || e.code === 'STALE_PLAN') {
      updateSessionUI(await api(`/api/sessions/${requestSession}`));
      markReassessment(e.message);
    }
    if (mode === 'assess') APP.assessmentError = e.message;
    if (mode === 'integrate') {
      const blocked = e.code === 'UNAUTHORIZED_REAL_DATA';
      const invalid = e.code === 'V01_FAILED';
      APP.attemptOutcome = {
        matrix: blocked ? 'Matrix blocked' : invalid ? 'Matrix not built' : 'Matrix unavailable',
        execution: completed ? 'COMPLETED' : blocked ? 'BLOCKED' : 'FAILED',
        validation: invalid ? 'FAIL' : blocked ? 'NOT APPLICABLE' : 'NOT RUN',
        verification: 'NOT RUN', reason: e.message,
      };
      goPage('results');
    }
    setStatus(mode === 'integrate' && APP.attemptOutcome?.execution === 'BLOCKED'
      ? 'Integration blocked — no matrix was built.' : e.message, 'err');
  } finally {
    APP.running = null;
    controls.forEach(button => { if (button) button.disabled = false; });
    refreshWorkflow();
  }
}

function setCompatFilter(f) { APP.compatFilter = f; renderCompatibilityPage(); }

function plainExplanationForPair(item) {
  const state = item.state;
  const nonPass = (item.records || []).filter(r => r.outcome !== 'pass');
  if (state === 'compatible') return 'All technical, representation, annotation, and common-tissue checks passed.';
  if (state === 'compatible_with_warnings') return 'Compatible with documented limitations: ' + (nonPass.map(r => r.decision_basis).filter(Boolean).slice(0, 2).join('; ') || 'methodological nuance recorded.');
  if (state === 'requires_manual_review') return 'Paused awaiting evidence or a decision: ' + (nonPass.map(r => r.decision_basis).filter(Boolean).slice(0, 2).join('; ') || 'see information needed below.');
  return 'Blocked by a scientific or structural conflict: ' + (nonPass.map(r => r.decision_basis).filter(Boolean).slice(0, 2).join('; ') || 'see findings.');
}

function renderCompatibilityPage() {
  const r = APP.lastRun;
  const banner = document.getElementById('compatOutcomeBanner');
  document.getElementById('compatRepresentationReview').innerHTML = representationReviews();
  document.querySelectorAll('[data-pair-filter]').forEach(button => button.setAttribute('aria-pressed',
    String(button.dataset.pairFilter === APP.compatFilter)));
  const pairsBox = document.getElementById('compatPairsBox');
  const qBox = document.getElementById('unlockQuestionsBox');
  const verified = r && APP.lastResults?.outcome?.verification === 'VERIFIED';
  document.getElementById('btnAssess').className = verified ? 'outline' : 'primary';
  if (!verified) {
    const heading = APP.assessmentError || r ? 'Assessment failed' : 'Assessment incomplete';
    const reason = APP.assessmentError || (r ? 'Run-file verification did not pass.' : 'Choose your target space and assess the current studies to find out which can proceed together.');
    banner.innerHTML = '<div class="decision-panel attention"><h2>' + heading + '</h2><p>' + esc(reason) + '</p></div>';
    pairsBox.innerHTML = '<p class="muted">Run compatibility assessment above to view study pair results.</p>';
    qBox.innerHTML = '<p class="muted">No unlock questions yet.</p>';
    return;
  }
  const s = r.summary;
  const group = (s.planned_groups || [])[0];
  const allPairs = r.compatibility || [];
  const counts = Object.keys(COMPAT_LABELS).map(st => esc(COMPAT_LABELS[st]) + ': ' + allPairs.filter(p => p.state === st).length);
  const warnings = group ? allPairs.filter(p => p.state === 'compatible_with_warnings'
    && p.pair.every(st => group.studies.includes(st))) : [];

  const needsReview = allPairs.some(pair => pair.state === 'requires_manual_review') ||
    APP.sessionState?.studies.some(st => st.representation_review);
  const label = group ? (warnings.length ? 'Eligible group found with warnings' : 'Eligible group found')
    : needsReview ? 'Manual review needed' : 'No eligible group found';
  const groupDetails = APP.lastResults?.groups?.groups?.find(item => item.group_id === group?.group_id);
  const limitations = groupDetails?.j03_limitations?.items?.length;
  banner.innerHTML = `<div class="decision-panel ${!group || warnings.length ? 'attention' : ''}">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
      <h2 style="margin:0;">${label}</h2>
      <span class="badge ${group ? 'b-ok' : 'b-warn'}">${esc(s.studies_uploaded || 0)} studies assessed &middot; ${esc(s.space)}</span>
    </div>
    <p style="margin:8px 0;">${group
      ? 'Planned group: <strong>' + esc(group.studies.join(', ')) + '</strong> · ' + group.studies.length + ' studies · ' +
        esc(group.samples) + ' samples · ' + esc(group.shared_genes) + ' shared genes · ' + warnings.length + ' pair warnings' +
        (Number.isInteger(limitations) ? ' · ' + limitations + ' documented limitations' : '') + '.'
      : 'No compatible multi-study group qualified in ' + esc(s.space) + '.'}</p>
    <p class="muted" style="margin:4px 0;">${counts.join(' &middot; ')}</p>
    ${warnings.length ? '<div class="callout warn" style="margin-top:10px;"><strong>Material Warnings &amp; Limitations:</strong><ul style="margin:6px 0 0 18px;">'
      + warnings.map(p => '<li><strong>' + esc(p.pair.join(' / ')) + ':</strong> ' + esc(plainExplanationForPair(p)) + '</li>').join('') + '</ul></div>' : ''}
    <div class="btns">${group
      ? '<button class="primary" onclick="goPage(\'transform\')">Continue to Preparation &rarr;</button>'
      : '<button class="primary" onclick="document.getElementById(\'compatBlockers\').focus()">Review what needs attention</button>'}</div>
  </div>`;

  const filtered = APP.compatFilter === 'all' ? allPairs : allPairs.filter(p => p.state === APP.compatFilter);
  pairsBox.innerHTML = filtered.length
    ? `<div class="table-wrap"><table><thead><tr><th>Study Pair</th><th>Outcome</th><th>Gate</th><th>Plain-Language Explanation &amp; Technical Details</th></tr></thead><tbody>` +
      filtered.map(item => {
        const j01 = item.j01_grades || {};
        const j01Str = j01.T ? `T=${j01.T}, Q=${j01.Q}, J=${j01.J}` : '-';
        const recs = (item.records || []).map(rec => `<tr><td><code>${esc(rec.check_id)}</code></td><td><code>${esc(rec.rule_id)}</code></td><td>${stateBadge(rec.outcome)}</td><td>${esc(rec.decision_basis)}</td></tr>`).join('');
        return `<tr>
          <td><code>${esc((item.pair || []).join(' | '))}</code></td>
          <td>${stateBadge(item.state)}</td>
          <td>${item.passes_integration_gate ? '<span class="badge b-ok">Gate Open</span>' : '<span class="badge b-muted">Gate Closed</span>'}</td>
          <td>
            <div>${esc(plainExplanationForPair(item))}</div>
            <details class="tech"><summary>Technical Details &middot; Inspect scientific findings (${esc(j01Str)})</summary>
              <div class="table-wrap" style="margin-top:8px;"><table><thead><tr><th>Check</th><th>Rule</th><th>Outcome</th><th>Decision Basis</th></tr></thead><tbody>${recs}</tbody></table></div>
            </details>
          </td>
        </tr>`;
      }).join('') + `</tbody></table></div>`
    : '<p class="muted">No study pairs match this filter.</p>';

  const qs = r.questions || [];
  qBox.innerHTML = qs.length
    ? `<div class="table-wrap"><table><thead><tr><th>Rank</th><th>Study</th><th>Question</th><th>Potential Samples Unlocked</th></tr></thead><tbody>` +
      qs.map(q => `<tr><td>${esc(q.rank)}</td><td><code>${esc(q.study)}</code></td><td>${esc(q.question)} <span class="muted">(${esc(q.rule_id)})</span></td><td>${esc(q.samples_unlocked)}</td></tr>`).join('') + `</tbody></table></div>`
    : '<p class="muted">No open unlock questions.</p>';
}

function renderTransformPage() {
  const spaceSel = document.getElementById('prepSpaceView');
  const space = currentSpace();
  const continueButton = document.getElementById('btnContinueIntegration');
  continueButton.disabled = !eligiblePlan() || !!APP.running;
  continueButton.title = eligiblePlan() ? '' : 'Assess compatibility for the selected target first.';
  if (spaceSel) spaceSel.value = space;
  const planBox = document.getElementById('prepPlanVisual');
  if (planBox) {
    const appliedBySpace = {
      'SP-T': [
        'T-02 per-sample closure to TPM = 1,000,000 over each FPKM/RPKM study\'s own uploaded feature universe',
        'T-03 shared log transformation log2(TPM + c_T) across shared genes',
        'Deterministic gene ID mapping (N-01 / N-02 / N-03) and V-01 matrix verification',
      ],
      'SP-P': [
        'T-01 exact CPM scaling per study without modifying raw library ratios',
        'T-03 shared log transformation log2(CPM + c_P) across shared genes',
        'Deterministic gene ID mapping (N-01 / N-02 / N-03) and V-01 matrix verification',
      ],
      'SP-C': [
        'Exact non-negative integer raw counts preserved without closure or log scaling',
        'Deterministic gene ID mapping (N-01 / N-02 / N-03) and exact int64 V-01 verification',
      ],
    };
    planBox.innerHTML = `
      <div class="callout info"><strong>Selected Target Space: ${esc(space)}</strong> &mdash; Prepares studies deterministically without altering uploaded files or silently adjusting biological batch effects.</div>
      <div class="grid-2">
        <div class="callout ok" style="margin-bottom:0;">
          <strong>Planned transformations</strong>
          <ul style="margin:6px 0 0 18px;">${(appliedBySpace[space] || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>
        </div>
        <div class="callout warn" style="margin-bottom:0;">
          <strong>Not applied</strong>
          <ul style="margin:6px 0 0 18px;">
            <li><strong>Batch Correction (B-01..B-04 / ComBat-seq):</strong> Disabled by default in V1; no batch adjustment is applied to your integrated matrix.</li>
            <li>No zero-filling, NA imputation, count rounding, or sample dropping.</li>
          </ul>
        </div>
      </div>
      ${eligiblePlan() ? '<p class="muted">This plan applies to the currently eligible group. Results records which steps actually ran.</p>'
        : '<div class="callout warn">Assess compatibility for the selected target to unlock integration.</div>'}
      <div class="grid-3" style="margin-top:14px;margin-bottom:0;">
        <div class="kpi"><div class="lbl">Rejected Methods</div><div style="font-size:0.86rem;margin-top:4px;">TPM-to-counts inversion (T-04 / R-04) and forced batch adjustment are permanently rejected.</div></div>
        <div class="kpi"><div class="lbl">Deferred Methods</div><div style="font-size:0.86rem;margin-top:4px;">Count-to-TPM effective-length bridge (T-05) and constant-sum inference (R-03) are deferred beyond V1.</div></div>
        <div class="kpi"><div class="lbl">Important Limitations</div><div style="font-size:0.86rem;margin-top:4px;">Universe harmonization (T-02) does not establish equal effective gene lengths across FPKM, RPKM, and TPM pipelines.</div></div>
      </div>
    `;
  }
  const box = document.getElementById('transformTableBox');
  const rules = (APP.rulesStatus && APP.rulesStatus.rules) || [];
  const relevant = rules.filter(r => r.id.startsWith('T-') || r.id.startsWith('B-') || r.id.startsWith('R-') || r.id.startsWith('N-'));
  const rows = relevant.map(r => {
    let badge = '<span class="badge b-muted">Disabled</span>';
    if (r.status === 'ACCEPT_M1') badge = '<span class="badge b-ok">Active (M1)</span>';
    else if (r.status === 'REJECTED') badge = '<span class="badge b-bad">Rejected</span>';
    else if (r.status === 'DEFERRED' || r.status === 'CONDITIONAL') badge = '<span class="badge b-warn">Deferred</span>';
    else if ((space === 'SP-T' && ['T-02', 'T-03', 'N-01', 'N-02', 'N-03'].includes(r.id)) ||
             (space === 'SP-P' && ['T-01', 'T-03', 'N-01', 'N-02', 'N-03'].includes(r.id)) ||
             (space === 'SP-C' && ['N-01', 'N-02', 'N-03'].includes(r.id))) {
      badge = `<span class="badge b-ok">Active in ${esc(space)}</span>`;
    }
    return `<tr><td><code>${esc(r.id)}</code></td><td>${esc(r.status)} (v${esc(r.version)})</td><td>${badge}</td><td>${esc(r.purpose)}</td></tr>`;
  }).join('');
  box.innerHTML = `<table><thead><tr><th>Rule</th><th>Register Status</th><th>Posture (${esc(space)})</th><th>Formula / Purpose</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function renderIntegratePage() {
  const box = document.getElementById('integrateEligibilityBox');
  const r = APP.lastRun;
  const ready = eligiblePlan();
  const execute = document.getElementById('btnExecuteIntegrate');
  const review = document.getElementById('btnReviewIntegrationCompatibility');
  const progress = document.getElementById('integrationProgress');
  execute.hidden = !ready && APP.running !== 'integrate';
  execute.disabled = !ready || !!APP.running;
  review.className = ready ? 'outline' : 'primary';
  review.hidden = ready || !!APP.running;
  progress.hidden = APP.running !== 'integrate';
  progress.textContent = 'Integration in progress. BioNexus is preparing and checking the output. The current run does not expose individual completion milestones.';
  if (!ready && !r) {
    box.innerHTML = APP.running === 'integrate' ? '<h2>Building and validating</h2>'
      : '<div class="decision-panel attention"><h2>Integration blocked</h2><p>Assess compatibility for the current inputs and target to identify an eligible group.</p></div>';
    return;
  }
  const s = r.summary;
  const planned = s.planned_groups || [];
  const members = new Set(planned[0]?.studies || []);
  const excluded = [...new Set([...(s.studies_excluded || []),
    ...(ready ? (s.studies_admitted || []).filter(id => !members.has(id)) : [])])];
  const exclReasons = (r.exclusions || []).filter(e => e.level === 'study');
  const exclHtml = excluded.length
    ? excluded.map(sid => {
        const why = exclReasons.find(e => e.study === sid)?.reason || 'Outside the selected group for this target';
        return `<li><code>${esc(sid)}</code> &mdash; ${esc(why)}</li>`;
      }).join('')
    : '<li class="muted">None excluded</li>';

  if (ready) {
    box.innerHTML = `
      <div class="callout ok">
        <h2>Ready to build</h2>
        <p>Your selected group passed compatibility for ${esc(s.space)}.</p>
        <strong>Planned</strong> · ${esc(planned[0].samples)} samples · ${esc(planned[0].shared_genes)} shared genes
        <p class="muted">BioNexus prepares the eligible data, builds the matrix, validates it, and verifies the run files. Batch correction is not applied.</p>
      </div>
      <div class="grid-2" style="margin-bottom:0;">
        <div class="kpi"><div class="lbl">Included Studies</div><div style="margin-top:4px;font-size:0.9rem;"><strong>${esc(planned[0].studies.join(', '))}</strong></div></div>
        <div class="kpi"><div class="lbl">Excluded Studies</div><ul style="margin:4px 0 0 18px;font-size:0.86rem;">${exclHtml}</ul></div>
      </div>`;
  } else {
    const recovery = (APP.lastResults?.groups?.failed?.[0]?.reason)
      || (r.questions?.[0]?.question)
      || 'Resolve compatibility blockers or select the matching target space.';
    box.innerHTML = `
      <div class="callout warn">
        <strong>Integration blocked — no eligible group in ${esc(s.space)}</strong><br>
        ${esc(recovery)}
      </div>
      <div class="grid-2" style="margin-bottom:0;">
        <div class="kpi"><div class="lbl">Admitted (No Eligible Clique)</div><div style="margin-top:4px;font-size:0.9rem;">${esc((s.studies_admitted || []).join(', ') || 'none')}</div></div>
        <div class="kpi"><div class="lbl">Excluded Studies</div><ul style="margin:4px 0 0 18px;font-size:0.86rem;">${exclHtml}</ul></div>
      </div>`;
  }
}

async function confirmAndRunIntegration() {
  if (APP.lastRun && APP.lastRun.summary && APP.lastResults?.outcome?.matrix === 'Matrix built') {
    if (!window.confirm('An integrated run already exists in this session. Build a new validated matrix run?')) return;
  }
  await runEngine('integrate');
}

function exportableRun() {
  const result = APP.lastResults;
  const outcome = result?.outcome;
  return Boolean(APP.lastRun && result?.run_manifest && outcome?.verification === 'VERIFIED' &&
    outcome.validation !== 'FAIL' && (outcome.matrix !== 'Matrix built' || outcome.validation === 'PASS'));
}

function renderResultsPage() {
  const res = APP.lastResults;
  const outcome = APP.attemptOutcome || res?.outcome;
  const kpiBox = document.getElementById('resultsKpis');
  const warns = document.getElementById('resultsWarnings');
  const details = document.getElementById('resultsDetails');
  const limBox = document.getElementById('limitationsBox');
  const exBox = document.getElementById('exclusionsAndLedgerBox');
  warns.hidden = true;
  details.hidden = true;
  if (!outcome) {
    kpiBox.innerHTML = `<div class="outcome-hero unavailable"><h2>Matrix unavailable</h2>
      <p class="muted">Run a compatibility assessment or integration first to view verified results.</p>
      <div class="btns"><button class="primary" onclick="goPage('compatibility')">Go to Compatibility</button></div></div>`;
    return;
  }
  const summary = res?.run_manifest?.summary || {};
  const counts = outcome.actual || outcome.planned;
  const countText = counts ? [counts.studies + ' studies', counts.samples + ' samples', counts.genes + ' shared genes'].join(' · ') : '';
  const canExport = exportableRun();
  const recovery = outcome.reason || (outcome.matrix === 'Matrix blocked'
    ? 'No eligible multi-study group. ' + (res?.groups?.failed?.[0]?.reason
      || res?.questions?.find(q => q.question)?.question || 'Review compatibility and the selected analysis space.')
    : outcome.verification === 'FAILED' ? 'Run files failed verification. Re-run the analysis before relying on outputs.'
    : outcome.matrix === 'Matrix unavailable' ? 'The run did not yield a readable validated matrix artifact.'
    : outcome.execution === 'COMPLETED' && outcome.matrix === 'Matrix not built'
      ? res?.groups?.failed?.[0]?.reason || 'Execution completed without building a matrix. Check compatibility findings.' : '');

  const fields = [
    ['Matrix outcome', outcome.matrix],
    ['Integration execution', outcome.execution],
    ['Matrix validation', outcome.validation],
    ['Run-file verification', outcome.verification],
    ['Compatibility outcome', summary.mode ? (summary.planned_groups?.length
      ? res.compatibility?.some(pair => pair.state === 'compatible_with_warnings' &&
        pair.pair.every(id => summary.planned_groups[0].studies.includes(id))) ? 'Eligible with warnings' : 'Eligible group found'
      : 'No eligible group') : 'Unavailable'],
    ['Export availability', canExport ? (APP.lastXlsx || APP.lastExport ? 'Verified export ready' : 'Exports available') : 'Unavailable'],
  ];

  const verifiedMatrix = outcome.matrix === 'Matrix built' && outcome.validation === 'PASS' && outcome.verification === 'VERIFIED';
  const heroCls = verifiedMatrix ? '' : outcome.execution === 'FAILED' || outcome.verification === 'FAILED' ? 'unavailable' : 'blocked';
  const heading = res?.outcome_heading || (outcome.validation === 'FAIL' ? 'Matrix validation failed'
    : outcome.execution === 'FAILED' ? 'Integration failed'
    : outcome.matrix === 'Matrix blocked' ? 'Matrix not built — integration blocked' : outcome.matrix);
  const plainDesc = verifiedMatrix
    ? 'The integrated gene-expression matrix passed validation against the original inputs. It is ready for exploratory analysis.'
    : outcome.matrix === 'Matrix built'
      ? 'The matrix artifact exists. Required validation is incomplete, so downloads are unavailable.'
      : outcome.matrix === 'Matrix not built' && outcome.execution === 'NOT RUN'
        ? 'This run was a compatibility assessment. Planned dimensions are estimates for the eligible group.'
        : 'No validated matrix is available from this run.';
  const formats = {'SP-T':'Log-transformed TPM','SP-P':'Log-transformed CPM','SP-C':'Exact integer counts'};
  const action = verifiedMatrix && canExport
    ? `<button class="primary" onclick="goPage('export')">Go to Exports</button>`
    : outcome.validation === 'FAIL'
      ? `<button class="primary" onclick="const d=document.getElementById('resultTechnical'); d.open=true; d.querySelector('summary').focus()">Inspect Validation Details</button>`
      : summary.mode === 'assess' && eligiblePlan()
        ? `<button class="primary" onclick="goPage('integrate')">Review Integration Plan</button>`
        : `<button class="primary" onclick="goPage('compatibility')">Review Compatibility</button>`;
  kpiBox.innerHTML = `<div class="outcome-hero ${heroCls}">
    <h2>${esc(heading)}</h2>
    ${outcome.actual ? '<p><strong>' + esc(countText) + '</strong> · ' + esc(formats[summary.space] || summary.space || 'Representation unavailable') + '</p>' : ''}
    ${outcome.planned ? '<p style="margin:4px 0 8px;"><strong>Planned</strong> &middot; ' + esc(countText) + '</p>' : ''}
    <p class="muted" style="margin:6px 0 12px;">${esc(plainDesc)}</p>
    ${recovery ? '<div class="callout warn"><strong>Recovery guidance:</strong> ' + esc(recovery) + '</div>' : ''}
    <dl class="status-list">${fields.map(([label, value]) =>
      '<div><dt>' + esc(label) + '</dt><dd>' + esc(value) + '</dd></div>').join('')}</dl>
    <div class="btns">${action}</div></div>`;

  if (!res?.run_manifest) {
    if (outcome.validation === 'FAIL') {
      details.hidden = false;
      document.getElementById('matrixPreviewDetails').hidden = true;
      document.getElementById('performedList').textContent = 'The candidate did not pass matrix validation.';
      document.getElementById('notPerformedList').textContent = 'A validated matrix was not published.';
      document.getElementById('validationDetails').textContent = outcome.reason || 'Validation failed.';
      exBox.replaceChildren();
    }
    if (res?.verify_run?.problems?.length || outcome.validation === 'FAIL') {
      warns.hidden = false;
      limBox.textContent = res?.verify_run?.problems?.join(' · ') || 'The candidate matrix failed V-01 validation.';
    }
    return;
  }
  details.hidden = false;
  warns.hidden = false;
  document.getElementById('matrixPreviewDetails').hidden = outcome.matrix !== 'Matrix built';
  const tf = res.transformations_summary;
  const list = values => '<ul style="margin:6px 0 0 18px;">' + values.map(v => '<li>' + esc(v) + '</li>').join('') + '</ul>';
  document.getElementById('performedList').innerHTML = list(tf.performed);
  document.getElementById('notPerformedList').innerHTML = list(tf.not_performed);
  document.getElementById('validationDetails').textContent = JSON.stringify({
    matrix_validation: outcome.validation_record || outcome.validation, run_file_verification: res.verify_run,
  }, null, 2);

  const group = (res.groups?.integrated || []).find(g => g.group_id === summary.primary_group)
    || (res.groups?.groups || [])[0] || {};
  const items = group.j03_limitations?.items || [];
  const groupLimitations = group.limitations || [];
  limBox.innerHTML = list([...new Set([
    ...(items.length ? items.map(item => item.reason) : [
      'Batch correction was not applied.',
      'Exploratory Analysis & Pattern Discovery only. Technical compatibility does not establish suitability for pooled differential expression, prediction, or meta-analysis.',
      ...groupLimitations,
    ]),
    ...(res.groups?.failed || []).map(item => item.reason).filter(Boolean),
  ])]) + (items.length ? '<details class="tech"><summary>Technical Details &middot; Limitation Rule References</summary>'
    + list(items.map(item => item.code + ' (' + item.rule_id + '): ' + item.reason)) + '</details>' : '');
  if (items.length && groupLimitations.length) {
    limBox.innerHTML += '<details class="tech"><summary>Technical Details &middot; Study Caveats &amp; Provenance Notes</summary>' + list(groupLimitations) + '</details>';
  }

  const ex = res.exclusions || [];
  const ledger = res.sample_ledger || [];
  exBox.innerHTML = `<p class="muted">Exclusions: <strong>${esc(ex.length)}</strong> &middot; Sample Ledger Rows: <strong>${esc(ledger.length)}</strong></p>` +
    (ex.length ? `<div class="table-wrap"><table><thead><tr><th>Level</th><th>Study</th><th>Item</th><th>Rule</th><th>Reason</th></tr></thead><tbody>` +
      ex.slice(0, 20).map(r => `<tr><td>${esc(r.level)}</td><td>${esc(r.study)}</td><td>${esc(r.item || r.item_id || '-')}</td><td><code>${esc(r.rule_id)}</code></td><td>${esc(r.reason)}</td></tr>`).join('') +
      `</tbody></table></div>` : '<p class="muted">No items excluded.</p>');

  renderIntegratedMatrixPreview();
}

function renderIntegratedMatrixPreview() {
  const box = document.getElementById('integratedMatrixBox');
  const prev = APP.lastResults && APP.lastResults.integrated_matrix_preview;
  if (!prev || !prev.rows || !prev.rows.length) {
    box.innerHTML = '<p class="muted" style="padding:12px;margin:0;">No integrated expression matrix present for this run.</p>';
    return;
  }
  const q = (document.getElementById('matrixSearchInput').value || '').trim().toLowerCase();
  const cols = prev.headers || [];
  const showCols = cols.slice(0, 6);
  const rows = q ? prev.rows.filter(r => String(r[0] || '').toLowerCase().includes(q)) : prev.rows;
  box.innerHTML = `<table><thead><tr>${showCols.map(c => `<th>${esc(c)}</th>`).join('')}${cols.length > 6 ? '<th>...</th>' : ''}</tr></thead><tbody>` +
    rows.slice(0, 8).map(r => `<tr><td><code>${esc(r[0])}</code></td>` +
      r.slice(1, 6).map(v => `<td>${esc(v)}</td>`).join('') + (cols.length > 6 ? '<td class="muted">&hellip;</td>' : '') + `</tr>`).join('') +
    `</tbody></table><p class="muted" style="padding:8px 12px;margin:0;">Showing ${Math.min(8, rows.length)} of ${prev.total_rows} genes &times; ${prev.total_cols} samples.</p>`;
}


const EXPORT_TYPES = {
  xlsx: { endpoint: 'export-xlsx', label: 'Excel workbook', verification: 'xlsx_verification',
    button: 'btnExportXlsx', badge: 'xlsxAvailBadge', box: 'xlsxExportResult', result: 'lastXlsx', digest: 'xlsx_sha256' },
  zip: { endpoint: 'export', label: 'ZIP bundle', verification: 'bundle_verification',
    button: 'btnExportBundle', badge: 'zipAvailBadge', box: 'zipExportResult', result: 'lastExport', digest: 'bundle_sha256' },
};

function renderExportPage() {
  const res = APP.lastResults;
  const artBox = document.getElementById('artifactDownloadsBox');
  const repBtn = document.getElementById('btnOpenReport');
  const banner = document.getElementById('exportAvailabilityBanner');
  const available = exportableRun();
  for (const [key, type] of Object.entries(EXPORT_TYPES)) {
    const attempt = APP.exportAttempts?.[key];
    const badge = document.getElementById(type.badge);
    badge.textContent = available ? attempt?.label || 'Ready to generate' : 'Not available';
    badge.className = 'badge ' + (attempt?.tone || 'b-muted');
    const button = document.getElementById(type.button);
    button.disabled = !available || attempt?.label === 'Generating';
    button.hidden = available && attempt?.label === 'Generated and verified';
  }
  document.getElementById('reportAvailability').textContent = available ? 'Available from this verified run' : 'Not available';
  if (!available) {
    banner.innerHTML = `<div class="callout warn"><strong>Exports unavailable.</strong> Complete a current run with verified files before downloading outputs.</div>`;
    artBox.innerHTML = '<p class="muted">No verified artifacts available yet.</p>';
    repBtn.style.display = 'none';
    return;
  }
  const rid = APP.lastRun.run_id;
  banner.innerHTML = `<div class="callout info"><strong>Run files verified.</strong> ${esc(res.outcome.matrix)} · Run <code>${esc(rid)}</code>.
    Each file reports its own generation and verification status.</div>`;
  repBtn.href = `/api/sessions/${APP.sessionId}/runs/${rid}/report.html`;
  repBtn.style.display = 'inline-flex';
  artBox.innerHTML = '<table><thead><tr><th>Artifact</th><th>Description</th><th>Size</th><th>Action</th></tr></thead><tbody>' +
    (res.downloads || []).map(d => `<tr><td><code>${esc(d.name)}</code></td><td>${esc(d.label)}</td><td>${esc(d.bytes)} B</td>
      <td><a class="btn outline sm" href="${esc(d.url)}" download="${esc(d.name)}">Download</a></td></tr>`).join('') + '</tbody></table>';
}

async function generateExport(key) {
  if (!exportableRun()) {
    setStatus('Complete a current verified run first.', 'warn');
    return;
  }
  const type = EXPORT_TYPES[key];
  const rid = APP.lastRun.run_id;
  const sid = APP.sessionId;
  const box = document.getElementById(type.box);
  APP.exportAttempts ??= {};
  if (APP.exportAttempts[key]?.label === 'Generating') return;
  APP[type.result] = null;
  APP.exportAttempts[key] = {label:'Generating',tone:'b-rev'};
  box.textContent = 'Generating and verifying the ' + type.label + '…';
  renderExportPage();
  renderSidebar();
  try {
    const session = await api(`/api/sessions/${sid}`);
    if (sid !== APP.sessionId || rid !== APP.lastRun?.run_id) return;
    if (!session.engine_runs.some(run => run.run_id === rid)) {
      updateSessionUI(session);
      markReassessment('Inputs changed after this run. Assess the current inputs before exporting.');
      return;
    }
    const result = await api(`/api/sessions/${sid}/runs/${rid}/${type.endpoint}`, {method:'POST',body:'{}'});
    if (sid !== APP.sessionId || rid !== APP.lastRun?.run_id) return;
    if (result[type.verification]?.passed !== true) {
      throw Object.assign(new Error(type.label + ' did not pass verification.'), {code:'EXPORT_VERIFY_FAILED'});
    }
    APP[type.result] = result;
    APP.exportAttempts[key] = {label:'Generated and verified',tone:'b-ok'};
    const name = 'bionexus_' + rid + '.' + key;
    const size = result.bytes == null ? '' : ' · ' + esc(result.bytes) + ' bytes';
    const detail = key === 'xlsx' ? '<p>Sheets: ' + esc(result.sheets?.join(', ')) + '</p>' : '';
    box.innerHTML = `<div class="callout ok"><strong>Verified file</strong><p><code>${esc(name)}</code>${size}</p>
      <div class="btns"><a class="btn primary" href="${esc(result.download_url)}" download>Download ${esc(type.label)}</a>
      <button class="outline sm" onclick="generateExport('${key}')">Verify again</button></div>
      <details class="tech"><summary>File identity and SHA-256</summary>${detail}<code>${esc(result[type.digest])}</code></details></div>`;
    setStatus(type.label + ' generated and verified.', 'ok');
  } catch (e) {
    if (sid !== APP.sessionId || rid !== APP.lastRun?.run_id) return;
    const failed = /verif/i.test(e.code || '') || /verif/i.test(e.message);
    APP.exportAttempts[key] = {label:failed ? 'Verification failed' : 'Generation failed',tone:'b-bad'};
    box.innerHTML = '<div class="callout bad"><strong>' + esc(APP.exportAttempts[key].label) + '</strong><p>' + esc(e.message) + '</p></div>';
    setStatus(e.message, 'err');
  } finally {
    renderExportPage();
    renderSidebar();
  }
}

async function exportXlsx() { await generateExport('xlsx'); }
async function exportBundle() { await generateExport('zip'); }


async function verifyUploadedBundle() {
  const inp = document.getElementById('verifyBundleFile');
  const file = inp.files && inp.files[0];
  document.getElementById('verifyBundleResult').replaceChildren();
  if (!file) { setStatus('Choose an exported .zip bundle file to verify.', 'err'); return; }
  try {
    const b64 = arrayBufferToBase64(await file.arrayBuffer());
    const data = await api('/api/verify-bundle', {
      method: 'POST', body: JSON.stringify({ filename: file.name, content_base64: b64 }),
    });
    const v = data.verification;
    let html = `<div class="callout ${v.passed ? 'ok' : 'bad'}">
      <strong>Bundle Verification ${v.passed ? 'PASSED' : 'FAILED'}</strong> &middot;
      Members checked: ${esc(v.members_checked)} &middot; SHA-256: <code>${esc((data.bundle_sha256 || '').slice(0, 16))}...</code>
      ${(v.problems || []).length ? '<br>' + esc(v.problems.join('; ')) : ''}
    </div>`;
    if (data.run_summary) {
      const s = data.run_summary;
      html += `<p class="muted">Reopened Run Summary: Mode <strong>${esc(s.mode)}</strong> &middot; Space <strong>${esc(s.space)}</strong> &middot; Admitted: ${esc((s.studies_admitted || []).join(', '))}</p>`;
    }
    document.getElementById('verifyBundleResult').innerHTML = html;
    setStatus('Bundle verification ' + (v.passed ? 'PASSED' : 'FAILED'), v.passed ? 'ok' : 'err');
  } catch (e) { setStatus(e.message, 'err'); }
}

wireDropzone('dzAnnotation', f => handleAnnotationUpload(f));
wireDropzone('dzMetadata', f => handleMetadataUpload(f));
wireDropzone('dzDecisions', f => handleDecisionsUpload(f));
wireDropzone('dzClaims', f => handleClaimsUpload(f));
document.addEventListener('keydown', event => {
  const menu = document.getElementById('menuToggle');
  if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
    toggleNavigation(false);
    menu.focus();
  }
});

function scientificWorkflowState(app, space) {
  const studies = app.sessionState?.studies || [];
  const paired = studies.filter(study => study.matrix_path && study.metadata_path).length;
  const result = app.lastResults;
  const outcome = app.attemptOutcome || result?.outcome || {};
  const summary = app.lastRun?.summary;
  const trusted = outcome.verification === 'VERIFIED' && !!summary && summary.space === space;
  const pairs = trusted ? app.lastRun.compatibility || [] : [];
  const plans = trusted ? summary.planned_groups || [] : [];
  const unresolved = studies.some(study => study.representation_review);
  const discovered = studies.some(study => study.discovery_provenance);
  const declined = trusted && (summary.studies_excluded?.length || 0) > 0;
  const pending = ['Pending', app.needsAssessment || 'No current result is recorded for this stage.'];
  const opaque = ['In progress', 'The engine is running. Individual stage completion has not been reported.'];
  const blocked = plans.length === 0 && trusted;
  const onlyAssessment = trusted && summary.mode === 'assess';
  const actualBlock = outcome.execution === 'BLOCKED';
  const blockReason = outcome.reason || result?.groups?.failed?.[0]?.reason ||
    (trusted ? app.lastRun.questions?.[0]?.question : '') || 'No eligible group was recorded for the selected target.';
  const verifiedArtifacts = [app.lastXlsx?.xlsx_verification?.passed === true ? 'Excel' : '',
    app.lastExport?.bundle_verification?.passed === true ? 'ZIP' : ''].filter(Boolean);
  const attempts = Object.values(app.exportAttempts || {}).map(attempt => attempt.label);
  const states = {
    inputs: studies.length && paired === studies.length && app.sessionState.annotation
      ? ['Files pinned', paired + ' study file pairs and an annotation are registered. This is not a compatibility verdict.']
      : studies.length ? ['Needs inputs', paired + ' of ' + studies.length + ' studies have both files. A pinned annotation is also required.']
        : ['Pending', 'Add studies and their files to begin.'],
    evidence: unresolved ? ['Needs review', 'One or more studies have a recorded representation review. Open Compatibility for the evidence.']
      : discovered ? ['Evidence recorded', 'Discovery provenance exists for one or more studies. It can include unavailable sources.']
        : ['Optional · no receipt', 'General discovery is not automatic. No discovery provenance is present in the current study records.'],
    prepare: trusted ? [declined ? 'Exclusions recorded' : 'Complete', space + ' preparation ran. See the study records for the decisions.']
      : app.assessmentError ? ['Run failed', app.assessmentError] : pending,
    pairs: trusted ? [
      pairs.some(pair => pair.state === 'requires_manual_review') ? 'Needs review'
        : pairs.some(pair => pair.state === 'compatible_with_warnings') ? 'Warnings recorded'
          : pairs.length ? 'Complete' : 'No pairs',
      pairs.length + ' pair assessments were reported. See Compatibility for verdicts and their evidence.',
    ] : app.assessmentError ? ['Run failed', app.assessmentError] : pending,
    plan: trusted ? plans.length ? ['Eligible group found', plans.length + ' eligible group plans. Their dimensions are estimates until a matrix is written.']
      : ['Blocked', blockReason] : pending,
    build: actualBlock || blocked ? ['Blocked', blockReason]
      : outcome.execution === 'FAILED' ? ['Failed', outcome.reason || 'Integration did not complete.']
        : onlyAssessment ? ['Skipped', 'The current run was assessment only. It did not execute matrix creation.']
          : trusted && outcome.matrix === 'Matrix built' ? ['Matrix written', 'An integrated matrix artifact was recorded. Check the separate validation verdict.']
            : outcome.execution === 'COMPLETED' ? ['No matrix available', outcome.reason || 'Execution completed without an available matrix.'] : pending,
    validate: outcome.validation === 'FAIL' ? ['Failed', outcome.reason || 'V-01 did not pass.']
      : trusted && outcome.validation === 'PASS' && outcome.matrix === 'Matrix built' ? ['Passed', 'The current primary matrix has a recorded V-01 pass.']
        : onlyAssessment || actualBlock || blocked ? ['Skipped', 'There was no executed matrix to validate on this path.']
          : outcome.verification === 'FAILED' ? ['Unavailable', 'The current run files failed verification.']
            : outcome.matrix === 'Matrix built' ? ['Not run', 'There is no recorded validation pass for this matrix.'] : pending,
    verify: outcome.verification === 'FAILED' ? ['Failed', outcome.reason || 'Run-file verification did not pass.']
      : trusted ? ['Verified', 'Run-file verification passed. That verdict is independent of V-01 and export checks.'] : pending,
    export: outcome.verification === 'FAILED' ? ['Blocked', 'Regenerate or recover a verified run before exporting.']
      : trusted ? (attempts.some(label => label.includes('failed'))
      ? ['Export failed', 'An export attempt failed.' + (verifiedArtifacts.length ? ' Other verified downloads: ' + verifiedArtifacts.join(', ') + '.' : '')]
      : attempts.includes('Generating') ? ['In progress', 'An export is being generated and verified.']
        : verifiedArtifacts.length ? ['Verified', 'Current verified downloads: ' + verifiedArtifacts.join(', ') + '.']
          : outcome.matrix === 'Matrix built' && outcome.validation !== 'PASS' ? ['Unavailable', 'The matrix has no recorded validation pass.']
            : ['Ready to generate', 'Run files are verified, but no workbook or ZIP verification receipt is present.']) : pending,
  };
  if (app.running) {
    for (const stage of ['prepare', 'pairs', 'plan', 'verify']) states[stage] = opaque;
    if (app.running === 'integrate') states.build = states.validate = opaque;
  }
  return states;
}

function renderScientificWorkflow() {
  renderScientificFlowchart();
  const root = document.getElementById('scientificWorkflow');
  if (!root) return;
  const space = currentSpace();
  const branches = {
    'SP-C': 'Exact raw integer counts. No closure or group log step.',
    'SP-P': 'Linear CPM during preparation, shared log transform during integration. An eligible group needs an R2 or R3 member.',
    'SP-T': 'TPM or eligible length-normalized conversion during preparation, shared log transform during integration.',
  };
  document.getElementById('workflowTarget').textContent = 'Selected target ' + space + ' · ' + (branches[space] || '');
  const states = scientificWorkflowState(APP, space);
  const tones = {
    'Files pinned':'done', 'Complete':'done', 'Eligible group found':'done', 'Matrix written':'done',
    'Passed':'done', 'Verified':'done', 'Blocked':'blocked', 'Failed':'blocked', 'Run failed':'blocked',
    'Export failed':'blocked', 'Needs inputs':'attention', 'Needs review':'attention',
    'Warnings recorded':'attention', 'Exclusions recorded':'attention', 'In progress':'running',
    'Skipped':'skipped',
  };
  for (const node of root.querySelectorAll('[data-learn-stage]')) {
    const key = node.dataset.learnStage;
    const [label, detail] = states[key];
    node.dataset.tone = tones[label] || 'neutral';
    node.querySelector('.workflow-state').textContent = label;
    root.querySelector('[data-live-stage="' + key + '"]').textContent = label + ' · ' + detail;
  }
}

function openScientificWorkflow() {
  goPage('overview');
  document.getElementById('workflowJourneyTitle').focus();
}

document.getElementById('scientificWorkflow').addEventListener('click', event => {
  const node = event.target.closest('[data-learn-stage]');
  if (!node) return;
  const root = event.currentTarget;
  for (const choice of root.querySelectorAll('[data-learn-stage]')) {
    choice.setAttribute('aria-pressed', String(choice === node));
    document.getElementById(choice.getAttribute('aria-controls')).hidden = choice !== node;
  }
  const lesson = document.getElementById(node.getAttribute('aria-controls'));
  if (lesson.getBoundingClientRect().top > window.innerHeight - 120) lesson.scrollIntoView({block:'nearest'});
});

function flowchartRuntime(app, space) {
  const nodes = {};
  const edges = {};
  const mark = (keys, tone = 'active') => keys.forEach(key => { nodes[key] = tone; });
  const route = (...keys) => keys.forEach(key => { edges[key] = 'active'; });
  const studies = app.sessionState?.studies || [];
  const result = app.lastResults;
  const outcome = app.attemptOutcome || result?.outcome || {};
  const summary = app.lastRun?.summary;
  const current = !app.needsAssessment && !app.running && summary?.space === space;
  const trusted = current && outcome.verification === 'VERIFIED';
  const records = trusted ? app.lastRun.compatibility || [] : [];
  const plans = trusted ? summary.planned_groups || [] : [];
  const discovered = studies.some(study => study.discovery_provenance);
  const review = studies.some(study => study.representation_review);
  const mismatch = studies.some(study => ['mismatch','kept'].includes(study.representation_review?.status) ||
    study.representation_resolution?.status === 'confirmed');
  if (studies.some(study => study.matrix_path || study.metadata_path)) {
    mark(['input','pin']);
    route('input:pin');
  }
  if (discovered) {
    mark(['source','lookup','conflict']);
    route('source:lookup','lookup:conflict');
  }
  if (mismatch) {
    mark(['review'], 'warning');
    route('conflict:review');
  }
  if (review) mark(['conflict'], 'warning');
  if (trusted) {
    const branch = {'SP-C':'spc','SP-P':'spp','SP-T':'spt'}[space];
    mark(['project','target',branch,'admit','pairs','groups','eligible','manifest','verify','available']);
    route('project:target','pin:target','target:'+branch,branch+':admit',branch+':pairs',
      'admit:pairs','pairs:gate','pairs:eligible','groups:eligible','manifest:verify','verify:available');
    if (outcome.matrix !== 'Matrix built' || outcome.validation === 'PASS') {
      mark(['export']);
      route('verify:export');
      if (outcome.matrix === 'Matrix built') route('available:export');
      else {
        mark(['reports']);
        route('available:reports','reports:export');
      }
    } else {
      mark(['blocked'],'blocked');
      edges['available:blocked'] = 'blocked';
    }
    if (records.length) mark(['gate']);
    if (records.some(pair => pair.state === 'compatible' || pair.state === 'compatible_with_warnings')) route('gate:groups');
    if (records.some(pair => pair.state === 'requires_manual_review' || pair.state === 'incompatible')) {
      mark(['evidence'],'warning');
      route('gate:evidence');
    }
    if (records.some(pair => pair.state === 'compatible_with_warnings')) mark(['gate'],'warning');
    if (summary.studies_excluded?.length) {
      mark(['exclude'],'warning');
      route('admit:exclude');
    }
    if (plans.length) {
      mark(['mode']);
      route('eligible:mode');
    } else {
      mark(['eligible'],'blocked');
      edges['eligible:planout'] = 'blocked';
    }
    if (summary.mode === 'assess' || outcome.execution === 'BLOCKED') {
      mark(['planout']);
      mark(['build','artifact','v01'],'skipped');
      if (summary.mode === 'assess' && plans.length) route('mode:planout');
      route('planout:manifest','planout:verify');
    } else if (outcome.matrix === 'Matrix built') {
      mark(['build','artifact']);
      route('mode:build','build:artifact');
      if (outcome.validation === 'PASS') {
        mark(['v01']);
        route('artifact:v01','build:v01','v01:manifest','v01:verify');
      }
    }
    const receipt = app.lastXlsx?.xlsx_verification?.passed === true || app.lastExport?.bundle_verification?.passed === true;
    const labels = Object.values(app.exportAttempts || {}).map(attempt => attempt.label);
    if (receipt) {
      mark(['make','check','download']);
      route('export:make','export:check','make:check','check:download');
    }
    if (labels.some(label => label.includes('failed'))) {
      mark(['exportfail'],'blocked');
      if (labels.includes('Verification failed')) edges['check:exportfail'] = 'blocked';
    }
  }
  if (outcome.verification === 'FAILED') {
    mark(['verify','blocked'],'blocked');
    edges['verify:blocked'] = 'blocked';
  }
  if (outcome.validation === 'FAIL') {
    mark(['v01','failed'],'blocked');
    edges['v01:failed'] = 'blocked';
  } else if (outcome.execution === 'FAILED' || app.assessmentError) mark(['failed'],'blocked');
  return {nodes,edges};
}

function renderScientificFlowchart() {
  const root = document.getElementById('scientificFlowchart');
  if (!root) return;
  const space = currentSpace();
  const {nodes,edges} = flowchartRuntime(APP,space);
  for (const node of root.querySelectorAll('[data-node]')) node.dataset.tone = nodes[node.dataset.node] || 'neutral';
  for (const arrow of root.querySelectorAll('[data-edge]')) {
    arrow.dataset.tone = edges[arrow.dataset.edge] || arrow.dataset.defaultTone;
  }
  document.getElementById('flowContext').textContent = 'Selected target ' + space + ' · ' +
    (APP.running ? 'Run in progress. Individual operations have not reported progress.'
      : APP.needsAssessment ? 'The previous route has been cleared. Reassess the current inputs.'
        : APP.lastResults?.outcome?.verification === 'FAILED' ? 'Run-file verification failed.'
          : APP.lastRun ? 'Current mode ' + APP.lastRun.summary.mode + '. Select a node or arrow to inspect its route.'
            : 'No current run. Select any node or arrow to explore its meaning.');
}

function bindScientificFlowchart() {
  const root = document.getElementById('scientificFlowchart');
  const port = document.getElementById('flowViewport');
  const selection = document.getElementById('flowSelection');
  const zoomReadout = document.getElementById('flowZoomReadout');
  const descriptions = JSON.parse(document.getElementById('flowEdgeData').textContent);
  let zoom = 1;
  let mode = 'overview';
  for (const arrow of root.querySelectorAll('[data-edge]')) arrow.dataset.defaultTone = arrow.dataset.tone;
  function resize() {
    for (const svg of root.querySelectorAll('[data-flow-mode]')) {
      svg.toggleAttribute('hidden', svg.dataset.flowMode !== mode);
      svg.style.width = 'max(' + (zoom * 100) + '%, ' + (zoom * 760) + 'px)';
    }
    if (zoomReadout) zoomReadout.textContent = Math.round(zoom * 100) + '%';
  }
  function activate(element) {
    const edge = element.dataset.edge ? descriptions[element.dataset.edge] : null;
    const target = edge?.node || element.dataset.node;
    for (const item of port.querySelectorAll('[data-node], [data-edge]')) {
      item.setAttribute('aria-pressed', String(item === element));
    }
    for (const panel of root.querySelectorAll('[data-flow-explanation]')) panel.hidden = panel.dataset.flowExplanation !== target;
    selection.textContent = edge
      ? edge.from + ' → ' + edge.next + (edge.label ? ' · ' + edge.label : '') +
          (element.dataset.tone === 'active' ? ' · Recorded route' :
            element.dataset.tone === 'blocked' ? ' · Recorded blocker' : ' · Explore this route')
      : element.getAttribute('aria-label');
    document.getElementById('flowReading').focus({preventScroll:true});
    document.getElementById('flowReading').scrollIntoView({block:'nearest'});
  }
  root.addEventListener('click', event => {
    const control = event.target.closest('[data-flow-control]')?.dataset.flowControl;
    if (control) {
      if (control === 'overview' || control === 'detail') {
        mode = control;
        for (const button of root.querySelectorAll('[data-flow-control][aria-pressed]')) {
          button.setAttribute('aria-pressed', String(button.dataset.flowControl === mode));
        }
        port.scrollTo(0,0);
      } else if (control === 'reset') {
        zoom = 1;
        port.scrollTo(0,0);
      } else zoom = Math.max(.65, Math.min(2, zoom + (control === 'plus' ? .2 : -.2)));
      resize();
      return;
    }
    const element = event.target.closest('[data-node],[data-edge]');
    if (element) activate(element);
  });
  port.addEventListener('keydown', event => {
    const item = event.target.closest('[data-node],[data-edge]');
    if (item && ['Enter',' '].includes(event.key)) {
      event.preventDefault();
      activate(item);
    }
  });
  let drag = null;
  port.addEventListener('pointerdown', event => {
    if (event.button !== 0 || event.target.closest('[data-node],[data-edge]')) return;
    drag = { x: event.clientX, y: event.clientY, left: port.scrollLeft, top: port.scrollTop };
    port.classList.add('grabbing');
    try { port.setPointerCapture(event.pointerId); } catch (e) {}
  });
  port.addEventListener('pointermove', event => {
    if (!drag) return;
    port.scrollLeft = drag.left - (event.clientX - drag.x);
    port.scrollTop = drag.top - (event.clientY - drag.y);
  });
  function stopDrag(event) {
    if (!drag) return;
    drag = null;
    port.classList.remove('grabbing');
    try { port.releasePointerCapture(event.pointerId); } catch (e) {}
  }
  port.addEventListener('pointerup', stopDrag);
  port.addEventListener('pointercancel', stopDrag);
}
bindScientificFlowchart();
initApp();
</script>
</body>
</html>
""".replace("__BIONEXUS_WORDMARK__", WORDMARK).replace("__BIONEXUS_FAVICON__", FAVICON).replace("__BIO_WORKFLOW_GUIDE__", render_workflow_guide(render_flowchart()))
