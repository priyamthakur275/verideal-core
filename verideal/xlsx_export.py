"""IPO Working (.xlsx) with LIVE Excel formulas (Task 5). Extracted facts are blue inputs; every
calculation is an Excel formula over those cells, reconciled against the Decimal engine."""
from __future__ import annotations

from decimal import Decimal

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

F = "Arial"
BLUE = Font(name=F, color="0000FF")
BLACK = Font(name=F)
GREEN = Font(name=F, color="008000")
BOLD = Font(name=F, bold=True)
HEAD = Font(name=F, bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="0F1B2D")
SYN_FILL = PatternFill("solid", fgColor="FFF2CC")

from . import au_package as pkg
from .calc import SPEC_BY_METRIC
from .models import AU_DOMAINS, DOMAIN_LABELS


def _header(ws, cols, widths):
    for i, (c, w) in enumerate(zip(cols, widths), 1):
        cell = ws.cell(row=1, column=i, value=c)
        cell.font, cell.fill = HEAD, HEAD_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[1].height = 28
    ws.freeze_panes = "A2"


def _num_format(unit: str) -> str:
    if unit == "INR_mn":
        return '"₹"#,##0.00" mn";("₹"#,##0.00" mn");"-";@'
    if unit == "INR":
        return '"₹"#,##0.00;("₹"#,##0.00);"-";@'
    if unit == "x":
        return '0.00"x";(0.00"x");"-";@'
    if unit == "%":
        return '0.00"%";(0.00"%");"-";@'
    return "#,##0.00##"


def _num(v):
    return float(v) if isinstance(v, Decimal) else v


