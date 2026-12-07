"""Run Phase 4 synthetic-only E-UNIV and E-OFFSET experiments and write JSON/Markdown outputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from bionexus.experiments import run_e_offset_synthetic, run_e_univ_synthetic


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run deterministic Phase 4 synthetic E-UNIV and E-OFFSET experiments")
    parser.add_argument("--out", required=True, help="Output directory for JSON and Markdown evidence")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    e_univ = run_e_univ_synthetic()
    e_offset = run_e_offset_synthetic()

    p_univ = out_dir / "e_univ_synthetic.json"
    p_offset = out_dir / "e_offset_synthetic.json"
    p_md = out_dir / "phase4_experiments_summary.md"

    p_univ.write_text(json.dumps(e_univ, indent=2, sort_keys=True), encoding="utf-8")
    p_offset.write_text(json.dumps(e_offset, indent=2, sort_keys=True), encoding="utf-8")

    t01 = e_univ["t01_cpm_comparison"]
    t02 = e_univ["t02_tpm_comparison"]
    md_lines = [
        "# BioNexus Phase 4 Synthetic Experiments (Evidence Only)",
        "",
        "- Data class: `synthetic_only` (real A3/A5/A6/B/U datasets untouched)",
        "- Policy status: `evidence_only_no_auto_rule_change`",
        "",
        "## E-UNIV Summary",
        f"- T-01 (CPM) lower-error universe: `{t01['lower_error_strategy']}` "
        f"(own RMSE={t01['metrics']['study_own_universe']['rmse']:.4f}, "
        f"intersection RMSE={t01['metrics']['intersection_universe']['rmse']:.4f})",
        f"- T-02 (TPM) lower-error universe: `{t02['lower_error_strategy']}` "
        f"(own RMSE={t02['metrics']['study_own_universe']['rmse']:.4f}, "
        f"intersection RMSE={t02['metrics']['intersection_universe']['rmse']:.4f})",
        "",
        "## E-OFFSET Summary",
        f"- Offsets evaluated: `{e_offset['offsets_tested']}`",
        f"- A3/A6 status: `{e_offset['a3_a6_component_status']}`",
    ]
    p_md.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    def _sha(p: Path) -> str:
        return hashlib.sha256(p.read_bytes()).hexdigest()

    print(
        json.dumps(
            {
                "output_dir": str(out_dir),
                "files": {
                    "e_univ_synthetic.json": _sha(p_univ),
                    "e_offset_synthetic.json": _sha(p_offset),
                    "phase4_experiments_summary.md": _sha(p_md),
                },
                "e_univ_lower_error": {
                    "t01": t01["lower_error_strategy"],
                    "t02": t02["lower_error_strategy"],
                },
                "a3_a6_component_status": e_offset["a3_a6_component_status"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
