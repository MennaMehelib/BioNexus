"""Unit tests for zero-dependency OOXML Excel (.xlsx) export and verification."""

from __future__ import annotations

import json
import csv
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from bionexus.cli import main as cli_main
from bionexus.engine.export import ExportError, export_bundle, verify_bundle
from bionexus.engine.project import EXIT_OK, run_project
from bionexus.engine.synthetic import build_fixture, claims, claims_to_json, gene_id, write_annotation, write_project
from bionexus.engine.xlsx_export import export_xlsx, verify_xlsx
from bionexus.provenance import sha256_file


def test_large_workbook_preserves_matrix_and_optional_blanks(tmp_path):
    fixture = build_fixture(tmp_path / "inputs")
    genes = 3072
    annotation = fixture["annotation"].path
    annotation.write_text(
        "gene_id\tgene_name\n"
        + "".join(f"{gene_id(index)}\tGENE{index}\n" for index in range(1, genes + 1)),
        encoding="utf-8",
    )
    fixture["annotation"] = replace(fixture["annotation"], sha256=sha256_file(annotation))
    inputs = []
    for index, upload in enumerate(fixture["uploads"][:2]):
        samples = [f"{upload.study_id.lower()}_sample_{column:02d}" for column in range(12)]
        matrix = upload.matrix_path.with_name(f"{upload.study_id}_wide.tsv")
        metadata = upload.metadata_path.with_name(f"{upload.study_id}_wide_meta.tsv")
        with matrix.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, delimiter="\t")
            writer.writerow(["gene_id", *samples])
            for gene in range(1, genes + 1):
                values = [f"{(gene + column) % 100 + 250.123456789:.10f}" for column in range(12)]
                if index == 0 and gene == 2:
                    values[0] = "NA"  # The existing SP-T policy excludes this gene.
                writer.writerow([gene_id(gene), *values])
        metadata.write_text(
            "sample_id\ttissue\tcondition\n" + "".join(f"{sample}\tskin\tnormal\n" for sample in samples),
            encoding="utf-8",
        )
        inputs.append(replace(
            upload, matrix_path=matrix, metadata_path=metadata, declared_representation="TPM",
            representation_citation="synthetic quantification protocol: TPM",
        ))
    fixture["uploads"] = inputs
    project = write_project(fixture, tmp_path / "project.json", mode="integrate")
    out_dir = tmp_path / "integration"
    exit_code, run = run_project(project, out_dir, mode="integrate")
    assert exit_code == EXIT_OK
    group = run["summary"]["primary_group"]
    manifest_matrix = out_dir / "groups" / group / "integrated_matrix.tsv"
    xlsx = tmp_path / "large.xlsx"
    export_xlsx(out_dir, xlsx)
    assert verify_xlsx(xlsx, expected_matrix_tsv=manifest_matrix)["passed"]
    with manifest_matrix.open(newline="", encoding="utf-8") as handle:
        expected = list(csv.reader(handle, delimiter="\t"))
    assert len(expected) == genes and len(expected[0]) == 25

    try:
        from openpyxl import load_workbook
    except ImportError:
        return
    book = load_workbook(xlsx, read_only=True, data_only=True)
    try:
        matrix = book["Integrated_Matrix"]
        assert (matrix.max_row, matrix.max_column) == (genes, 25)
        assert tuple(expected[0]) == next(matrix.values)
        assert matrix["A2"].value == gene_id(1)
        assert matrix["A3"].value == gene_id(3)
        assert matrix["B2"].value == pytest.approx(float(expected[1][1]))
        assert matrix.cell(genes, 25).value == pytest.approx(float(expected[-1][-1]))
        ledger = list(book["Sample_Metadata"].values)
        assert len(ledger) == 25
        assert any(value is None or value == "" for row in ledger[1:] for value in row)
    finally:
        book.close()


