"""IC Note draft (.docx) renderer (Task 5). Facts, calculations and AI narrative are visually tagged and
coloured differently; every fact carries its citation; the decision block is left blank for humans."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

BLUE = RGBColor(0x00, 0x33, 0xA0)
BLACK = RGBColor(0x14, 0x21, 0x3D)
PURPLE = RGBColor(0x6B, 0x2E, 0x8F)
RED = RGBColor(0xB4, 0x23, 0x18)
GREY = RGBColor(0x55, 0x5F, 0x6D)


def _run(p, text, color=BLACK, bold=False, italic=False, size=10.5):
    r = p.add_run(text)
    r.font.color.rgb, r.font.bold, r.font.italic, r.font.size = color, bold, italic, Pt(size)
    return r


def _shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def _widths(table, inches):
    table.autofit = False
    tblPr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tblPr.append(layout)
    for gc, w in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), inches):
        gc.set(qn("w:w"), str(int(w * 1440)))          # grid widths (twips) are what Word/LibreOffice lay out
    for row in table.rows:
        for cell, w in zip(row.cells, inches):
            cell.width = Inches(w)


def _keep_together(table):
    """Rows never split across pages, and every row stays with the next, so the table moves as a block."""
    rows = table.rows
    for i, row in enumerate(rows):
        trPr = row._tr.get_or_add_trPr()
        cs = OxmlElement("w:cantSplit")
        trPr.append(cs)
        if i < len(rows) - 1:
            for cell in row.cells:
                for par in cell.paragraphs:
                    par.paragraph_format.keep_with_next = True


def _small(table, size=9):
    for row in table.rows:
        for cell in row.cells:
            for par in cell.paragraphs:
                for r in par.runs:
                    r.font.size = Pt(size)


def render_docx(res: dict, path: str) -> str:
    doc = Document()
    for sec in doc.sections:
        sec.left_margin = sec.right_margin = Inches(0.8)
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Arial", Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")

    banner = doc.add_paragraph()
    banner.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _run(banner, "MACHINE-GENERATED DRAFT - FOR AUTHORISED HUMAN REVIEW. NOT AN INVESTMENT DECISION.", RED, bold=True, size=10)

    issuer = next((f for s in res["sections"] for f in s.verified_facts if "issuer_name" in f), "")
    name = issuer.split("= ", 1)[1].split(" text", 1)[0] if "= " in issuer else "Issuer"
    doc.add_heading(f"Investment Committee Note (Draft): {name}", level=0)
    meta = doc.add_paragraph()
    _run(meta, f"Template: {res['template']['label']}   |   Policy: {res['policy']['policy_version']}   |   "
               f"As-of: {res['store'].as_of.isoformat()}   |   Package version: {res['log'].version}", GREY, size=9)

    leg = doc.add_paragraph()
    _run(leg, "Legend: ", bold=True, size=9)
    _run(leg, "[EXTRACTED] source fact with citation   ", BLUE, size=9)
    _run(leg, "[COMPUTED] deterministic calculation   ", BLACK, size=9)
    _run(leg, "[AI NARRATIVE] model-drafted text, needs approval", PURPLE, italic=True, size=9)

    concl = doc.add_paragraph()
    _run(concl, res["conclusion"]["text"], RED if res["conclusion"]["blocked"] else BLACK, bold=True)
    for reason in res["conclusion"]["reasons"][:12]:
        doc.add_paragraph(reason, style="List Bullet")

    comments = res.get("comments") or []
    for sec in res["sections"]:
        doc.add_heading(sec.section_name, level=1)
        for f in sec.verified_facts:
            _run(doc.add_paragraph(style="List Bullet"), f, BLUE, size=9.5)
        for c in sec.calculated_facts:
            _run(doc.add_paragraph(style="List Bullet"), c, BLACK, size=9.5)
        if sec.section_name == "Compliance status":
            t = doc.add_table(rows=1, cols=5)
            t.style = "Table Grid"
            for i, h in enumerate(["Rule", "Policy Clause", "Threshold", "Actual", "Status"]):
                t.rows[0].cells[i].text = h
                _shade(t.rows[0].cells[i], "0F1B2D")
                for r in t.rows[0].cells[i].paragraphs[0].runs:
                    r.font.color.rgb, r.font.bold = RGBColor(0xFF, 0xFF, 0xFF), True
            for tr in res["tests"]:
                row = t.add_row().cells
                is_syn = tr.is_synthetic or ("SYNTHETIC" in tr.system_note)
                is_pend = tr.clause_pending or str(tr.policy_clause).upper().startswith("PENDING")
                st_txt = tr.status.value + (" [SYNTHETIC INPUT]" if is_syn else "") + (" [PENDING CLAUSE]" if is_pend and not is_syn else "")
                for i, v in enumerate([tr.rule, tr.policy_clause, tr.threshold, tr.actual_value or "UNAVAILABLE", st_txt]):
                    row[i].text = v
            _small(t)
            _widths(t, [1.55, 1.35, 1.45, 1.35, 1.2])
            for row in t.rows:
                trPr = row._tr.get_or_add_trPr()
                trPr.append(OxmlElement("w:cantSplit"))
            for c in comments:
                if getattr(c.target_type, "value", str(c.target_type)) == "policy":
                    ts_utc = c.timestamp.strftime("%Y-%m-%d %H:%M UTC")
                    _run(
                        doc.add_paragraph(style="List Bullet"),
                        f"[REVIEWER COMMENT — {c.target_id}] {c.actor} ({c.role}, {ts_utc}): {c.text}",
                        GREY,
                        size=9,
                    )
        if sec.narrative:
            np_ = doc.add_paragraph()
            np_.paragraph_format.space_before = Pt(8)
            _run(np_, sec.narrative, PURPLE, italic=True, size=9.5)
        if sec.sources:
            _run(doc.add_paragraph(), "Sources: " + "; ".join(sec.sources), GREY, size=8.5)
        for c in comments:
            if getattr(c.target_type, "value", str(c.target_type)) == "section" and c.target_id == sec.section_name:
                ts_utc = c.timestamp.strftime("%Y-%m-%d %H:%M UTC")
                _run(
                    doc.add_paragraph(style="List Bullet"),
                    f"[REVIEWER COMMENT] {c.actor} ({c.role}, {ts_utc}): {c.text}",
                    GREY,
                    size=9,
                )
        _run(doc.add_paragraph(), f"Reviewer status: {sec.reviewer_status}", GREY, size=8.5)

    if comments:
        doc.add_heading("Reviewer comments", level=1)
        for c in comments:
            tt = getattr(c.target_type, "value", str(c.target_type)).upper()
            ts_utc = c.timestamp.strftime("%Y-%m-%d %H:%M UTC")
            _run(
                doc.add_paragraph(style="List Bullet"),
                f"[{tt}: {c.target_id}] {c.text} — {c.actor} ({c.role}, {ts_utc})",
                BLACK,
                size=9,
            )

    doc.add_heading("Open exceptions", level=1)
    open_ex = [e for e in res["exceptions"] if not e.resolved]
    _run(doc.add_paragraph(), f"{len(open_ex)} open of {len(res['exceptions'])} (full detail in the Exception Report).", size=9.5)
    for e in open_ex[:25]:
        _run(doc.add_paragraph(style="List Bullet"), f"{e.exception_id} [{e.severity}] {e.category.value}: {e.subject}", size=9)

    h = doc.add_heading("Decision (to be completed by authorised humans)", level=1)
    h.paragraph_format.keep_with_next = True
    t = doc.add_table(rows=5, cols=2)
    t.style = "Table Grid"
    for i, lab in enumerate(["Decision (Invest / Do not invest / Defer)", "Amount and conditions", "Prepared by (maker)",
                             "Approved by (checker / IC)", "Date"]):
        t.rows[i].cells[0].text = lab
        t.rows[i].cells[1].text = ""
    wf = res.get("workflow")
    if wf is not None:
        t.rows[2].cells[1].text = wf.prepared_by or ""
    _widths(t, [3.0, 3.9])
    _keep_together(t)
    doc.save(path)
    return path


def render_pdf(docx_path: str | Path, out_dir: str | Path | None = None, timeout: int = 120) -> dict:
    """Convert a generated .docx IC Note to print-ready .pdf using headless LibreOffice.

    Returns {'ok': True, 'path': <pdf_path>} or {'ok': False, 'path': None, 'reason': ...}.
    Never raises if LibreOffice (soffice) is unavailable.
    """
    from .recalc import find_soffice

    soffice = find_soffice()
    if not soffice:
        return {"ok": False, "path": None, "reason": "LibreOffice (soffice) not found; install it or set VERIDEAL_SOFFICE"}
    src = Path(docx_path).resolve()
    if not src.exists():
        return {"ok": False, "path": None, "reason": f"Source IC Note docx not found: {src}"}
    target_dir = Path(out_dir or src.parent).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="verideal-lo-pdf-")).resolve()
    cmd = [
        soffice,
        "--headless",
        "--norestore",
        f"-env:UserInstallation={profile.as_uri()}",
        "--convert-to",
        "pdf",
        "--outdir",
        str(target_dir),
        str(src),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "path": None, "reason": f"LibreOffice PDF conversion timed out after {timeout}s"}
    except OSError as exc:
        return {"ok": False, "path": None, "reason": f"LibreOffice PDF conversion failed: {exc}"}
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    pdf_path = target_dir / f"{src.stem}.pdf"
    if not pdf_path.exists():
        detail = (proc.stderr or proc.stdout or "").strip()[:200]
        return {"ok": False, "path": None, "reason": f"LibreOffice did not produce {pdf_path.name}" + (f": {detail}" if detail else "")}
    try:
        head = pdf_path.read_bytes()[:5]
    except OSError as exc:
        return {"ok": False, "path": None, "reason": f"Could not verify generated PDF: {exc}"}
    if not head.startswith(b"%PDF"):
        return {"ok": False, "path": None, "reason": f"Generated file {pdf_path.name} is not a valid PDF"}
    return {"ok": True, "path": str(pdf_path)}


def exception_free(res) -> bool:
    return not any(not e.resolved for e in res["exceptions"])
