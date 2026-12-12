"""`bionexus integrate | assess | verify-run | report-html | export | verify-bundle`
subcommands (stages S2 and S8)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .project import (EXIT_INTERNAL, EXIT_INVALID, EXIT_OK, EXIT_UNAUTHORIZED,
                      EXIT_VERIFY_FAILED, ProjectError, UnauthorizedRealData, run_project,
                      verify_run)

COMMANDS = ("integrate", "assess", "verify-run", "report-html", "export", "export-xlsx", "verify-bundle")


def register(sub, commands=COMMANDS) -> None:
    """Register the explicitly selected Engine commands."""
    for name, help_text in (
            ("integrate", "Run a project file and build every valid integrated matrix"),
            ("assess", "Run a project file up to group planning; build no matrix "
                       "(compatibility-only)")):
        if name not in commands:
            continue
        p = sub.add_parser(name, help=help_text)
        p.add_argument("project", help="Path to a bionexus.project.v1 JSON file")
        p.add_argument("--out", required=True, help="New (empty) run directory")
        if name == "integrate":
            p.add_argument("--owner-authorization", default=None, metavar="TEXT",
                           help="Owner authorization text; required for data_class 'real'")
    if "verify-run" in commands:
        v = sub.add_parser("verify-run", help="Re-check a run directory against its manifests")
        v.add_argument("run_dir")
    if "report-html" in commands:
        h = sub.add_parser("report-html", help="Write a read-only HTML report for a run directory")
        h.add_argument("run_dir")
        h.add_argument("--out", required=True, help="HTML file to write (outside the run directory)")
    if "export" in commands:
        x = sub.add_parser("export", help="Verify a run and write a hash-manifested zip bundle")
        x.add_argument("run_dir")
        x.add_argument("--out", required=True, help="New .zip path")
    if "export-xlsx" in commands:
        xl = sub.add_parser("export-xlsx", help="Verify a run and write a multi-sheet Excel (.xlsx) workbook")
        xl.add_argument("run_dir")
        xl.add_argument("--out", required=True, help="New .xlsx path (outside the run directory)")
    if "verify-bundle" in commands:
        b = sub.add_parser("verify-bundle", help="Re-check every member of an export bundle")
        b.add_argument("bundle")


def dispatch(args) -> int:
    if args.command == "verify-run":
        try:
            report = verify_run(Path(args.run_dir))
        except (OSError, ValueError, KeyError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_INVALID
        print(json.dumps(report, indent=2))
        return EXIT_OK if report["passed"] else EXIT_VERIFY_FAILED
    if args.command in ("report-html", "export", "export-xlsx", "verify-bundle"):
        return _dispatch_export(args)
    mode = "integrate" if args.command == "integrate" else "assess"
    try:
        code, result = run_project(Path(args.project), Path(args.out), mode=mode,
                                   owner_authorization=getattr(args, "owner_authorization", None))
    except UnauthorizedRealData as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_UNAUTHORIZED
    except ProjectError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_INVALID
    except AssertionError as exc:          # V-01 failure: never report success
        print(f"validation failed: {exc}", file=sys.stderr)
        return EXIT_INTERNAL
    print(json.dumps(result["summary"], indent=2))
    return code


def _dispatch_export(args) -> int:
    from .export import ExportError, export_bundle, render_html, verify_bundle
    from .xlsx_export import export_xlsx
    try:
        if args.command == "verify-bundle":
            report = verify_bundle(Path(args.bundle))
            print(json.dumps(report, indent=2))
            return EXIT_OK if report["passed"] else EXIT_VERIFY_FAILED
        if args.command == "export-xlsx":
            result = export_xlsx(Path(args.run_dir), Path(args.out))
            print(json.dumps(result, indent=2))
            return EXIT_OK
        if args.command == "export":
            result = export_bundle(Path(args.run_dir), Path(args.out))
            print(json.dumps({k: v for k, v in result.items() if k != "run_verification"},
                             indent=2))
            return EXIT_OK
        out, run_dir = Path(args.out).resolve(), Path(args.run_dir).resolve()
        if run_dir == out.parent or run_dir in out.parents:
            print("error: write the HTML outside the run directory (it would break "
                  "verify-run)", file=sys.stderr)
            return EXIT_INVALID
        if out.exists():
            print(f"error: refusing to overwrite {out}", file=sys.stderr)
            return EXIT_INVALID
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_html(run_dir), encoding="utf-8", newline="\n")
        print(str(out))
        return EXIT_OK
    except ExportError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_VERIFY_FAILED
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_INVALID
