"""Deterministic synthetic fixtures for the SP-T engine (stage S1 demo and tests).

A known model generates every study: integer fragment counts c_gj and gene
lengths L_g; TPM_gj = 1e6 · (c/L) / Σ(c/L) over the genes a study reports.
No real data are read. Studies:

- S1 TPM, complete over its genes, printed with 6 decimals (D3: unchanged)
- S2 FPKM, Ensembl IDs, one gene with NA (R-06), one sample without metadata
- S3 TPM filtered from a larger universe (D3: re-closed); a liver sample, a sample
  without tissue and a sample without condition (E-8)
- S4 RPKM, symbols + aliases: N-03 steps 1, 2 and 3 (fractional assignment)
- S5 RPKM, symbols: N-03 step 4 (no assignment evidence) + unmapped/ambiguous symbols
- S6, S7 TPM from another quantification approach (no impact evidence vs S1–S5):
  they form their own valid group
- X1 counts declared as counts (not SP-T), X2 negative values, X3 TPM summing > 1e6,
  X4 integer values declared FPKM
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from ..j02 import COMPONENTS, CRITICALITY, ComponentClaim
from .model import PinnedAnnotation, StudyUpload

N_GENES = 40
SEED = 20261206


def gene_id(k: int) -> str:
    return f"ENSG{k:011d}"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_annotation(root: Path) -> PinnedAnnotation:
    lines = ["gene_id\tgene_name\tgene_alias"]
    for k in range(1, N_GENES + 1):
        alias = f"ALIAS{k}" if k in (7, 8, 9, 10) else ""
        name = "AMB1" if k in (39, 40) else f"GENE{k}"
        lines.append(f"{gene_id(k)}.{k % 5 + 1}\t{name}\t{alias}")
    path = root / "annotation_synthetic_r1.tsv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return PinnedAnnotation(path=path, release="synthetic-r1", sha256=_sha(path))


def model(seed: int = SEED, n_samples: int = 6):
    rng = np.random.default_rng(seed)
    lengths = rng.integers(500, 8000, size=N_GENES).astype(np.float64)
    counts = rng.integers(5, 5000, size=(N_GENES, n_samples)).astype(np.float64)
    return lengths, counts


def true_tpm(counts: np.ndarray, lengths: np.ndarray, genes: list[int]) -> np.ndarray:
    idx = [g - 1 for g in genes]
    rate = counts[idx] / lengths[idx, None]
    return rate / rate.sum(axis=0) * 1e6


def claims(approach: str) -> dict[str, ComponentClaim]:
    out = {}
    for comp in COMPONENTS:
        if comp == "mapping_reference_feature_mapping_evidence":
            continue
        crit = CRITICALITY[comp][0]
        value = approach if comp == "quantification_approach" else f"synthetic:{comp}:v1"
        kwargs = dict(value=value, citation=f"synthetic protocol §{comp}",
                      source_scope="study", source_level="protocol", complete=True)
        if crit == "CONDITIONAL":
            kwargs.update(applicability="APPLIES",
                          applicability_basis="synthetic protocol documents the mechanism",
                          applicability_evidence=("synthetic protocol",))
        if approach != "length-normalized gene-level quantification (tool A)":
            kwargs.update(missing_route="need_fact")
        out[comp] = ComponentClaim(**kwargs)
    return out


def _write(path: Path, header: list[str], rows: list[tuple[str, list[str]]]) -> Path:
    lines = ["\t".join(header)] + ["\t".join([label, *vals]) for label, vals in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def _metadata(path: Path, rows: list[tuple[str, str, str]]) -> Path:
    lines = ["sample_id\ttissue\tcondition"] + ["\t".join(r) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def build_fixture(root: Path, *, include_negatives: bool = True) -> dict:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    ann = write_annotation(root)
    lengths, counts = model()
    A = "length-normalized gene-level quantification (tool A)"
    B = "transcript-level EM quantification summed to genes (tool B)"
    uploads: list[StudyUpload] = []
    expected: dict = {"lengths": lengths.tolist(), "counts": counts.tolist()}

    # S1 TPM complete, genes 1-36, 3 samples, 6 decimals
    g1 = list(range(1, 37))
    t1 = true_tpm(counts[:, 0:3], lengths, g1)
    rows = [(f"{gene_id(g)}.{g % 5 + 1}", [f"{v:.6f}" for v in t1[i]]) for i, g in enumerate(g1)]
    m1 = _write(root / "S1_tpm.tsv", ["gene_id", "s1a", "s1b", "s1c"], rows)
    md1 = _metadata(root / "S1_meta.tsv", [("s1a", "skin", "lesional"), ("s1b", "skin", "normal"),
                                            ("s1c", "skin", "lesional")])
    uploads.append(StudyUpload("S1", m1, "TPM", "synthetic methods: TPM", "ensembl_gene", md1,
                               j02_claims=claims(A)))

    # S2 FPKM genes 1-38, NA in gene 2 sample s2b, sample s2d without metadata
    g2 = list(range(1, 39))
    c2 = counts[[g - 1 for g in g2]][:, 0:4]
    fpkm = c2 * 1e9 / (lengths[[g - 1 for g in g2], None] * c2.sum(axis=0))
    rows = []
    for i, g in enumerate(g2):
        vals = [repr(float(v)) for v in fpkm[i]]
        if g == 2:
            vals[1] = "NA"
        rows.append((gene_id(g), vals))
    m2 = _write(root / "S2_fpkm.tsv", ["gene_id", "s2a", "s2b", "s2c", "s2d"], rows)
    md2 = _metadata(root / "S2_meta.tsv", [("s2a", "skin", "lesional"), ("s2b", "skin", "normal"),
                                            ("s2c", "skin", "normal")])
    uploads.append(StudyUpload("S2", m2, "FPKM", "synthetic methods: FPKM", "ensembl_gene", md2,
                               quantifier_family="tool A", universe_citation="synthetic: complete",
                               j02_claims=claims(A)))

    # S3 TPM over genes 1-40, filtered to 3-34 (sum < 1e6), 5 samples
    full = true_tpm(counts[:, 1:6], lengths, list(range(1, 41)))
    g3 = list(range(3, 35))
    rows = [(gene_id(g), [repr(float(v)) for v in full[g - 1]]) for g in g3]
    m3 = _write(root / "S3_tpm_filtered.tsv", ["gene_id", "s3a", "s3b", "s3c", "s3d", "s3e"], rows)
    md3 = _metadata(root / "S3_meta.tsv", [("s3a", "skin", "lesional"), ("s3b", "skin", ""),
                                            ("s3c", "liver", "normal"), ("s3d", "", "normal"),
                                            ("s3e", "skin", "normal")])
    uploads.append(StudyUpload("S3", m3, "TPM", "synthetic methods: TPM (filtered)",
                               "ensembl_gene", md3, j02_claims=claims(A)))

    # S4 RPKM symbols 1-36 + ALIAS7 (identical), ALIAS8 (zero), ALIAS9 (different, fractional)
    g4 = list(range(1, 37))
    c4 = counts[[g - 1 for g in g4]][:, 2:5]
    rpkm = c4 * 1e9 / (lengths[[g - 1 for g in g4], None] * c4.sum(axis=0))
    rows = [(f"GENE{g}", [repr(float(v)) for v in rpkm[i]]) for i, g in enumerate(g4)]
    rows.append(("ALIAS7", [repr(float(v)) for v in rpkm[6]]))
    rows.append(("ALIAS8", ["0", "0", "0"]))
    rows.append(("ALIAS9", [repr(float(v) / 4) for v in rpkm[8]]))
    m4 = _write(root / "S4_rpkm_symbols.tsv", ["gene_symbol", "s4a", "s4b", "s4c"], rows)
    md4 = _metadata(root / "S4_meta.tsv", [("s4a", "skin", "lesional"), ("s4b", "skin", "normal"),
                                            ("s4c", "skin", "lesional")])
    uploads.append(StudyUpload("S4", m4, "RPKM", "synthetic methods: RPKM", "symbol", md4,
                               quantifier_family="tool A", read_assignment="fractional",
                               read_assignment_citation="synthetic methods: fractional assignment",
                               j02_claims=claims(A)))

    # S5 RPKM symbols with ALIAS10 different, no assignment evidence; NOTAGENE, AMB1
    c5 = counts[[g - 1 for g in g4]][:, 3:6]
    rpkm5 = c5 * 1e9 / (lengths[[g - 1 for g in g4], None] * c5.sum(axis=0))
    rows = [(f"GENE{g}", [repr(float(v)) for v in rpkm5[i]]) for i, g in enumerate(g4)]
    rows.append(("ALIAS10", [repr(float(v) / 3) for v in rpkm5[9]]))
    rows.append(("NOTAGENE", ["1.5", "2.5", "3.5"]))
    rows.append(("AMB1", ["4.5", "5.5", "6.5"]))
    m5 = _write(root / "S5_rpkm_symbols.tsv", ["gene_symbol", "s5a", "s5b", "s5c"], rows)
    md5 = _metadata(root / "S5_meta.tsv", [("s5a", "skin", "normal"), ("s5b", "skin", "lesional"),
                                            ("s5c", "skin", "normal")])
    uploads.append(StudyUpload("S5", m5, "RPKM", "synthetic methods: RPKM", "symbol", md5,
                               quantifier_family="tool A", j02_claims=claims(A)))

    # S6, S7: other pipeline (tool B), TPM, genes 1-30
    for sid, cols in (("S6", slice(0, 4)), ("S7", slice(2, 6))):
        g = list(range(1, 31))
        t = true_tpm(counts[:, cols], lengths, g)
        names = [f"{sid.lower()}{x}" for x in "abcd"]
        rows = [(gene_id(k), [repr(float(v)) for v in t[i]]) for i, k in enumerate(g)]
        m = _write(root / f"{sid}_tpm_toolB.tsv", ["gene_id", *names], rows)
        md = _metadata(root / f"{sid}_meta.tsv", [(n, "skin", "lesional") for n in names])
        uploads.append(StudyUpload(sid, m, "TPM", "synthetic methods: TPM (tool B)",
                                   "ensembl_gene", md, j02_claims=claims(B)))

    if include_negatives:
        md = _metadata(root / "X_meta.tsv", [("x1", "skin", "normal"), ("x2", "skin", "normal")])
        ints = [(gene_id(g), [str(int(counts[g - 1, 0])), str(int(counts[g - 1, 1]))])
                for g in range(1, 31)]
        uploads.append(StudyUpload("X1", _write(root / "X1_counts.tsv", ["gene_id", "x1", "x2"], ints),
                                   "counts", "synthetic: raw counts", "ensembl_gene", md))
        neg = [(gene_id(g), [repr(float(np.log2(counts[g - 1, 0] / 1000))), "1.25"])
               for g in range(1, 31)]
        uploads.append(StudyUpload("X2", _write(root / "X2_negative.tsv", ["gene_id", "x1", "x2"], neg),
                                   "TPM", "synthetic: claims TPM", "ensembl_gene", md))
        big = [(gene_id(g), ["50000.5", "40000.25"]) for g in range(1, 31)]
        uploads.append(StudyUpload("X3", _write(root / "X3_tpm_over.tsv", ["gene_id", "x1", "x2"], big),
                                   "TPM", "synthetic: claims TPM", "ensembl_gene", md))
        uploads.append(StudyUpload("X4", _write(root / "X4_int_fpkm.tsv", ["gene_id", "x1", "x2"], ints),
                                   "FPKM", "synthetic: claims FPKM", "ensembl_gene", md,
                                   quantifier_family="tool A"))
    expected["uploads"] = [u.study_id for u in uploads]
    return {"annotation": ann, "uploads": uploads, "expected": expected,
            "approach_A": A, "approach_B": B}


def claims_to_json(claims: dict) -> dict:
    import dataclasses

    return {k: {f: (list(v) if isinstance(v, tuple) else v)
                for f, v in dataclasses.asdict(c).items()} for k, c in claims.items()}


def write_project(fx: dict, path: Path, *, mode: str = "integrate",
                  data_class: str = "synthetic") -> Path:
    """Write the fixture as a bionexus.project.v1 file (paths relative to the project)."""
    import json
    import os

    path = Path(path)
    def rel(p) -> str:
        try:
            return os.path.relpath(Path(p), path.parent).replace("\\", "/")
        except ValueError:          # different drive: keep the absolute path
            return str(Path(p).resolve())
    studies = []
    for u in fx["uploads"]:
        st = {"study_id": u.study_id,
              "matrix": {"path": rel(u.matrix_path), "sha256": _sha(u.matrix_path)},
              "representation": u.declared_representation,
              "representation_citation": u.representation_citation,
              "id_namespace": u.id_namespace}
        if u.metadata_path is not None:
            st["metadata"] = {"path": rel(u.metadata_path), "sha256": _sha(u.metadata_path)}
        optional = {"quantifier_family": u.quantifier_family,
                    "universe_citation": u.universe_citation,
                    "read_assignment_citation": u.read_assignment_citation}
        st.update({k: v for k, v in optional.items() if v})
        if u.read_assignment != "unknown":
            st["read_assignment"] = u.read_assignment
        if u.j02_claims:
            st["j02_claims"] = claims_to_json(u.j02_claims)
        studies.append(st)
    ann = fx["annotation"]
    doc = {"schema": "bionexus.project.v1", "data_class": data_class, "mode": mode,
           "space": "SP-T", "offset_c_T": 1.0,
           "annotation": {"path": rel(ann.path), "release": ann.release, "sha256": ann.sha256},
           "studies": studies}
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8", newline="\n")
    return path