def build(res: dict, path: str) -> dict:
    store, metrics = res["store"], res["metrics"]
    b = res.get("badges") or pkg.badges(res["policy"], res.get("scenario"))
    wb = Workbook()

    # README
    ws = wb.active
    ws.title = "README"
    syn_leg = "yellow fill = SYNTHETIC demo input; " if b["synthetic_inputs"] else ""
    vb = res.get("valuation_basis") or {}
    vb_line = (
        f"Valuation basis: {vb.get('valuation_price_basis', 'unavailable')} — {vb.get('normalization_note', '')}"
        if vb else "Valuation basis: see Calculations sheet."
    )
    lines = [
        ("FolioProof - IPO Working (machine draft)", BOLD),
        ("Template: " + res["template"]["label"] + "    As-of: " + store.as_of.isoformat() + "    Version: " + str(res["log"].version), BLACK),
        (vb_line, BLACK),
        ("Legend: blue = [EXTRACTED] source fact (input); black = [COMPUTED] live Excel formula; green = cross-sheet link; "
         + syn_leg + "[AI NARRATIVE] appears only in the IC note.", BLACK),
        ("Every fact carries source file, page/section, tier, confidence and validation status (sheet Extracted).", BLACK),
        ("Unavailable inputs show UNAVAILABLE without breaking other formulas.", BLACK),
        ("Policy: " + res["policy"]["policy_version"] + " - " + res["policy"]["policy_source"], BLACK),
        ("Conclusion: " + res["conclusion"]["text"] + ". " + res["conclusion"]["note"], BOLD),
        ("Human review and approval are required. This workbook is decision support, not an investment decision.", BOLD),
    ]
    for i, (t, f) in enumerate(lines, 1):
        c = ws.cell(row=i, column=1, value=t)
        c.font = f
    ws.column_dimensions["A"].width = 140

    # 8-domain coverage summary on README
    all_recs = store.all_effective()
    r0 = len(lines) + 2
    for j, (hdr, w) in enumerate(zip(["AU Domain", "Label", "Extracted Records", "Evidence panel crops"], [18, 30, 20, 22]), 1):
        c = ws.cell(row=r0, column=j, value=hdr)
        c.font, c.fill = HEAD, HEAD_FILL
        ws.column_dimensions[get_column_letter(j)].width = max(ws.column_dimensions[get_column_letter(j)].width or 0, w)
    for k, dom in enumerate(AU_DOMAINS, r0 + 1):
        d_recs = [r for r in all_recs if r.domain == dom]
        b_cnt = sum(1 for r in d_recs if r.bbox and len(r.bbox) == 4)
        ws.cell(row=k, column=1, value=dom).font = BLACK
        ws.cell(row=k, column=2, value=DOMAIN_LABELS[dom]).font = BLACK
        ws.cell(row=k, column=3, value=len(d_recs)).font = BLACK
        ws.cell(row=k, column=4, value=b_cnt).font = BLACK

    # Sources & SHA-256 checksums on README cover sheet
    rs0 = r0 + len(AU_DOMAINS) + 2
    for j, (hdr, w) in enumerate(zip(["Document ID", "File name", "Type", "Tier", "Checksum (SHA-256)"], [24, 42, 36, 8, 66]), 1):
        c = ws.cell(row=rs0, column=j, value=hdr)
        c.font, c.fill = HEAD, HEAD_FILL
        ws.column_dimensions[get_column_letter(j)].width = max(ws.column_dimensions[get_column_letter(j)].width or 0, w)
    for k, d in enumerate(store.documents.values(), rs0 + 1):
        ws.cell(row=k, column=1, value=d.document_id).font = BLACK
        ws.cell(row=k, column=2, value=d.file_name).font = BLACK
        ws.cell(row=k, column=3, value=d.type).font = BLACK
        ws.cell(row=k, column=4, value=int(d.source_tier)).font = BLACK
        ws.cell(row=k, column=5, value=d.checksum).font = BLACK
    ws.freeze_panes = "A2"

    # Extracted
    ex = wb.create_sheet("Extracted")
    cols = ["Record ID", "Field", "Domain", "Value", "Unit", "Period", "Source file", "Page / section", "Tier",
            "Confidence", "Validation status", "Tag", "Retrieved at", "Note", "Hierarchy use",
            "Data as of", "Evidence panel crops"]
    _header(ex, cols, [22, 30, 11, 20, 10, 12, 40, 32, 6, 11, 16, 13, 26, 50, 22, 26, 24])
    def _use(r):
        sel, st = store.resolve(r.field_name, r.period)
        if st == "CONFLICT":
            return "CONFLICT - not used"
        return ("USED (reviewer-selected)" if st == "SELECTED" else "USED") if sel and sel.record_id == r.record_id else "-"

    domain_rank = {d: idx for idx, d in enumerate(AU_DOMAINS)}
    sorted_recs = sorted(all_recs, key=lambda r: (domain_rank.get(r.domain, 99), r.field_name, r.period, int(r.source_tier), r.record_id))
    row_of = {}
    for i, r in enumerate(sorted_recs, 2):
        row_of[r.record_id] = i
        bbox_str = "[" + ", ".join(f"{x:.2f}" for x in r.bbox) + "]" if r.bbox and len(r.bbox) == 4 else ""
        vals = [r.record_id, r.field_name, r.domain, _num(r.value), r.unit, r.period, r.source_file, r.page_or_section,
                int(r.source_tier), float(r.confidence), r.validation_status.value, "[EXTRACTED]",
                r.retrieved_at.isoformat() if r.retrieved_at else "", r.note, _use(r),
                r.data_as_of.isoformat() if r.data_as_of else "", bbox_str]
        for j, v in enumerate(vals, 1):
            c = ex.cell(row=i, column=j, value=v)
            c.font = BLUE if j == 4 else BLACK
        if isinstance(r.value, Decimal):
            ex.cell(row=i, column=4).number_format = _num_format(r.unit)

    def ref(rid):
        return f"Extracted!$D${row_of[rid]}" if rid in row_of else None

    # Calculations
    ca = wb.create_sheet("Calculations")
    cols = ["Metric", "Result (live formula)", "Unit", "Period", "Formula (plain)", "Inputs (record IDs)", "Exception status",
            "Decimal engine result", "Reconciliation", "Tag"]
    _header(ca, cols, [36, 20, 10, 12, 60, 40, 22, 22, 15, 12])
    for i, m in enumerate(metrics, 2):
        ins = list(m.inputs.values())
        rids = [v["record_id"] if isinstance(v, dict) else f"{k} ({v})" for k, v in m.inputs.items()]
        refs = [ref(v["record_id"]) if isinstance(v, dict) else None for v in ins]
        spec = SPEC_BY_METRIC.get(m.metric)
        if m.metric == "peer_median_pe_FY2026" and refs and all(refs):
            formula = f'=IF($H{i}="UNAVAILABLE","UNAVAILABLE",IFERROR(MEDIAN({",".join(refs)}),"UNAVAILABLE"))'
        elif spec and refs and all(refs):
            expr = spec.excel.format(*refs)
            guard = ",".join(f"ISNUMBER({x})" for x in refs)
            # where the Decimal engine refused to compute (column H, e.g. inputs on different bases or units), the live
            # formula is gated too; the arithmetic itself stays independent of the engine
            formula = f'=IF($H{i}="UNAVAILABLE","UNAVAILABLE",IFERROR(IF(AND({guard}),{expr},"UNAVAILABLE"),"UNAVAILABLE"))'
        else:
            formula = '="UNAVAILABLE"'
        row = [m.metric, formula, m.unit, m.period, m.formula, ", ".join(rids), m.exception_status.value,
               _num(m.result) if m.result is not None else "UNAVAILABLE", None, "[COMPUTED]"]
        for j, v in enumerate(row, 1):
            c = ca.cell(row=i, column=j, value=v)
            c.font = GREEN if j == 2 else BLACK
        ca.cell(row=i, column=2).number_format = _num_format(m.unit) if m.unit in ("INR_mn", "INR", "x", "%") else "#,##0.0000"
        ca.cell(row=i, column=8).number_format = _num_format(m.unit) if m.unit in ("INR_mn", "INR", "x", "%") else "#,##0.0000"
        ca.cell(row=i, column=9, value=f'=IF(AND(ISNUMBER(B{i}),ISNUMBER(H{i})),IF(ABS(B{i}-H{i})<=0.000001*MAX(1,ABS(H{i})),"MATCH","MISMATCH"),IF(B{i}=H{i},"MATCH","MISMATCH"))').font = BLACK
    ca.cell(row=1, column=8).comment = Comment("Hard-coded copy of the Python Decimal engine result, kept only to reconcile the live formula in column B.", "FolioProof")

    # Anchor Book: every allocation row from the real Anchor Intimation Letter, with live reconciliation formulas
    anc = res.get("anchor")
    if anc and anc.get("allocations"):
        ab = wb.create_sheet("Anchor Book")
        _header(ab, ["S.No", "Anchor investor (as printed)", "Shares allotted", "% of anchor (letter)", "Price (Rs)",
                     "Amount (Rs, letter)", "Shares x price (live)", "Row check", "Letter page"], [6, 58, 15, 14, 10, 18, 20, 11, 11])
        rows = anc["allocations"]
        last = len(rows) + 1
        for i, a in enumerate(rows, 2):
            vals = [a.sno, a.name, int(a.shares), float(a.pct) / 100, float(a.price), float(a.amount), f"=C{i}*E{i}",
                    f'=IF(ABS(G{i}-F{i})<0.005,"MATCH","MISMATCH")', f"p.{a.pdf_page}"]
            for j, v in enumerate(vals, 1):
                c = ab.cell(row=i, column=j, value=v)
                c.font = BLUE if j in (3, 4, 5, 6) else BLACK
            ab.cell(row=i, column=3).number_format = "#,##0"
            ab.cell(row=i, column=4).number_format = "0.00%"
            ab.cell(row=i, column=6).number_format = ab.cell(row=i, column=7).number_format = "#,##0.00"
        am = {m.metric: m for m in res.get("anchor_metrics", [])}
        r0 = last + 2
        summary = [
            ("Allocations (rows)", f"=COUNT(C2:C{last})", "anchor_allocations_count", "0"),
            ("Total shares (sum of rows)", f"=SUM(C2:C{last})", "anchor_shares_sum_of_rows", "#,##0"),
            ("Stated total shares (letter)", int(anc["total_shares"]), None, "#,##0"),
            ("Total amount Rs (sum of rows)", f"=SUM(F2:F{last})", None, "#,##0.00"),
            ("Stated total amount Rs (letter)", float(anc["total_amount"]), None, "#,##0.00"),
            ("Totals reconcile", f'=IF(AND(B{r0+1}=B{r0+2},ABS(B{r0+3}-B{r0+4})<0.005,COUNTIF(H2:H{last},"MATCH")=B{r0}),"PASS","FAIL")', None, "@"),
            ("Top-5 allocation share", f"=SUMPRODUCT(LARGE(C2:C{last},{{1,2,3,4,5}}))/B{r0+1}", "anchor_top5_allocation_pct", "0.00%"),
            ("Largest single allocation share", f"=MAX(C2:C{last})/B{r0+1}", "anchor_largest_allocation_pct", "0.00%"),
            ("Domestic MF shares (letter)", int(anc.get("dmf_shares", 0)), None, "#,##0"),
            ("Domestic MF share", f"=B{r0+8}/B{r0+1}", "anchor_dmf_share_pct", "0.00%"),
            ("Life insurer shares (letter)", int(anc.get("ins_shares", 0)), None, "#,##0"),
            ("Life insurer share", f"=B{r0+10}/B{r0+1}", "anchor_insurer_share_pct", "0.00%"),
            ("FPIs, AIFs and others share", f"=1-B{r0+9}-B{r0+11}", "anchor_other_investor_share_pct", "0.00%"),
        ]
        ab.cell(row=r0 - 1, column=1, value="Summary").font = BOLD
        ab.cell(row=r0 - 1, column=3, value="Decimal engine").font = BOLD
        ab.cell(row=r0 - 1, column=4, value="Reconciliation").font = BOLD
        for k, (label, v, metric, fmt_) in enumerate(summary):
            r = r0 + k
            ab.cell(row=r, column=1, value=label).font = BOLD
            c = ab.cell(row=r, column=2, value=v)
            c.font = BLUE if not str(v).startswith("=") else BLACK
            c.number_format = fmt_
            if metric and metric in am:
                eng = float(am[metric].result) / (100 if fmt_ == "0.00%" else 1)
                e = ab.cell(row=r, column=3, value=eng)
                e.number_format = fmt_ if fmt_ != "0.00%" else "0.0000%"
                ab.cell(row=r, column=4, value=f'=IF(ABS(B{r}-C{r})<=0.000001*MAX(1,ABS(C{r})),"MATCH","MISMATCH")').font = BLACK
        anc_doc = next((d for d in store.documents.values() if "anchor" in (d.type or "").lower()), None)
        anc_date = f" dated {anc_doc.version_or_date}" if anc_doc and anc_doc.version_or_date else ""
        ab.cell(row=r0 + len(summary) + 1, column=1, value=(
            f"Source: Anchor Investor Intimation Letter to BSE/NSE{anc_date} (tier 3, public). Blue = values as "
            "printed in the letter; black = live formulas. Column C repeats the Python Decimal engine result for reconciliation."))

    # Limits (live formulas; yellow fill only when synthetic inputs are active)
    li = wb.create_sheet("Limits")
    _header(li, ["Limit", "Limit (₹ mn)", "Utilised (₹ mn)", "Proposed (₹ mn)", "After investment (₹ mn)",
                 "Utilisation", "Headroom (₹ mn)", "Source"], [34, 18, 18, 18, 22, 13, 20, 62])
    sc = res["scenario"]
    if sc:
        e = sc["exposures"]
        rows = [("Issuer limit", e["issuer"]["limit_inr_mn"], e["issuer"]["utilised_inr_mn"]),
                ("Annual IPO limit", e["annual_ipo"]["limit_inr_mn"], e["annual_ipo"]["utilised_inr_mn"]),
                ("Capital market exposure (CME)", e["cme"]["limit_inr_mn"], e["cme"]["utilised_inr_mn"]),
                ("Industry/group concentration (₹50 cr)", "500", e["industry_group_existing_inr_mn"])]
        prop_v = float(sc["proposed_investment_inr_mn"]) if sc.get("proposed_investment_inr_mn") not in (None, "") else "UNAVAILABLE"
        li["A7"], li["B7"] = "Proposed investment (₹ mn)", prop_v
        is_syn = b["synthetic_inputs"]
        real = b["exposure_real"] or not is_syn
        fill = SYN_FILL if is_syn else PatternFill(fill_type=None)
        li["B7"].font, li["B7"].fill = BLUE, fill
        li["B7"].number_format = _num_format("INR_mn")
        li["A7"].font = BOLD
        for i, (name, lim, used) in enumerate(rows, 2):
            li.cell(row=i, column=1, value=name).font = BLACK
            for col, v in ((2, float(lim) if lim not in (None, "") else "UNAVAILABLE"),
                           (3, float(used) if used not in (None, "") else "UNAVAILABLE")):
                c = li.cell(row=i, column=col, value=v)
                c.font, c.fill = BLUE, fill
                c.number_format = _num_format("INR_mn")
            li.cell(row=i, column=4, value="=$B$7").font = BLACK
            li.cell(row=i, column=4).number_format = _num_format("INR_mn")
            li.cell(row=i, column=5, value=f'=IF(AND(ISNUMBER(C{i}),ISNUMBER(D{i})),C{i}+D{i},"UNAVAILABLE")').font = BLACK
            li.cell(row=i, column=5).number_format = _num_format("INR_mn")
            li.cell(row=i, column=6, value=f'=IF(AND(ISNUMBER(B{i}),ISNUMBER(E{i}),B{i}>0),E{i}/B{i},"UNAVAILABLE")').number_format = "0.0%"
            li.cell(row=i, column=7, value=f'=IF(AND(ISNUMBER(B{i}),ISNUMBER(E{i})),B{i}-E{i},"UNAVAILABLE")').number_format = _num_format("INR_mn")
            src = (f"AU CME book ({sc.get('source_document') or sc['label']}) as on {sc['cme_summary_as_on']}" if b["exposure_real"] else
                   f"AU exposure file {sc['label']} as on {sc['cme_summary_as_on']}" if real else
                   "Threshold: Theme 2 problem statement; existing exposure SYNTHETIC" if "concentration" in name
                   else f"SYNTHETIC ({sc['label']}); CME summary as on {sc['cme_summary_as_on']} pending")
            li.cell(row=i, column=8, value=src).font = BLACK
        li["A9"] = ("Blue inputs come from AU's verified 30-Sep-2026 CME book; reviewer must verify against the source."
                    if b["exposure_real"] else
                    "Blue inputs come from AU's exposure file; reviewer must verify them against the CME book."
                    if real else
                    "Yellow cells are SYNTHETIC demo inputs, not AU Bank data. Replace with the CME summary and policy limits.")
        li["A9"].font = BOLD

    # Policy tests
    pt = wb.create_sheet("Policy Tests")
    _header(pt, ["Rule", "Policy clause", "Threshold", "Actual value", "Status", "System note", "Reviewer note"],
            [28, 34, 44, 40, 16, 80, 30])
    for i, t in enumerate(res["tests"], 2):
        is_syn_t = t.is_synthetic or ("SYNTHETIC" in t.system_note)
        is_pend_t = t.clause_pending or str(t.policy_clause).upper().startswith("PENDING")
        status_txt = t.status.value + (" [SYNTHETIC INPUT]" if is_syn_t else "") + (" [PENDING CLAUSE]" if is_pend_t and not is_syn_t else "")
        for j, v in enumerate([t.rule, t.policy_clause, t.threshold, t.actual_value or "UNAVAILABLE", status_txt,
                               t.system_note, t.reviewer_note], 1):
            pt.cell(row=i, column=j, value=v).font = BOLD if j == 5 else BLACK
    n = len(res["tests"]) + 3
    pt.cell(row=n, column=1, value="Conclusion").font = BOLD
    pt.cell(row=n, column=2, value=res["conclusion"]["text"]).font = BOLD
    for k, reason in enumerate(res["conclusion"]["reasons"], n + 1):
        pt.cell(row=k, column=2, value=reason).font = BLACK

    # Exceptions
    xs = wb.create_sheet("Exceptions")
    _header(xs, ["ID", "Category", "Severity", "Subject", "Message", "Evidence", "Required action", "Selected value",
                 "Rationale", "Resolved by"], [9, 24, 12, 30, 80, 80, 50, 16, 30, 14])
    for i, e in enumerate(res["exceptions"], 2):
        for j, v in enumerate([e.exception_id, e.category.value, e.severity, e.subject, e.message, " | ".join(e.evidence),
                               e.required_action, e.selected_value, e.rationale, e.resolved_by], 1):
            xs.cell(row=i, column=j, value=v).font = BLACK

    # Sources
    so = wb.create_sheet("Sources")
    _header(so, ["Document ID", "File name", "Type", "Version/date", "Source owner", "Confidentiality", "Checksum (SHA-256)",
                 "Ingested at", "Tier"], [22, 42, 44, 18, 18, 15, 66, 28, 6])
    for i, d in enumerate(store.documents.values(), 2):
        for j, v in enumerate([d.document_id, d.file_name, d.type, d.version_or_date, d.source_owner, d.confidentiality.value,
                               d.checksum, d.ingestion_timestamp.isoformat(), int(d.source_tier)], 1):
            so.cell(row=i, column=j, value=v).font = BLACK

    # Audit
    au = wb.create_sheet("Audit Trail")
    acols = ["version", "timestamp", "user_or_system_action", "actor", "role", "source_file", "page_or_section",
             "before_value", "after_value", "reason", "hash"]
    _header(au, acols, [8, 30, 22, 12, 10, 34, 22, 26, 26, 50, 66])
    for i, e in enumerate(res["log"].events, 2):
        for j, c in enumerate(acols, 1):
            v = getattr(e, c)
            au.cell(row=i, column=j, value=v.isoformat() if hasattr(v, "isoformat") else v).font = BLACK

    wb.save(path)
    return {"calc_rows": len(metrics), "row_of": row_of}
