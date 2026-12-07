"""Reproducible end-to-end BioNexus V1 demonstration using synthetic human bulk RNA-seq datasets.

Runs completely offline without touching any real data or protected repository fixtures,
demonstrates all four compatibility outcomes (compatible, compatible_with_warnings,
requires_manual_review, incompatible) plus M1 scope refusal, verifies V-01 validation,
runs verify-run / report-html / export / verify-bundle, and proves input immutability.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from bionexus.cli import main as cli_main, run_intake
from bionexus.engine.export import verify_bundle
from bionexus.engine.project import EXIT_OK, verify_run
from bionexus.provenance import sha256_file
from bionexus.web import build_v1_demo_workspace


def _build_project_json(demo: dict, out_path: Path) -> Path:
    ann = demo["annotation"]

    def rel(p: str | Path) -> str:
        try:
            return os.path.relpath(Path(p), out_path.parent).replace("\\", "/")
        except ValueError:
            return str(Path(p).resolve())

    studies = []
    for st in demo["studies"]:
        entry: dict = {
            "study_id": st["study_id"],
            "matrix": {"path": rel(st["matrix_path"]), "sha256": st["matrix_sha256"]},
            "representation": st["representation"],
            "representation_citation": st["representation_citation"],
            "id_namespace": st["id_namespace"],
        }
        if st.get("metadata_path"):
            meta_obj: dict = {
                "path": rel(st["metadata_path"]),
                "sha256": st["metadata_sha256"],
                "sample_column": st.get("sample_column") or "sample_id",
            }
            if st.get("decisions_path"):
                meta_obj["decisions"] = {
                    "path": rel(st["decisions_path"]),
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
        if st.get("j02_claims"):
            entry["j02_claims"] = st["j02_claims"]
        studies.append(entry)

    doc = {
        "schema": "bionexus.project.v1",
        "data_class": "synthetic",
        "mode": "integrate",
        "space": "SP-T",
        "offset_c_T": 1.0,
        "annotation": {
            "path": rel(ann["path"]),
            "release": ann["release"],
            "sha256": ann["sha256"],
        },
        "studies": studies,
    }
    out_path.write_text(json.dumps(doc, indent=2), encoding="utf-8", newline="\n")
    return out_path


def run_demo(output_dir: Path) -> dict:
    output_dir = Path(output_dir).resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ValueError(f"demo output directory must be empty or new: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    inputs_dir = output_dir / "inputs"
    demo = build_v1_demo_workspace(inputs_dir)
    project_path = _build_project_json(demo, output_dir / "project.json")

    # Add an explicit out-of-scope dataset (Mus musculus) for M1 intake demonstration
    oos_matrix = inputs_dir / "OOS_mouse_tpm.tsv"
    oos_matrix.write_bytes(Path(demo["studies"][0]["matrix_path"]).read_bytes())
    oos_meta = inputs_dir / "OOS_mouse_meta.tsv"
    oos_meta.write_text(
        "sample_id\ttissue\tcondition\torganism\n"
        "s1a\tskin\tnormal\tMus musculus\n"
        "s1b\tskin\tlesional\tMus musculus\n"
        "s1c\tskin\tnormal\tMus musculus\n",
        encoding="utf-8",
        newline="\n",
    )

    tracked_inputs = sorted(p for p in inputs_dir.rglob("*") if p.is_file())
    before_hashes = {str(p.relative_to(output_dir)).replace("\\", "/"): sha256_file(p) for p in tracked_inputs}

    # Step 1: Intake (in-scope vs out-of-scope)
    s1 = next(s for s in demo["studies"] if s["study_id"] == "S1")
    intake_ok = run_intake(
        matrix_path=s1["matrix_path"],
        metadata_path=s1["metadata_path"],
        out_dir=output_dir / "intake_S1",
        declared={
            "study": "S1",
            "organism": "Homo sapiens",
            "technology": "bulk RNA-seq",
            "level": "gene",
            "representation": "TPM",
            "id_type": "ensembl_gene",
        },
        metadata_id_column="sample_id",
    )
    intake_oos = run_intake(
        matrix_path=oos_matrix,
        metadata_path=oos_meta,
        out_dir=output_dir / "intake_OOS_mouse",
        declared={
            "study": "OOS_mouse",
            "organism": "Mus musculus",
            "technology": "bulk RNA-seq",
            "level": "gene",
            "representation": "TPM",
            "id_type": "ensembl_gene",
        },
        metadata_id_column="sample_id",
    )
    assert intake_oos.state.value == "incompatible"

    # Step 2: Assess mode (compatibility only, no matrix written)
    assess_dir = output_dir / "run_assess"
    assert cli_main(["assess", str(project_path), "--out", str(assess_dir)]) == EXIT_OK
    assert cli_main(["verify-run", str(assess_dir)]) == EXIT_OK
    assert not list(assess_dir.rglob("integrated_matrix.tsv"))

    # Step 3: Integrate mode (permitted integration only)
    integ_dir = output_dir / "run_integrate"
    assert cli_main(["integrate", str(project_path), "--out", str(integ_dir)]) == EXIT_OK
    assert cli_main(["verify-run", str(integ_dir)]) == EXIT_OK

    manifest = json.loads((integ_dir / "run_manifest.json").read_text(encoding="utf-8"))
    pair_states = manifest["summary"]["pair_states"]
    observed_states = set(pair_states.values())
    expected_states = {
        "compatible",
        "compatible_with_warnings",
        "requires_manual_review",
        "incompatible",
    }
    assert observed_states == expected_states, f"missing expected compatibility states: {observed_states}"

    groups = manifest["summary"]["groups"]
    assert groups and all(g["validation_passed"] for g in groups)

    # Step 4: Read-only HTML report & verified export bundle
    html_path = output_dir / "report.html"
    bundle_path = output_dir / "bionexus_demo_bundle.zip"
    assert cli_main(["report-html", str(integ_dir), "--out", str(html_path)]) == EXIT_OK
    assert cli_main(["export", str(integ_dir), "--out", str(bundle_path)]) == EXIT_OK
    assert cli_main(["verify-bundle", str(bundle_path)]) == EXIT_OK

    run_ver = verify_run(integ_dir)
    bundle_ver = verify_bundle(bundle_path)
    assert run_ver["passed"] and bundle_ver["passed"]

    # Step 5: Verify zero input mutation
    after_hashes = {str(p.relative_to(output_dir)).replace("\\", "/"): sha256_file(p) for p in tracked_inputs}
    assert before_hashes == after_hashes, "input file hash changed during run!"

    summary = {
        "output_dir": str(output_dir),
        "intake_in_scope_state": intake_ok.state.value,
        "intake_out_of_scope_state": intake_oos.state.value,
        "studies_admitted": manifest["summary"]["studies_admitted"],
        "studies_excluded": manifest["summary"]["studies_excluded"],
        "pair_states": pair_states,
        "observed_compatibility_states": sorted(observed_states),
        "integrated_groups": groups,
        "questions_count": manifest["summary"]["questions"],
        "verify_run_passed": run_ver["passed"],
        "verify_bundle_passed": bundle_ver["passed"],
        "html_report": str(html_path),
        "export_bundle": str(bundle_path),
        "inputs_verified_unchanged": len(before_hashes),
    }
    (output_dir / "demo_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run reproducible BioNexus V1 end-to-end synthetic demo")
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Empty or new directory for demo inputs and outputs (default: fresh temp dir)",
    )
    args = parser.parse_args(argv)
    out = Path(args.output_dir) if args.output_dir else Path(tempfile.mkdtemp(prefix="bionexus_demo_"))
    summary = run_demo(out)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
