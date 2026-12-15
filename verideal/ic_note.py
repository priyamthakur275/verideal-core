"""IC Note draft (.docx) renderer (Task 5). Facts, calculations and AI narrative are visually tagged and
coloured differently; every fact carries its citation; the decision block is left blank for humans."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

BLUE = RGBColor(0x00, 0x33, 0xA0)
NAVY = RGBColor(0x0F, 0x1B, 0x2D)
BLACK = RGBColor(0x14, 0x21, 0x3D)
PURPLE = RGBColor(0x6B, 0x2E, 0x8F)
RED = RGBColor(0xB4, 0x23, 0x18)
GREY = RGBColor(0x4B, 0x55, 0x63)

_FONT = "Arial"
_CONTENT_W = 6.85


def _set_font(r, size=10, color=BLACK, bold=False, italic=False):
    r.font.name = _FONT
    r.font.size = Pt(size)
    r.font.color.rgb = color
    r.font.bold = bold
    r.font.italic = italic
    rPr = r._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    for k in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rFonts.set(qn(k), _FONT)


def _run(p, text, color=BLACK, bold=False, italic=False, size=9.5):
    r = p.add_run(text)
    _set_font(r, size=size, color=color, bold=bold, italic=italic)
    return r


def _p_shade(p, fill_hex: str, border_hex: str | None = None, left_hex: str | None = None):
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    pPr.append(shd)
    if border_hex or left_hex:
        pBdr = OxmlElement("w:pBdr")
        sides = ("top", "bottom", "left", "right") if border_hex else ("left",)
        for side in sides:
            b = OxmlElement(f"w:{side}")
            is_left = side == "left" and left_hex
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), "18" if is_left else "4")
            b.set(qn("w:space"), "6")
            b.set(qn("w:color"), left_hex if is_left else (border_hex or left_hex))
            pBdr.append(b)
        pPr.append(pBdr)


def _p_rule_bottom(p, color_hex="CBD5E1", sz="6"):
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    b.set(qn("w:val"), "single")
    b.set(qn("w:sz"), sz)
    b.set(qn("w:space"), "4")
    b.set(qn("w:color"), color_hex)
    pBdr.append(b)
    pPr.append(pBdr)


def _p_rule_top(p, color_hex="CBD5E1", sz="4"):
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:top")
    b.set(qn("w:val"), "single")
    b.set(qn("w:sz"), sz)
    b.set(qn("w:space"), "4")
    b.set(qn("w:color"), color_hex)
    pBdr.append(b)
    pPr.append(pBdr)


def _add_field(p, field_name: str, size=8.5, color=GREY):
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), f" {field_name} ")
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "1"
    r.append(t)
    fld.append(r)
    p._p.append(fld)


def _doc_short_map(store) -> dict[str, str]:
    m: dict[str, str] = {}
    if not store or not getattr(store, "documents", None):
        return m
    for d in store.documents.values():
        t = (getattr(d, "type", "") or "").lower()
        tier = int(getattr(d, "source_tier", 9))
        fn = getattr(d, "file_name", "") or ""
        if tier == 1 or ("red herring" in t and "draft" not in t):
            lbl = "RHP"
        elif "draft" in t or "drhp" in fn.lower() or "dap" in fn.lower():
            lbl = "DRHP"
        elif "abridged" in t:
            lbl = "AP"
        elif "anchor" in t:
            lbl = "Anchor"
        elif "rating" in t or "crisil" in fn.lower():
            lbl = "Rating"
        elif tier == 5:
            low = fn.lower()
            if "listing_peers" in low:
                lbl = "Listing peers"
            elif "subscription" in low:
                lbl = "NSE subscription"
            elif "chittorgarh" in low:
                lbl = "Chittorgarh"
            elif "tapetide" in low:
                lbl = "Tapetide"
            elif "inc42" in low:
                lbl = "Inc42"
            elif "5paisa" in low:
                lbl = "5paisa"
            elif "mstock" in low:
                lbl = "mStock"
            else:
                lbl = fn.rsplit(".", 1)[0].replace("_", " ")[:24]
        else:
            lbl = getattr(d, "document_id", fn)
        if fn:
            m[fn] = lbl
    return m


def _short_cite(text: str, short_map: dict[str, str]) -> str:
    if not text:
        return text

    def _clean_ref(file_part: str, page_part: str) -> str:
        lbl = short_map.get(file_part.strip())
        if not lbl:
            fl = file_part.lower()
            lbl = "RHP" if "rhp" in fl else "AP" if "abridged" in fl else "Anchor" if "anchor" in fl else file_part.strip()
        pm = re.search(r"p\.\s*\d+", page_part)
        if pm:
            return f"{lbl} {pm.group(0).replace(' ', '')}"
        sec = re.sub(r"\s*\(printed \d+\)", "", page_part).strip()
        return f"{lbl}, {sec}" if sec else lbl

    # [filename.ext, p.94 (printed 90); rule] -> [RHP p.94]
    out = re.sub(
        r"\[([^\[\],]+\.(?:pdf|html?|json|csv|txt))\s*,\s*([^\[\];]+?)(?:\s*;[^\[\]]*)?\]",
        lambda m: f"[{_clean_ref(m.group(1), m.group(2))}]",
        text,
    )
    # per filename.ext, p.94 (printed 90) -> per RHP p.94
    out = re.sub(
        r"([A-Za-z0-9_.-]+\.(?:pdf|html?|json|csv|txt))\s*,\s*(p\.\s*\d+(?:\s*\(printed\s*\d+\))?)",
        lambda m: _clean_ref(m.group(1), m.group(2)),
        out,
    )
    return out


def _shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def _cell_margins(cell, top=70, bottom=70, left=100, right=100):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:tblHeader"))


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
            _cell_margins(cell)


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


def _style_table(table, size=8.5, zebra=False):
    for idx, row in enumerate(table.rows):
        is_hdr = idx == 0 and zebra
        if zebra and idx > 0 and idx % 2 == 0:
            for cell in row.cells:
                _shade(cell, "F8FAFC")
        for cell in row.cells:
            for par in cell.paragraphs:
                par.paragraph_format.space_before = Pt(1)
                par.paragraph_format.space_after = Pt(1)
                for r in par.runs:
                    color = RGBColor(0xFF, 0xFF, 0xFF) if is_hdr else BLACK
                    _set_font(r, size=size, color=color, bold=is_hdr or bool(r.font.bold))


def render_docx(res: dict, path: str) -> str:
    doc = Document()
    for sec in doc.sections:
        sec.page_width = Inches(8.27)       # A4 portrait
        sec.page_height = Inches(11.69)
        sec.top_margin = sec.bottom_margin = Inches(0.65)
        sec.left_margin = sec.right_margin = Inches(0.70)
        sec.different_first_page_header_footer = False
        ftr = sec.footer
        fp = ftr.paragraphs[0]
        fp.paragraph_format.tab_stops.add_tab_stop(Inches(_CONTENT_W), WD_TAB_ALIGNMENT.RIGHT)
        fp.paragraph_format.space_before = Pt(4)
        _p_rule_top(fp, "CBD5E1")
        _run(fp, "Draft for AU Investment Committee\tPage ", GREY, size=8.5)
        _add_field(fp, "PAGE")
        _run(fp, " of ", GREY, size=8.5)
        _add_field(fp, "NUMPAGES")

    for st_name in ("Normal", "List Bullet", "Title", "Heading 1", "Heading 2"):
        if st_name in doc.styles:
            st = doc.styles[st_name]
            st.font.name = _FONT
            st.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), _FONT)
    doc.styles["Normal"].font.size = Pt(9.5)

    short_map = _doc_short_map(res.get("store"))
    wf = res.get("workflow")
    prep = (wf.prepared_by if wf and wf.prepared_by else None) or "Pending maker sign-off"
    appr = (wf.approved_by if wf and wf.approved_by else None) or "Pending checker sign-off"

    banner = doc.add_paragraph()
    banner.alignment = WD_ALIGN_PARAGRAPH.CENTER
    banner.paragraph_format.space_before = Pt(0)
    banner.paragraph_format.space_after = Pt(8)
    _p_shade(banner, "FDEDEB", border_hex="E5B3AE")
    _run(banner, "MACHINE-GENERATED DRAFT — FOR AUTHORISED HUMAN REVIEW. NOT AN INVESTMENT DECISION.", RED, bold=True, size=9)

    issuer = next((f for s in res["sections"] for f in s.verified_facts if "issuer_name" in f), "")
    name = issuer.split("= ", 1)[1].split(" text", 1)[0] if "= " in issuer else "Issuer"
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(4)
    title_p.paragraph_format.space_after = Pt(2)
    _run(title_p, "AU SMALL FINANCE BANK · TREASURY · INVESTMENT COMMITTEE NOTE (DRAFT)", GREY, bold=True, size=8.5)

    h0 = doc.add_paragraph()
    h0.paragraph_format.space_before = Pt(0)
    h0.paragraph_format.space_after = Pt(6)
    _p_rule_bottom(h0, "0F1B2D", "12")
    _run(h0, name, NAVY, bold=True, size=18)

    # Cover metadata block (styled paragraphs so doc.tables[0] stays Compliance status)
    cov1 = doc.add_paragraph()
    cov1.paragraph_format.space_before = Pt(4)
    cov1.paragraph_format.space_after = Pt(2)
    cov1.paragraph_format.tab_stops.add_tab_stop(Inches(3.45), WD_TAB_ALIGNMENT.LEFT)
    _p_shade(cov1, "F8FAFC", left_hex="0F1B2D")
    _run(cov1, f"Template: {res['template']['label']}\tDate: {res['store'].as_of.date().isoformat()}", BLACK, bold=True, size=9)

    cov2 = doc.add_paragraph()
    cov2.paragraph_format.space_before = Pt(0)
    cov2.paragraph_format.space_after = Pt(2)
    cov2.paragraph_format.tab_stops.add_tab_stop(Inches(3.45), WD_TAB_ALIGNMENT.LEFT)
    _p_shade(cov2, "F8FAFC", left_hex="0F1B2D")
    _run(cov2, f"Policy: {res['policy']['policy_version']}\tPackage version: v{res['log'].version}", BLACK, size=9)

    cov3 = doc.add_paragraph()
    cov3.paragraph_format.space_before = Pt(0)
    cov3.paragraph_format.space_after = Pt(8)
    cov3.paragraph_format.tab_stops.add_tab_stop(Inches(3.45), WD_TAB_ALIGNMENT.LEFT)
    _p_shade(cov3, "F8FAFC", left_hex="0F1B2D")
    _run(cov3, f"Preparer (Maker): {prep}\tApprover (Checker): {appr}", GREY, size=9)

    leg = doc.add_paragraph()
    leg.paragraph_format.space_after = Pt(6)
    _run(leg, "Legend: ", bold=True, size=8.5)
    _run(leg, "[EXTRACTED] cited source fact   ", BLUE, size=8.5)
    _run(leg, "[COMPUTED] deterministic Python calculation   ", BLACK, size=8.5)
    _run(leg, "[AI NARRATIVE] drafted prose, requires review", PURPLE, italic=True, size=8.5)

    concl = doc.add_paragraph()
    concl.paragraph_format.space_after = Pt(4)
    _p_shade(concl, "FDEDEB" if res["conclusion"]["blocked"] else "E8F4EE",
             left_hex="B42318" if res["conclusion"]["blocked"] else "0F7A4F")
    _run(concl, res["conclusion"]["text"], RED if res["conclusion"]["blocked"] else NAVY, bold=True, size=9.5)
    for reason in res["conclusion"]["reasons"][:12]:
        bp = doc.add_paragraph(style="List Bullet")
        bp.paragraph_format.space_before = Pt(1)
        bp.paragraph_format.space_after = Pt(1)
        _run(bp, reason, BLACK, size=8.5)

    # Table of Contents block (paragraphs only so doc.tables[0] stays Compliance status)
    toc_h = doc.add_paragraph()
    toc_h.paragraph_format.space_before = Pt(8)
    toc_h.paragraph_format.space_after = Pt(2)
    _p_rule_bottom(toc_h, "CBD5E1", "4")
    _run(toc_h, "Contents", NAVY, bold=True, size=10.5)
    _TOC_TAGS = {
        "Executive summary": "OVERVIEW",
        "Company and industry profile": "ISSUER",
        "Issue details": "ISSUE & MARKET",
        "Financial analysis": "FINANCIALS",
        "Strengths": "HIGHLIGHTS",
        "Risks": "RISK & CASH FLOW",
        "Valuation": "MULTIPLES",
        "Anchor assessment": "ANCHOR DEMAND",
        "Compliance status": "POLICY RULES",
        "Recommendation fields (human decision only)": "IC DECISION",
    }
    toc_entries = [(f"{idx:02d}. {sec.section_name}", _TOC_TAGS.get(sec.section_name, ""))
                   for idx, sec in enumerate(res["sections"], 1)]
    toc_entries.append((f"{len(res['sections']) + 1:02d}. Open exceptions", "EXCEPTIONS"))
    toc_entries.append((f"{len(res['sections']) + 2:02d}. Decision (to be completed by authorised humans)", "SIGN-OFF"))
    for label, tag in toc_entries:
        tp = doc.add_paragraph()
        tp.paragraph_format.space_before = Pt(1)
        tp.paragraph_format.space_after = Pt(1)
        tp.paragraph_format.tab_stops.add_tab_stop(Inches(_CONTENT_W), WD_TAB_ALIGNMENT.RIGHT)
        _run(tp, f"{label}\t{tag}", GREY, size=8.5)

    comments = res.get("comments") or []
    for sec in res["sections"]:
        sh = doc.add_heading("", level=1)
        sh.paragraph_format.space_before = Pt(10)
        sh.paragraph_format.space_after = Pt(4)
        sh.paragraph_format.keep_with_next = True
        _p_rule_bottom(sh, "CBD5E1", "4")
        _run(sh, sec.section_name, NAVY, bold=True, size=12)
        for f in sec.verified_facts:
            fp = doc.add_paragraph(style="List Bullet")
            fp.paragraph_format.space_before = Pt(1)
            fp.paragraph_format.space_after = Pt(2)
            _run(fp, _short_cite(f, short_map), BLUE, size=9)
        for c in sec.calculated_facts:
            cp = doc.add_paragraph(style="List Bullet")
            cp.paragraph_format.space_before = Pt(1)
            cp.paragraph_format.space_after = Pt(2)
            _run(cp, _short_cite(c, short_map), BLACK, size=9)
        if sec.section_name == "Compliance status":
            t = doc.add_table(rows=1, cols=5)
            t.style = "Table Grid"
            for i, h in enumerate(["Rule", "Policy Clause", "Threshold", "Actual", "Status"]):
                t.rows[0].cells[i].text = h
                _shade(t.rows[0].cells[i], "0F1B2D")
            _repeat_header(t.rows[0])
            for tr in res["tests"]:
                row = t.add_row().cells
                is_syn = tr.is_synthetic or ("SYNTHETIC" in tr.system_note)
                is_pend = tr.clause_pending or str(tr.policy_clause).upper().startswith("PENDING")
                st_txt = tr.status.value + (" [SYNTHETIC INPUT]" if is_syn else "") + (" [PENDING CLAUSE]" if is_pend and not is_syn else "")
                for i, v in enumerate([tr.rule, tr.policy_clause, tr.threshold, tr.actual_value or "UNAVAILABLE", st_txt]):
                    row[i].text = v
            _widths(t, [1.72, 1.23, 1.38, 1.30, 1.22])
            _style_table(t, size=8.0, zebra=True)
            for row in t.rows:
                trPr = row._tr.get_or_add_trPr()
                trPr.append(OxmlElement("w:cantSplit"))
            for c in comments:
                if getattr(c.target_type, "value", str(c.target_type)) == "policy":
                    ts_utc = c.timestamp.strftime("%Y-%m-%d %H:%M UTC")
                    cp = doc.add_paragraph(style="List Bullet")
                    _run(cp, f"[REVIEWER COMMENT — {c.target_id}] {c.actor} ({c.role}, {ts_utc}): {c.text}", GREY, size=8.5)
        if sec.narrative:
            np_ = doc.add_paragraph()
            np_.paragraph_format.space_before = Pt(6)
            np_.paragraph_format.space_after = Pt(3)
            _run(np_, _short_cite(sec.narrative, short_map), PURPLE, italic=True, size=9.5)
        if sec.sources:
            sp = doc.add_paragraph()
            sp.paragraph_format.space_after = Pt(2)
            _run(sp, "Sources: " + "; ".join(_short_cite(s, short_map) for s in sec.sources), GREY, size=8)
        for c in comments:
            if getattr(c.target_type, "value", str(c.target_type)) == "section" and c.target_id == sec.section_name:
                ts_utc = c.timestamp.strftime("%Y-%m-%d %H:%M UTC")
                cp = doc.add_paragraph(style="List Bullet")
                _run(cp, f"[REVIEWER COMMENT] {c.actor} ({c.role}, {ts_utc}): {c.text}", GREY, size=8.5)
        rp = doc.add_paragraph()
        rp.paragraph_format.space_after = Pt(4)
        _run(rp, f"Reviewer status: {sec.reviewer_status}", GREY, size=8)

    if comments:
        ch = doc.add_heading("", level=1)
        ch.paragraph_format.space_before = Pt(10)
        ch.paragraph_format.keep_with_next = True
        _p_rule_bottom(ch, "CBD5E1", "4")
        _run(ch, "Reviewer comments", NAVY, bold=True, size=12)
        for c in comments:
            tt = getattr(c.target_type, "value", str(c.target_type)).upper()
            ts_utc = c.timestamp.strftime("%Y-%m-%d %H:%M UTC")
            cp = doc.add_paragraph(style="List Bullet")
            _run(cp, f"[{tt}: {c.target_id}] {c.text} — {c.actor} ({c.role}, {ts_utc})", BLACK, size=9)

    eh = doc.add_heading("", level=1)
    eh.paragraph_format.space_before = Pt(10)
    eh.paragraph_format.keep_with_next = True
    _p_rule_bottom(eh, "CBD5E1", "4")
    _run(eh, "Open exceptions", NAVY, bold=True, size=12)
    open_ex = [e for e in res["exceptions"] if not e.resolved]
    ep = doc.add_paragraph()
    _run(ep, f"{len(open_ex)} open of {len(res['exceptions'])} (full detail in the Exception Report).", BLACK, size=9)
    for e in open_ex[:25]:
        bp = doc.add_paragraph(style="List Bullet")
        bp.paragraph_format.space_before = Pt(1)
        bp.paragraph_format.space_after = Pt(1)
        _run(bp, f"{e.exception_id} [{e.severity}] {e.category.value}: {e.subject}", BLACK, size=8.5)

    dh = doc.add_heading("", level=1)
    dh.paragraph_format.space_before = Pt(10)
    dh.paragraph_format.keep_with_next = True
    _p_rule_bottom(dh, "CBD5E1", "4")
    _run(dh, "Decision (to be completed by authorised humans)", NAVY, bold=True, size=12)
    t = doc.add_table(rows=5, cols=2)
    t.style = "Table Grid"
    for i, lab in enumerate(["Decision (Invest / Do not invest / Defer)", "Amount and conditions", "Prepared by (maker)",
                             "Approved by (checker / IC)", "Date"]):
        t.rows[i].cells[0].text = lab
        t.rows[i].cells[1].text = ""
    if wf is not None:
        t.rows[2].cells[1].text = wf.prepared_by or ""
        t.rows[3].cells[1].text = wf.approved_by or ""
    _widths(t, [2.95, 3.90])
    _style_table(t, size=9, zebra=False)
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