def test_export_xlsx_integrate_spt_sheets_frozen_panes_and_exact_matrix(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    proj = write_project(fx, tmp_path / "proj.json", mode="integrate")
    integ_dir = tmp_path / "run_integ"
    code, res = run_project(proj, integ_dir, mode="integrate")
    assert code == EXIT_OK

    primary_gid = res["summary"]["primary_group"]
    mat_tsv = integ_dir / "groups" / primary_gid / "integrated_matrix.tsv"
    xlsx_path = tmp_path / "out" / "bionexus_report.xlsx"

    out = export_xlsx(integ_dir, xlsx_path)
    assert out["xlsx_verification"]["passed"] is True
    assert out["sheets"] == [
        "Summary",
        "Integrated_Matrix",
        "Sample_Metadata",
        "Dataset_Manifest",
        "Compatibility",
        "Warnings",
        "Transformations",
        "Validation",
    ]
    ver = verify_xlsx(xlsx_path, expected_matrix_tsv=mat_tsv)
    assert ver["passed"] is True
    assert ver["sheet_count"] == 8

    # Mutating Integrated_Matrix cell in the workbook must fail verify_xlsx parity check
    bad_xlsx = tmp_path / "out" / "tampered.xlsx"
    with zipfile.ZipFile(xlsx_path, "r") as src, zipfile.ZipFile(bad_xlsx, "w") as dst:
        for item in src.infolist():
            blob = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet2.xml":
                blob = blob.replace(b"</t></is></c>", b"_TAMPER</t></is></c>", 1)
            dst.writestr(item, blob)
    bad_ver = verify_xlsx(bad_xlsx, expected_matrix_tsv=mat_tsv)
    assert bad_ver["passed"] is False


def test_export_xlsx_spc_preserves_int64_above_float64_precision(tmp_path):
    ann = write_annotation(tmp_path)
    ann_path = ann.path
    big1 = "9007199254740993"
    big2 = "9007199254740995"
    g1, g2 = gene_id(1), gene_id(2)

    for sid, val in (("SC1", big1), ("SC2", big2)):
        (tmp_path / f"{sid}.tsv").write_text(
            f"gene_id\t{sid.lower()}a\t{sid.lower()}b\n"
            f"{g1}\t{val}\t100\n"
            f"{g2}\t50\t60\n",
            encoding="utf-8",
        )
        (tmp_path / f"{sid}_m.tsv").write_text(
            f"sample_id\ttissue\tcondition\n{sid.lower()}a\tskin\tnormal\n{sid.lower()}b\tskin\tlesional\n",
            encoding="utf-8",
        )

    c_json = claims_to_json(claims("length-normalized gene-level quantification (tool A)"))
    proj = tmp_path / "spc.json"
    proj.write_text(
        json.dumps({
            "schema": "bionexus.project.v1",
            "data_class": "synthetic",
            "mode": "integrate",
            "space": "SP-C",
            "annotation": {"path": str(ann_path), "release": ann.release, "sha256": ann.sha256},
            "studies": [
                {
                    "study_id": sid,
                    "matrix": {"path": str(tmp_path / f"{sid}.tsv"), "sha256": ""},
                    "metadata": {
                        "path": str(tmp_path / f"{sid}_m.tsv"),
                        "sha256": "",
                        "sample_column": "sample_id",
                        "tissue_column": "tissue",
                        "condition_column": "condition",
                    },
                    "representation": "counts",
                    "representation_citation": "synthetic raw int64 counts",
                    "id_namespace": "ensembl_gene",
                    "j02_claims": c_json,
                }
                for sid in ("SC1", "SC2")
            ],
        }),
        encoding="utf-8",
    )
    # Fill SHA-256s accurately
    import hashlib
    doc = json.loads(proj.read_text(encoding="utf-8"))
    doc["annotation"]["sha256"] = hashlib.sha256(ann_path.read_bytes()).hexdigest()
    for st in doc["studies"]:
        st["matrix"]["sha256"] = hashlib.sha256(Path(st["matrix"]["path"]).read_bytes()).hexdigest()
        st["metadata"]["sha256"] = hashlib.sha256(Path(st["metadata"]["path"]).read_bytes()).hexdigest()
    proj.write_text(json.dumps(doc), encoding="utf-8")

    run_dir = tmp_path / "spc_run"
    assert run_project(proj, run_dir, mode="integrate")[0] == EXIT_OK
    xlsx_path = tmp_path / "spc.xlsx"
    out = export_xlsx(run_dir, xlsx_path)
    assert out["xlsx_verification"]["passed"] is True

    # Confirm exact string representation > 2**53 in sheet2.xml (no float64 rounding to 9007199254740992/96)
    with zipfile.ZipFile(xlsx_path, "r") as zf:
        sheet2_xml = zf.read("xl/worksheets/sheet2.xml").decode("utf-8")
    assert big1 in sheet2_xml
    assert big2 in sheet2_xml


def test_export_xlsx_assess_omits_integrated_matrix_and_refuses_tamper_or_overwrite(tmp_path):
    fx = build_fixture(tmp_path / "inputs")
    proj = write_project(fx, tmp_path / "proj_assess.json", mode="assess")
    assess_dir = tmp_path / "run_assess"
    assert run_project(proj, assess_dir, mode="assess")[0] == EXIT_OK

    xlsx_path = tmp_path / "assess.xlsx"
    assert cli_main(["export-xlsx", str(assess_dir), "--out", str(xlsx_path)]) == EXIT_OK
    ver = verify_xlsx(xlsx_path)
    assert ver["passed"] is True
    assert "Integrated_Matrix" not in ver["sheets"]
    assert "Summary" in ver["sheets"]

    # Overwrite refusal (CLI exits non-zero, Python API raises ExportError)
    with pytest.raises(ExportError, match="overwrite"):
        export_xlsx(assess_dir, xlsx_path)
    assert cli_main(["export-xlsx", str(assess_dir), "--out", str(xlsx_path)]) != EXIT_OK

    # Refuses writing inside run_dir
    with pytest.raises(ExportError, match="inside"):
        export_xlsx(assess_dir, assess_dir / "bad.xlsx")

    # Tampering run_dir report.md fails verification before export
    (assess_dir / "report.md").write_text("tampered", encoding="utf-8")
    with pytest.raises(ExportError, match="unverified"):
        export_xlsx(assess_dir, tmp_path / "after_tamper.xlsx")


def test_export_xlsx_ooxml_bookviews_dimension_selection_and_styles_unchanged(tmp_path):
    import xml.etree.ElementTree as ET
    from bionexus.engine.xlsx_export import _col_letter

    fx = build_fixture(tmp_path / "inputs")
    proj = write_project(fx, tmp_path / "proj.json", mode="integrate")
    integ_dir = tmp_path / "run_integ"
    code, res = run_project(proj, integ_dir, mode="integrate")
    assert code == EXIT_OK

    primary_gid = res["summary"]["primary_group"]
    mat_tsv = integ_dir / "groups" / primary_gid / "integrated_matrix.tsv"
    xlsx_path = tmp_path / "out" / "bionexus_ooxml.xlsx"
    zip_path = tmp_path / "out" / "bionexus_ooxml_bundle.zip"

    out = export_xlsx(integ_dir, xlsx_path)
    assert out["xlsx_verification"]["passed"] is True
    assert verify_xlsx(xlsx_path, expected_matrix_tsv=mat_tsv)["passed"] is True
    export_bundle(integ_dir, zip_path)
    assert verify_bundle(zip_path)["passed"] is True

    ns_main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    m = {"m": ns_main}
    with zipfile.ZipFile(xlsx_path, "r") as zf:
        assert zf.testzip() is None
        wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
        wb_root = ET.fromstring(wb_xml)
        children = [el.tag.rsplit("}", 1)[-1] for el in wb_root]
        assert children.index("bookViews") < children.index("sheets")
        wb_view = wb_root.find(".//m:bookViews/m:workbookView", m)
        assert wb_view is not None

        styles_root = ET.fromstring(zf.read("xl/styles.xml"))
        borders = styles_root.findall("./m:borders/m:border", m)
        assert len(borders) == 2  # styles/borders indices untouched

        ws_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet"))
        assert len(ws_names) == 8
        for ws_name in ws_names:
            ws_root = ET.fromstring(zf.read(ws_name))
            rows = ws_root.findall(".//m:sheetData/m:row", m)
            hdr_cells = rows[0].findall("m:c", m)
            expected_dim = f"A1:{_col_letter(len(hdr_cells) - 1)}{len(rows)}"
            dim_el = ws_root.find("./m:dimension", m)
            assert dim_el is not None and dim_el.attrib.get("ref") == expected_dim

            sv = ws_root.find("./m:sheetViews/m:sheetView", m)
            assert sv is not None and sv.attrib.get("workbookViewId") == "0"
            sv_tags = [el.tag.rsplit("}", 1)[-1] for el in sv]
            assert sv_tags == ["pane", "selection"]
            sel = sv.find("./m:selection", m)
            assert sel is not None and sel.attrib == {"pane": "bottomLeft", "activeCell": "A2", "sqref": "A2"}
