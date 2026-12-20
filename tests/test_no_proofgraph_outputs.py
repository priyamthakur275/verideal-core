"""Ensure no user-facing generated output or UI text contains the deprecated name 'ProofGraph'."""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from openpyxl import load_workbook

from verideal.ic_note import render_docx, render_pdf
from verideal.pipeline import exception_report_md, run
from verideal.recalc import find_soffice
from verideal.xlsx_export import build as build_xlsx

ROOT = Path(__file__).resolve().parent.parent


def _strip_comments(html: str) -> str:
    # Strip HTML comments, CSS/JS block comments, and standalone JS // comments outside URLs
    s = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    s = re.sub(r"(?m)^\s*//.*$", "", s)
    return s


def test_no_proofgraph_in_generated_outputs_or_ui(tmp_path: Path):
    res = run()

    # 1. Excel workbook (.xlsx)
    xlsx_path = tmp_path / "working.xlsx"
    build_xlsx(res, str(xlsx_path))
    wb = load_workbook(xlsx_path, data_only=False)
    for ws in wb.worksheets:
        assert "proofgraph" not in ws.title.lower(), f"Sheet title leaks ProofGraph: {ws.title}"
        for row in ws.iter_rows(values_only=True):
            for val in row:
                if isinstance(val, str):
                    assert "proofgraph" not in val.lower(), f"XLSX {ws.title} leaks ProofGraph: {val}"

    readme_hdrs = [c.value for c in wb["README"][11] if c.value is not None]
    extracted_hdrs = [c.value for c in wb["Extracted"][1] if c.value is not None]
    assert "Evidence panel crops" in readme_hdrs
    assert "Evidence panel crops" in extracted_hdrs

    # 2. Word IC Note (.docx)
    docx_path = tmp_path / "ic_note.docx"
    render_docx(res, str(docx_path))
    doc = Document(str(docx_path))
    docx_chunks = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                docx_chunks.append(cell.text)
    for sec in doc.sections:
        docx_chunks.extend(p.text for p in sec.header.paragraphs)
        docx_chunks.extend(p.text for p in sec.footer.paragraphs)
    assert "proofgraph" not in "\n".join(docx_chunks).lower(), "DOCX IC note leaks ProofGraph"

    # 3. PDF IC Note (.pdf) when LibreOffice is available
    if find_soffice():
        pdf_res = render_pdf(docx_path, out_dir=tmp_path)
        assert pdf_res["ok"], pdf_res
        import pymupdf

        pdf_doc = pymupdf.open(pdf_res["path"])
        pdf_text = "\n".join(page.get_text("text") for page in pdf_doc)
        assert "proofgraph" not in pdf_text.lower(), "PDF IC note leaks ProofGraph"

    # 4. Markdown Exception Report (.md)
    md_text = exception_report_md(res)
    assert "proofgraph" not in md_text.lower(), "Exception report MD leaks ProofGraph"

    # 5. Audit Trail CSV (.csv)
    csv_path = tmp_path / "audit.csv"
    res["log"].export_csv(csv_path)
    csv_text = csv_path.read_text(encoding="utf-8")
    assert "proofgraph" not in csv_text.lower(), "Audit CSV leaks ProofGraph"

    # 6. UI static HTML (comments stripped)
    ui_html = (ROOT / "verideal" / "static" / "index.html").read_text(encoding="utf-8")
    assert "proofgraph" not in _strip_comments(ui_html).lower(), "UI HTML leaks ProofGraph"
