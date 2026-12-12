"""Outcome labels shared by the web UI and the standalone run report."""

import csv
import json
from pathlib import Path
from typing import Any


def read_matrix_validation(path: Path) -> dict[str, Any]:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) and record.get("rule_id") == "V-01" else {}


def outcome_heading(outcome: dict[str, Any]) -> str:
    if outcome["validation"] == "FAIL":
        return "Matrix validation failed"
    if outcome["execution"] == "FAILED":
        return "Integration failed"
    if outcome["matrix"] == "Matrix built":
        return (
            "Matrix built and validated" if outcome["validation"] == "PASS"
            else "Matrix built, validation incomplete"
        )
    if outcome["matrix"] == "Matrix blocked":
        return "Matrix not built — integration blocked"
    if outcome["matrix"] == "Matrix not built" and outcome["execution"] == "NOT RUN":
        return "Matrix not built — assessment only"
    return outcome["matrix"]


def describe_run(
    run_dir: Path, summary: dict[str, Any], verification: dict[str, Any]
) -> dict[str, Any]:
    mode = summary.get("mode")
    planned = summary.get("planned_groups") or []
    groups = summary.get("groups") or []
    group_id = summary.get("primary_group")
    outcome = {
        "matrix": "Matrix unavailable",
        "execution": "COMPLETED" if mode == "integrate" else "NOT RUN",
        "validation": "NOT RUN",
        "verification": {True: "VERIFIED", False: "FAILED"}.get(
            verification.get("passed"), "NOT RUN"
        ),
    }
    if mode == "assess":
        outcome.update(matrix="Matrix not built", validation="NOT APPLICABLE")
        if planned:
            group = planned[0]
            outcome["planned"] = dict(
                studies=len(group["studies"]), samples=group["samples"], genes=group["shared_genes"]
            )
    elif mode == "integrate" and summary.get("groups") == [] and summary.get("planned_groups") == []:
        outcome.update(matrix="Matrix blocked", execution="BLOCKED", validation="NOT APPLICABLE")
    elif mode == "integrate" and summary.get("groups") == []:
        outcome["matrix"] = "Matrix not built"
    elif mode == "integrate" and group_id:
        group = next((g for g in groups if g.get("group_id") == group_id), None)
        if group is None or Path(str(group_id)).name != group_id:
            return outcome
        group_dir = run_dir / "groups" / group_id
        validation = read_matrix_validation(group_dir / "validation.json")
        if validation:
            outcome["validation"] = {True: "PASS", False: "FAIL"}.get(
                validation.get("passed"), "NOT RUN"
            )
            outcome["validation_record"] = validation
        if outcome["validation"] == "FAIL":
            return outcome
        try:
            with (group_dir / "integrated_matrix.tsv").open(encoding="utf-8", newline="") as handle:
                rows = csv.reader(handle, delimiter="\t")
                header = next(rows, [])
                genes = sum(1 for row in rows if row)
        except (OSError, UnicodeError, csv.Error):
            return outcome
        if len(header) > 1 and genes:
            outcome.update(matrix="Matrix built", actual=dict(
                studies=len(group.get("studies") or []), samples=len(header) - 1, genes=genes
            ))
    return outcome
