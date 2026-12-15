"""IC Note draft (.docx) renderer (Task 5). Facts, calculations and AI narrative are visually tagged and
coloured differently; every fact carries its citation; the decision block is left blank for humans."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from .note_writer import FIELD_LABELS, METRIC_LABELS, TEXT_UNITS, _d, period as _nw_period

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
            lbl = ("RHP" if "rhp" in fl else "DRHP" if ("drhp" in fl or "dap" in fl)
                   else "AP" if "abridged" in fl else "Anchor" if "anchor" in fl
                   else file_part.rsplit(".", 1)[0].replace("_", " ").strip())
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
    # Known full filenames in prose or Sources lists (may contain spaces or hyphens)
    for fn, lbl in sorted(short_map.items(), key=lambda kv: len(kv[0]), reverse=True):
        if fn in out:
            def _repl_fn(m, _lbl=lbl):
                rest = m.group(1)
                pm = re.search(r"p\.\s*\d+", rest)
                if pm:
                    return f"{_lbl} {pm.group(0).replace(' ', '')}"
                sec = re.sub(r"\s*\(printed \d+\)", "", rest).strip()
                return f"{_lbl}, {sec}" if sec else _lbl

            out = re.sub(
                re.escape(fn) + r"(?:\s*,\s*|\s+)(p\.\s*\d+(?:\s*\(printed\s*\d+\))?|[^;]+)",
                _repl_fn,
                out,
            )
            out = out.replace(fn, lbl)
    # Any remaining filename.ext, p.94 (printed 90) -> per RHP p.94
    out = re.sub(
        r"([A-Za-z0-9_.-]+\.(?:pdf|html?|json|csv|txt))\s*,\s*(p\.\s*\d+(?:\s*\(printed\s*\d+\))?)",
        lambda m: _clean_ref(m.group(1), m.group(2)),
        out,
    )
    return out


_EXTRA_LABELS = {
    "issuer_name": "Issuer name",
    "cin": "CIN",
    "incorporation_date": "Incorporation date",
    "registered_office": "Registered office",
    "promoters": "Promoters",
    "face_value": "Face value",
    "business_overview": "Business overview",
    "electro_optics_segment": "Product & segment focus",
    "thermal_imaging_export_market_share_pct": "Thermal imaging export market share",
    "systems_deployed_count": "Systems deployed",
    "countries_deployed_count": "Countries deployed",
    "rd_engineers_count": "R&D engineers",
    "credit_rating": "Credit rating",
    "rating_outlook": "Rating outlook",
    "objects_ofs_shares": "Objects: OFS shares",
    "offer_for_sale_shares": "Offer for sale shares",
    "fresh_issue_amount": "Fresh issue amount",
    "fresh_issue_size_disclosure": "Fresh issue size disclosure",
    "fresh_issue_vs_ofs_split": "Fresh issue vs OFS split",
    "stated_objects_of_issue": "Stated objects of issue",
    "book_running_lead_managers": "Book running lead managers",
    "qib_subscription": "QIB subscription",
    "nii_subscription": "NII subscription",
    "retail_subscription": "Retail subscription",
    "total_subscription": "Total subscription",
    "listing_price": "Listing price",
    "market_price_close": "Market closing price",
    "last_close": "Last closing price",
    "sub_total_chittorgarh": "Chittorgarh total subscription",
    "sub_total_mstock": "mStock total subscription",
    "post_issue_public_shareholding_pct": "Post-issue public shareholding",
    "cash_and_cash_equivalents": "Cash and cash equivalents",
    "risk_defence_procurement_cyclicality": "Risk: defence procurement cyclicality",
    "risk_deferred_order_west_asia": "Risk: deferred West Asia order",
    "risk_q1_fy27_loss_disclosure": "Risk: Q1 FY2027 loss disclosure",
    "risk_regulatory_export_controls": "Risk: regulatory & export controls",
    "risk_scomet_export_licences": "Risk: SCOMET export licences",
    "complaints_on_previous_drhp": "Complaints on previous DRHP",
    "anchor_shares_allotted": "Anchor shares allotted",
    "anchor_allocation_price": "Anchor allocation price",
    "anchor_total_amount_inr": "Anchor total amount",
    "anchor_dmf_shares": "Anchor domestic MF shares",
    "anchor_insurer_shares": "Anchor life insurer shares",
    "anchor_reconciliation": "Anchor book reconciliation",
    "anchor_share_of_offer_pct": "Anchor share of offer",
    "revenue_growth": "Revenue growth",
    "pat_growth": "PAT growth",
    "pat_margin_on_total_income": "PAT margin on total income",
    "price_to_book_at_issue": "Price to book at issue",
    "return_on_net_worth": "Return on net worth",
    "ronw_on_average_net_worth": "RoNW on average net worth",
    "market_maker": "Market maker",
}

_RULE_LABELS = {
    "R1_CREDIT_RATING": "R1 · Credit rating",
    "R2_POST_ISSUE_MCAP": "R2 · Post-issue market cap",
    "R3_PROFITABILITY_3Y": "R3 · Three-year profitability",
    "R4_FREE_FLOAT": "R4 · Post-issue free float",
    "R5_BANK_HOLDING": "R5 · Bank post-issue holding",
    "R6_CONCENTRATION": "R6 · Group / sector concentration",
    "R7_STOP_LOSS": "R7 · Stop-loss trigger",
    "L1_ISSUER_LIMIT": "L1 · Issuer allotment limit",
    "L2_ANNUAL_IPO_LIMIT": "L2 · Annual IPO allocation limit",
    "L3_CAPITAL_MARKET_EXPOSURE": "L3 · Capital market exposure",
}

_STATUS_WORDS = {
    "PASS": "Pass",
    "CONDITIONAL": "Conditional",
    "FAIL": "Fail",
    "MANUAL_REVIEW": "Manual review",
    "PENDING_REVIEW": "Pending review",
    "APPROVED": "Approved",
    "REJECTED": "Rejected",
}

_EXC_CAT_WORDS = {
    "MISSING_FIELD": "Missing field",
    "CONFLICTING_VALUE": "Conflicting value",
    "STALE_MARKET_DATA": "Stale market data",
    "UNSUPPORTED_CALCULATION": "Unsupported calculation",
    "NEGATIVE_DENOMINATOR": "Negative denominator",
    "DIVISION_BY_ZERO": "Division by zero",
    "UNRESOLVED_CONFLICT": "Unresolved conflict",
}

_UPPER_TOKENS = {
    "cin": "CIN", "qib": "QIB", "nii": "NII", "drhp": "DRHP", "rhp": "RHP",
    "scomet": "SCOMET", "ebitda": "EBITDA", "eps": "EPS", "nav": "NAV",
    "ipo": "IPO", "ofs": "OFS", "pat": "PAT", "pe": "P/E", "pb": "P/B",
    "ps": "P/S", "ev": "EV", "dmf": "DMF", "rd": "R&D", "ronw": "RoNW",
}


def _cap_first(s: str) -> str:
    return (s[0].upper() + s[1:]) if s else s


def _humanise_tokens(raw: str) -> str:
    words = []
    for w in raw.strip("_").split("_"):
        if not w:
            continue
        low = w.lower()
        if low in _UPPER_TOKENS:
            words.append(_UPPER_TOKENS[low])
        elif re.fullmatch(r"(?:[hq]\d)?fy\d{2,4}", low):
            words.append(_nw_period(w.upper()))
        elif low in {"pct", "inr", "mn", "lim"}:
            continue
        else:
            words.append(w)
    return _cap_first(" ".join(words)) if words else raw


def _pretty_id(raw_id: str) -> str:
    if raw_id in _RULE_LABELS:
        return _RULE_LABELS[raw_id]
    if raw_id in _EXTRA_LABELS:
        return _EXTRA_LABELS[raw_id]
    if raw_id in FIELD_LABELS:
        return _cap_first(FIELD_LABELS[raw_id])
    # Resolve trailing period suffix first so more specific labels win over shorter prefixes
    # (e.g. pat_margin_on_total_income_FY2026 before pat_margin).
    m_per = re.search(r"_((?:[HQ]\d)?FY\d{4}|latest)(?:_(diluted|basic))?$", raw_id, re.I)
    if m_per:
        base_id = raw_id[:m_per.start()]
        per_txt = _nw_period(m_per.group(1).upper())
        mod_txt = f" ({m_per.group(2).lower()})" if m_per.group(2) else ""
        base = _EXTRA_LABELS.get(base_id) or (
            _cap_first(FIELD_LABELS[base_id]) if base_id in FIELD_LABELS else None
        )
        if not base:
            for prefix, label in METRIC_LABELS:
                if base_id == prefix:
                    base = _cap_first(label)
                    break
        return f"{base or _humanise_tokens(base_id)} {per_txt}{mod_txt}"
    for prefix, label in METRIC_LABELS:
        if raw_id == prefix or raw_id.startswith(prefix + "_"):
            rem = raw_id[len(prefix):].strip("_")
            base = _cap_first(label)
            if not rem or rem.lower() in {"x", "inr_mn", "inr"}:
                return base
            parts = []
            for tok in rem.split("_"):
                if re.fullmatch(r"(?:[HQ]\d)?FY\d{4}", tok, re.I):
                    parts.append(_nw_period(tok.upper()))
                elif tok.lower() in {"diluted", "basic", "latest"}:
                    parts.append(tok.lower())
                else:
                    parts.append(tok)
            return f"{base} ({', '.join(parts)})"
    for kind, label in (("peer_snapshot_price_", "Peer snapshot price"), ("peer_snapshot_pe_", "Peer snapshot P/E")):
        if raw_id.startswith(kind):
            co = " ".join(w.upper() if len(w) <= 2 else w.capitalize() for w in raw_id[len(kind):].split("_") if w)
            co = re.sub(r"\bLim$", "Limited", co)
            return f"{label} ({co})"
    return _humanise_tokens(raw_id)


def _fmt_currency_text(text: str) -> str:
    if not text:
        return text
    out = re.sub(r"(-?)\bRs\.?\s*([0-9][0-9,]*(?:\.[0-9]+)?)", r"\1₹\2", text)
    out = out.replace("INR_mn", "₹ mn")
    return out


def _fmt_period_parens(p: str) -> str:
    p = (p or "").strip()
    if p.lower() in ("", "n/a", "na"):
        return ""
    pp = _nw_period(p)
    if pp == "offer":
        pp = "Offer"
    elif pp == "issue close":
        pp = "Issue close"
    return f" ({pp})"


def _fmt_value_unit(val_str: str, unit_str: str) -> str:
    val_str = (val_str or "").strip()
    unit_str = (unit_str or "").strip()
    if unit_str in TEXT_UNITS:
        return _fmt_currency_text(val_str)
    d: Decimal | None = _d(val_str)
    if d is None:
        return _fmt_currency_text(f"{val_str} {unit_str}".strip())
    sign = "-" if d < 0 else ""
    ad = abs(d)
    places = len(val_str.split(".")[1]) if "." in val_str else None
    if unit_str == "INR_mn":
        num_s = f"{ad:,.{places if places is not None else 2}f}"
        return f"{sign}₹{num_s} mn"
    if unit_str == "INR":
        p = places if places is not None else (0 if ad == ad.to_integral() else 2)
        return f"{sign}₹{ad:,.{p}f}"
    if unit_str == "1=pass":
        return "Pass (rows and totals reconcile)" if d == 1 else f"{d} (check)"
    p = places if places is not None else 0
    num_s = f"{int(d):,}" if (d == d.to_integral() and places is None) else f"{d:,.{p}f}"
    if unit_str == "%":
        return f"{num_s}%"
    if unit_str == "x":
        return f"{num_s}x"
    return f"{num_s} {unit_str}"


def _clean_inline_ids(text: str) -> str:
    text = _fmt_currency_text(text)
    for rid, lbl in _RULE_LABELS.items():
        text = text.replace(rid, lbl)
    for code, word in _EXC_CAT_WORDS.items():
        text = text.replace(code, word.lower())
    text = re.sub(
        r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b",
        lambda m: _pretty_id(m.group(0)),
        text,
        flags=re.I,
    )
    return text


def _format_narrative(text: str, short_map: dict[str, str], is_offline: bool) -> str:
    out = _clean_inline_ids(_short_cite(text, short_map))
    out = out.replace("[AI NARRATIVE] (offline template)", "[TEMPLATE DRAFT]")
    return out.replace("[AI NARRATIVE]", "[TEMPLATE DRAFT]" if is_offline else "[AI DRAFT]")


def _format_fact_line(line: str, short_map: dict[str, str]) -> str:
    out = _short_cite(line, short_map)
    m = re.match(r"^\[EXTRACTED\]\s+([a-z0-9_]+)\s+\(([^)]*)\)\s*=\s*(.*)$", out)
    if m:
        fid, per, rest = m.group(1), m.group(2), m.group(3).strip()
        cite = ""
        mc = re.search(r"\s+(\[[^\]]+\])$", rest)
        if mc:
            cite = " " + mc.group(1)
            rest = rest[:mc.start()].strip()
        parts = rest.rsplit(" ", 1)
        val_txt = _fmt_value_unit(parts[0], parts[1]) if len(parts) == 2 else _fmt_currency_text(rest)
        return f"[EXTRACTED] {_pretty_id(fid)}{_fmt_period_parens(per)} = {val_txt}{cite}"
    m = re.match(r"^\[EXTRACTED\]\s+([a-z0-9_]+)\s+\(([^)]*)\):\s*(.*)$", out)
    if m:
        fid, per, rest = m.group(1), m.group(2), m.group(3).strip()
        if rest == "UNRESOLVED CONFLICT - see exception report":
            rest = "UNAVAILABLE (unresolved conflict — see exception report)"
        return f"[EXTRACTED] {_pretty_id(fid)}{_fmt_period_parens(per)}: {rest}"
    m = re.match(r"^\[COMPUTED\]\s+([A-Za-z0-9_]+)\s*=\s*(.+?)\s+\((.*)\)\s*$", out)
    if m:
        mid, val_part, formula = m.group(1), m.group(2).strip(), m.group(3).strip()
        vp = val_part.split(" ", 1)
        val_txt = _fmt_value_unit(vp[0], vp[1]) if len(vp) == 2 else _fmt_currency_text(val_part)
        return f"[COMPUTED] {_pretty_id(mid)} = {val_txt} ({_clean_inline_ids(formula)})"
    m = re.match(r"^\[COMPUTED\]\s+([A-Za-z0-9_]+):\s*(.*)$", out)
    if m:
        mid, rest = m.group(1), m.group(2).strip()
        return f"[COMPUTED] {_pretty_id(mid)}: {_clean_inline_ids(rest)}"
    m = re.match(r"^([RL]\d+_[A-Z0-9_]+):\s+([A-Z_]+)\s+\((.*)\)\s*$", out)
    if m:
        rid, st, act = m.group(1), m.group(2), m.group(3).strip()
        st_w = _STATUS_WORDS.get(st, st)
        if act.lower() in ("n/a", "na", ""):
            return f"{_pretty_id(rid)}: {st_w}"
        return f"{_pretty_id(rid)}: {st_w} ({_fmt_currency_text(act)})"
    return _clean_inline_ids(out)


def _format_reason(reason: str) -> str:
    m = re.match(r"^([RL]\d+_[A-Z0-9_]+):\s+([A-Z_]+)(.*)$", reason.strip())
    if m:
        rid, st, tail = m.group(1), m.group(2), m.group(3)
        return f"{_pretty_id(rid)}: {_STATUS_WORDS.get(st, st)}{_clean_inline_ids(tail)}"
    return _clean_inline_ids(reason)


def _format_exception_subject(subj: str) -> str:
    # Handle snapshot subjects: SNAP-TONBO-SUB:qib_subscription:issue close:rule:ea4b9564
    if subj.startswith("SNAP-") and ":" in subj:
        parts = subj.split(":")
        fld = parts[1] if len(parts) > 1 else subj
        per = parts[2] if len(parts) > 2 else ""
        return f"{_pretty_id(fld)}{_fmt_period_parens(per)}"
    # Handle "<field_id> <period>" subjects like "restated_profit FY2026"
    m = re.match(r"^([a-z0-9_]+)\s+(.+)$", subj.strip())
    if m:
        return f"{_pretty_id(m.group(1))}{_fmt_period_parens(m.group(2))}"
    return _pretty_id(subj)


def _format_exception_line(e) -> str:
    cat = _EXC_CAT_WORDS.get(e.category.value, e.category.value.replace("_", " ").title())
    sev = _cap_first(str(e.severity).lower())
    return f"{e.exception_id} [{sev}] {cat}: {_format_exception_subject(e.subject)}"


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

    prov = (os.environ.get("VERIDEAL_LLM_PROVIDER", "offline_stub") or "offline_stub").strip().lower()
    is_offline = prov == "offline_stub"
    leg = doc.add_paragraph()
    leg.paragraph_format.space_after = Pt(6)
    _run(leg, "Legend: ", bold=True, size=8.5)
    _run(leg, "[EXTRACTED] cited source fact   ", BLUE, size=8.5)
    _run(leg, "[COMPUTED] deterministic Python calculation   ", BLACK, size=8.5)
    _run(
        leg,
        "[TEMPLATE DRAFT] deterministic template prose, requires review"
        if is_offline else "[AI DRAFT] model-drafted prose, requires review",
        PURPLE, italic=True, size=8.5,
    )

    concl = doc.add_paragraph()
    concl.paragraph_format.space_after = Pt(4)
    _p_shade(concl, "FDEDEB" if res["conclusion"]["blocked"] else "E8F4EE",
             left_hex="B42318" if res["conclusion"]["blocked"] else "0F7A4F")
    _run(concl, res["conclusion"]["text"], RED if res["conclusion"]["blocked"] else NAVY, bold=True, size=9.5)
    for reason in res["conclusion"]["reasons"][:12]:
        bp = doc.add_paragraph(style="List Bullet")
        bp.paragraph_format.space_before = Pt(1)
        bp.paragraph_format.space_after = Pt(1)
        _run(bp, _format_reason(reason), BLACK, size=8.5)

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
            _run(fp, _format_fact_line(f, short_map), BLUE, size=9)
        for c in sec.calculated_facts:
            cp = doc.add_paragraph(style="List Bullet")
            cp.paragraph_format.space_before = Pt(1)
            cp.paragraph_format.space_after = Pt(2)
            _run(cp, _format_fact_line(c, short_map), BLACK, size=9)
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
                base_st = _STATUS_WORDS.get(tr.status.value, tr.status.value)
                st_txt = base_st + (" [SYNTHETIC INPUT]" if is_syn else "") + (" [PENDING CLAUSE]" if is_pend and not is_syn else "")
                rule_txt = _pretty_id(tr.rule)
                clause_txt = re.sub(r"^PENDING:\s*", "Pending: ", str(tr.policy_clause))
                thresh_txt = _fmt_currency_text(str(tr.threshold))
                actual_txt = _fmt_currency_text(tr.actual_value) if tr.actual_value else "UNAVAILABLE"
                for i, v in enumerate([rule_txt, clause_txt, thresh_txt, actual_txt, st_txt]):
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
                    _run(cp, f"[REVIEWER COMMENT — {_pretty_id(c.target_id)}] {c.actor} ({c.role}, {ts_utc}): {c.text}", GREY, size=8.5)
        if sec.narrative:
            np_ = doc.add_paragraph()
            np_.paragraph_format.space_before = Pt(6)
            np_.paragraph_format.space_after = Pt(3)
            _run(np_, _format_narrative(sec.narrative, short_map, is_offline), PURPLE, italic=True, size=9.5)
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
        _run(rp, f"Reviewer status: {_STATUS_WORDS.get(sec.reviewer_status, sec.reviewer_status)}", GREY, size=8)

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
        _run(bp, _format_exception_line(e), BLACK, size=8.5)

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
