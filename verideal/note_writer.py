"""Deterministic IC-note prose for offline mode.

Writes one neutral paragraph per section from the cited facts and computed metrics that
llm_narrator.section_context() hands over. Every number it prints comes from those facts (or is a
plain unit conversion the narrator guard already accepts), so the same guard that checks a live
model also checks this text. No recommendation language, no forecasts, no invented figures.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

FIELD_LABELS = {
    "revenue_from_operations": "revenue from operations",
    "restated_profit": "restated profit after tax",
    "total_income": "total income",
    "ebitda": "EBITDA",
    "net_worth": "net worth",
    "total_borrowings": "total borrowings",
    "eps_diluted": "diluted EPS",
    "eps_basic": "basic EPS",
    "nav_per_share": "NAV per share",
    "ronw_reported": "reported return on net worth",
    "operating_cash_flow": "operating cash flow",
    "issue_price": "issue price",
    "lot_size": "lot size",
    "objects_ofs_shares": "offer for sale",
    "fresh_issue_amount": "fresh issue",
    "order_book": "order book",
    "top5_customer_revenue_pct": "share of revenue from the top five customers",
    "top10_customer_revenue_pct": "share of revenue from the top ten customers",
    "tax_proceedings_amount": "amount involved in outstanding tax proceedings",
    "tax_proceedings_count": "outstanding tax proceedings",
}
METRIC_LABELS = [  # (prefix, label) - first match wins
    ("pe_at_issue_price", "P/E at the price basis"),
    ("peer_median_pe", "listed-peer median P/E"),
    ("price_to_book", "P/B"),
    ("price_to_sales", "P/S"),
    ("ev_to_ebitda", "EV/EBITDA"),
    ("enterprise_value", "enterprise value"),
    ("post_issue_market_cap", "post-issue market capitalisation"),
    ("gross_debt_to_net_worth", "gross debt to net worth"),
    ("pat_margin", "PAT margin"),
    ("anchor_amount_computed", "anchor book value"),
    ("anchor_top5_allocation_pct", "share of the five largest anchor allocations"),
    ("anchor_dmf_share_pct", "domestic mutual fund share of the anchor book"),
    ("anchor_insurer_share_pct", "life insurer share of the anchor book"),
    ("anchor_other_investor_share_pct", "share taken by other anchor investors"),
]
TEXT_UNITS = {"text", "cin", "date", ""}
MONTHS = "January February March April May June July August September October November December".split()


# ------------------------------------------------------------------ formatting
def _d(v) -> Decimal | None:
    try:
        return Decimal(str(v).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def _num(d: Decimal, places: int = 2) -> str:
    if d == d.to_integral() and abs(d) >= 1000 and places == 0:
        return f"{int(d):,}"
    return f"{d:,.{places}f}"


def period(p: str) -> str:
    p = (p or "").strip()
    m = re.fullmatch(r"(Q[1-4]|H[12]|9M)\s*(FY\d{4})", p)
    if m:
        return f"{m.group(1)} {m.group(2)}"
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", p)
    if m:
        return f"{int(m.group(3))} {MONTHS[int(m.group(2)) - 1]} {m.group(1)}"
    return p


def value(v, unit: str, *, signless: bool = False) -> str:
    """Display a fact or metric value with its unit, e.g. '₹4,281.89 mn', '78.83x', '293.56 times'."""
    unit = unit or ""
    if unit in TEXT_UNITS:
        return str(v).strip()
    d = _d(v)
    if d is None:
        return f"{v} {unit}".strip()
    if signless:
        d = abs(d)
    if unit == "INR_mn":
        return f"₹{_num(d)} mn"
    if unit == "INR":
        if abs(d) >= 10 ** 6:
            return f"₹{_num(d / 10 ** 6)} mn"
        return f"₹{_num(d, 0)}" if d == d.to_integral() else f"₹{_num(d)}"
    if unit in ("%", "x", "times"):
        n = f"{int(d):,}" if d == d.to_integral() else _num(d)
        return {"%": f"{n}%", "x": f"{n}x", "times": f"{n} times"}[unit]
    if d == d.to_integral():
        return f"{int(d):,} {unit}"
    return f"{_num(d)} {unit}"


def source(item: dict) -> str:
    f = item.get("source_file") or ""
    low = f.lower()
    if "abridged" in low:
        kind = "abridged prospectus"
    elif "anchor" in low:
        kind = "anchor filing"
    elif "dap" in low or "drhp" in low:
        kind = "DRHP"
    elif "rhp" in low:
        kind = "RHP"
    elif low.endswith((".html", ".htm", ".json", ".csv")):
        return "dated market snapshot"
    else:
        kind = f
    m = re.search(r"p\.\s?\d+", item.get("page") or "")
    return f"{kind} {m.group(0).replace(' ', '')}" if m else kind


def label(field: str) -> str:
    if field in FIELD_LABELS:
        return FIELD_LABELS[field]
    return re.sub(r"_(pct|inr|count)$", "", field).replace("_", " ")


def metric_label(name: str) -> str:
    for prefix, lab in METRIC_LABELS:
        if name.startswith(prefix):
            return lab
    return re.sub(r"_(FY\d{4}|Q[1-4]FY\d{4}|x|pct|inr_mn)$", "", name).replace("_", " ")


def _clip(text: str, n: int = 160) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n].rsplit(" ", 1)[0] + "…"


def _people(text: str) -> str:
    t = str(text).strip()
    if t.isupper():
        t = t.title().replace(" And ", " and ")
    return t


# ------------------------------------------------------------------ lookups
class _Ctx:
    def __init__(self, ctx: dict):
        self.facts = ctx.get("facts", [])
        self.metrics = ctx.get("metrics", [])
        self.flags = ctx.get("computed_flags", [])
        self.used: set[int] = set()

    def fact(self, field: str, per: str | None = None) -> dict | None:
        for i, f in enumerate(self.facts):
            if f["field"] == field and (per is None or f["period"] == per):
                self.used.add(i)
                return f
        return None

    def series(self, field: str) -> list[dict]:
        out = []
        for i, f in enumerate(self.facts):
            if f["field"] == field and re.fullmatch(r"FY\d{4}", f["period"] or ""):
                self.used.add(i)
                out.append(f)
        return sorted(out, key=lambda f: f["period"])

    def metric(self, prefix: str) -> dict | None:
        for m in self.metrics:
            if m["metric"].startswith(prefix):
                return m
        return None


def _series_sentence(c: _Ctx, field: str, *, loss_word: str | None = None) -> str | None:
    rows = c.series(field)
    if not rows:
        return None
    parts = []
    for f in rows:
        d = _d(f["value"])
        if loss_word and d is not None and d < 0:
            parts.append(f"a {loss_word} of {value(f['value'], f['unit'], signless=True)} in {f['period']}")
        else:
            parts.append(f"{value(f['value'], f['unit'])} in {f['period']}")
    joined = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return f"{label(field)[0].upper() + label(field)[1:]} was {joined} ({source(rows[-1])})."


def _growth_sentence(c: _Ctx) -> str | None:
    gs = [m for m in c.metrics if m["metric"].startswith("revenue_growth")]
    if not gs:
        return None
    bits = []
    for m in sorted(gs, key=lambda m: m["metric"]):
        d = _d(m["value"])
        if d is None:
            continue
        word = "rose" if d >= 0 else "fell"
        bits.append(f"{word} {value(m['value'], '%', signless=True)} in {m.get('period') or ''}".strip())
    return f"Revenue {' and '.join(bits)}." if bits else None


def _metric_list(c: _Ctx, prefixes: list[str]) -> str | None:
    bits = []
    for p in prefixes:
        m = c.metric(p)
        if m is not None:
            bits.append(f"{metric_label(m['metric'])} {value(m['value'], m['unit'])}")
    if not bits:
        return None
    return (bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1])


def _fact_phrase(f: dict) -> str:
    per = period(f["period"])
    when = "" if per in ("", "n/a", "as at RHP", "offer") else f" ({per})"
    return f"{label(f['field'])}{when} {value(f['value'], f['unit'])} ({source(f)})"


# ------------------------------------------------------------------ section writers
def _company(c: _Ctx) -> list[str]:
    out = []
    name, cin, inc = c.fact("issuer_name"), c.fact("cin"), c.fact("incorporation_date")
    if name:
        s = value(name["value"], "text")
        if cin:
            s += f" (CIN {cin['value']})"
        s += f" was incorporated on {inc['value']}" if inc else " is the issuer"
        out.append(s + f" ({source(inc or name)}).")
    prom = c.fact("promoters")
    if prom:
        out.append(f"The promoters named in the offer document are {_people(prom['value'])} ({source(prom)}).")
    biz = c.fact("business_overview")
    if biz:
        out.append(f"The company describes itself as follows: “{_clip(biz['value'])}” ({source(biz)}).")
    rest = [f for i, f in enumerate(c.facts) if i not in c.used and f["unit"] not in TEXT_UNITS]
    if rest:
        out.append("Operating disclosures include " + "; ".join(_fact_phrase(f) for f in rest[:4]) + ".")
    return out


def _issue(c: _Ctx) -> list[str]:
    out = []
    ofs, fresh, price = c.fact("objects_ofs_shares"), c.fact("fresh_issue_amount"), c.fact("issue_price")
    fd = _d(fresh["value"]) if fresh else None
    if ofs and fd == 0:
        out.append(f"The offer is an offer for sale of {value(ofs['value'], ofs['unit'])} with no fresh issue, "
                   f"so the company receives no proceeds ({source(ofs)}).")
    else:
        if fresh and fd:
            out.append(f"The fresh issue is {value(fresh['value'], fresh['unit'])} ({source(fresh)}).")
        if ofs:
            out.append(f"The offer for sale covers {value(ofs['value'], ofs['unit'])} ({source(ofs)}).")
    if price:
        lot = c.fact("lot_size")
        s = f"The price basis is {value(price['value'], price['unit'])} per share ({source(price)})"
        out.append(s + (f", with a lot of {value(lot['value'], lot['unit'])}." if lot else "."))
    brlm = c.fact("book_running_lead_managers")
    if brlm:
        out.append(f"Book running lead managers: {value(brlm['value'], 'text')} ({source(brlm)}).")
    subs = [(k, c.fact(f"{k}_subscription")) for k in ("qib", "nii", "retail")]
    subs = [(k, f) for k, f in subs if f]
    if subs:
        names = {"qib": "QIB", "nii": "NII", "retail": "retail"}
        bits = [f"{names[k]} {value(f['value'], f['unit'])}" for k, f in subs]
        out.append(f"At issue close the book was subscribed {', '.join(bits)} ({source(subs[0][1])}).")
    lp = c.fact("listing_price")
    if lp:
        out.append(f"The shares listed at {value(lp['value'], lp['unit'])} on {period(lp['period'])} "
                   f"({source(lp)}).")
    mc = c.metric("post_issue_market_cap")
    if mc:
        out.append(f"Post-issue market capitalisation at the price basis is {value(mc['value'], mc['unit'])}.")
    return out


def _financial(c: _Ctx) -> list[str]:
    out = [s for s in (_series_sentence(c, "revenue_from_operations"), _growth_sentence(c),
                       _series_sentence(c, "restated_profit", loss_word="loss")) if s]
    nw, br = c.fact("net_worth"), c.fact("total_borrowings")
    if nw:
        s = f"Net worth was {value(nw['value'], nw['unit'])} in {nw['period']} ({source(nw)})"
        if br:
            s += f" against total borrowings of {value(br['value'], br['unit'])} ({source(br)})"
        de = c.metric("gross_debt_to_net_worth")
        out.append(s + (f", a gross debt to net worth of {value(de['value'], de['unit'])}." if de else "."))
    return out


def _valuation(c: _Ctx) -> list[str]:
    out = []
    price, eps, nav = c.fact("issue_price"), c.fact("eps_diluted"), c.fact("nav_per_share")
    if price:
        out.append(f"Multiples use {value(price['value'], price['unit'])} per share as the price basis "
                   f"({source(price)}).")
    if eps:
        d = _d(eps["value"])
        if d is not None and d <= 0:
            out.append(f"Diluted EPS for {eps['period']} is negative, so P/E is not meaningful ({source(eps)}).")
        else:
            pe, peer = c.metric("pe_at_issue_price"), c.metric("peer_median_pe")
            s = f"On diluted EPS of {value(eps['value'], eps['unit'])} for {eps['period']} ({source(eps)})"
            if pe:
                s += f", P/E is {value(pe['value'], pe['unit'])}"
                if peer:
                    s += f" against a listed-peer median of {value(peer['value'], peer['unit'])}"
            out.append(s + ".")
    if nav:
        pb = c.metric("price_to_book")
        out.append(f"NAV per share is {value(nav['value'], nav['unit'])} ({source(nav)})"
                   + (f", giving P/B of {value(pb['value'], pb['unit'])}." if pb else "."))
    rest = _metric_list(c, ["price_to_sales", "enterprise_value", "ev_to_ebitda"])
    if rest:
        out.append(f"Other measures: {rest}.")
    ronw = c.fact("ronw_reported")
    if ronw:
        out.append(f"The offer document reports return on net worth of {value(ronw['value'], ronw['unit'])} "
                   f"for {ronw['period']} ({source(ronw)}).")
    return out


def _anchor(c: _Ctx) -> list[str]:
    out = []
    sh, pr, amt = c.fact("anchor_shares_allotted"), c.fact("anchor_allocation_price"), c.metric("anchor_amount_computed")
    if sh:
        s = f"Anchor investors were allotted {value(sh['value'], sh['unit'])}"
        if pr:
            s += f" at {value(pr['value'], pr['unit'])}"
        if amt:
            s += f", {value(amt['value'], amt['unit'])} in total"
        out.append(s + f" on {period(sh['period'])} ({source(sh)}).")
    mix = _metric_list(c, ["anchor_dmf_share_pct", "anchor_insurer_share_pct", "anchor_other_investor_share_pct"])
    if mix:
        out.append(f"By investor type: {mix}.")
    top = c.metric("anchor_top5_allocation_pct")
    if top:
        out.append(f"The five largest allocations make up {value(top['value'], top['unit'])} of the anchor book.")
    rec = c.metric("anchor_reconciliation")
    if rec and _d(rec["value"]) == 1:
        out.append("Each allocation row reconciles to shares times price and to the stated totals.")
    out.append("This is read as a demand signal only: the bank bids in the QIB portion, not as an anchor investor.")
    return out


def _risks(c: _Ctx) -> list[str]:
    out = []
    for fl in c.flags[:2]:
        t = re.sub(r"^\[COMPUTED\]\s*(RISK FLAG\s*-\s*)?", "", str(fl)).strip()
        t = re.sub(r"\(([^()]+?\.(?:pdf|html?|json)), (p\.\s?\d+)(?: \(printed \d+\))?\)",
                   lambda m: "(" + source({"source_file": m.group(1), "page": m.group(2)}) + ")", t)
        t = re.sub(r"\bRs\s?(?=\d)", "₹", t)
        out.append(t[0].upper() + t[1:] + ("" if t.endswith(".") else "."))
    t5, t10 = c.fact("top5_customer_revenue_pct"), c.fact("top10_customer_revenue_pct")
    if t5 or t10:
        bits = [f"{label(f['field'])} was {value(f['value'], f['unit'])}" for f in (t5, t10) if f]
        out.append(f"Customer concentration: {' and '.join(bits)} in {(t5 or t10)['period']} ({source(t5 or t10)}).")
    ocf = c.series("operating_cash_flow") or [f for f in [c.fact("operating_cash_flow")] if f]
    neg = [f for f in ocf if (_d(f["value"]) or 0) < 0]
    if neg:
        f = neg[-1]
        out.append(f"Operating cash flow was negative at {value(f['value'], f['unit'], signless=True)} outflow "
                   f"in {f['period']} ({source(f)}).")
    tc, ta = c.fact("tax_proceedings_count"), c.fact("tax_proceedings_amount")
    if tc and ta:
        out.append(f"There are {value(tc['value'], tc['unit'])} involving {value(ta['value'], ta['unit'])} "
                   f"({source(ta)}).")
    texts = [f for f in c.facts if f["field"].startswith("risk_") and f["unit"] in TEXT_UNITS]
    for f in texts[:2]:
        out.append(f"The RHP notes: “{_clip(f['value'], 130)}” ({source(f)}).")
    return out


def _strengths(c: _Ctx) -> list[str]:
    out = []
    g = [m for m in c.metrics if m["metric"].startswith("revenue_growth") and (_d(m["value"]) or 0) > 0]
    if g:
        m = sorted(g, key=lambda m: m["metric"])[-1]
        out.append(f"Revenue rose {value(m['value'], '%')} in {m.get('period')}.")
    prof = [f for f in c.series("restated_profit") if (_d(f["value"]) or 0) > 0]
    if prof:
        ps = [f["period"] for f in prof]
        yrs = ps[0] if len(ps) == 1 else ", ".join(ps[:-1]) + " and " + ps[-1]
        out.append(f"The company reported a restated profit in {yrs} ({source(prof[-1])}).")
    de = c.metric("gross_debt_to_net_worth")
    if de:
        out.append(f"Gross debt to net worth stands at {value(de['value'], de['unit'])}.")
    dmf = c.metric("anchor_dmf_share_pct")
    if dmf:
        out.append(f"Domestic mutual funds took {value(dmf['value'], dmf['unit'])} of the anchor book.")
    pe, peer = c.metric("pe_at_issue_price"), c.metric("peer_median_pe")
    if pe and peer and (_d(pe["value"]) or 0) < (_d(peer["value"]) or 0):
        out.append(f"P/E of {value(pe['value'], pe['unit'])} is below the listed-peer median of "
                   f"{value(peer['value'], peer['unit'])}.")
    return out


def _summary(c: _Ctx) -> list[str]:
    out = []
    name = c.fact("issuer_name")
    issue = _issue(_Ctx({"facts": c.facts, "metrics": c.metrics}))
    if name:
        out.append(f"This note covers the IPO of {value(name['value'], 'text')}.")
    out += [s for s in issue if s.startswith(("The offer is", "The fresh issue", "The price basis", "At issue close"))]
    fin = _Ctx({"facts": c.facts, "metrics": c.metrics})
    rev = _series_sentence(fin, "revenue_from_operations")
    if rev:
        out.append(rev)
    pe = c.metric("pe_at_issue_price")
    if pe:
        out.append(f"P/E at the price basis is {value(pe['value'], pe['unit'])}.")
    dmf = c.metric("anchor_dmf_share_pct")
    if dmf:
        out.append(f"Domestic mutual funds took {value(dmf['value'], dmf['unit'])} of the anchor book.")
    out.append("No conclusion is drawn here: the decision rests with the Investment Committee after checker "
               "sign-off and the bank's own policy checks.")
    return out


def _generic(c: _Ctx) -> list[str]:
    out = []
    facts = [f for f in c.facts][:5]
    if facts:
        out.append("Cited figures: " + "; ".join(_fact_phrase(f) for f in facts) + ".")
    mets = [f"{metric_label(m['metric'])} {value(m['value'], m['unit'])}" for m in c.metrics[:4]]
    if mets:
        out.append("Computed: " + ", ".join(mets) + ".")
    return out


WRITERS = {
    "Executive summary": _summary,
    "Company and industry profile": _company,
    "Issue details": _issue,
    "Financial analysis": _financial,
    "Strengths": _strengths,
    "Risks": _risks,
    "Valuation": _valuation,
    "Anchor assessment": _anchor,
}


def paragraph(ctx: dict) -> str:
    """One paragraph for ctx['section'] built only from ctx's facts and metrics."""
    c = _Ctx(ctx)
    writer = WRITERS.get(ctx.get("section", ""), _generic)
    try:
        sentences = writer(c)
    except Exception:  # an unexpected fact shape must never break drafting
        sentences = []
    if not sentences:
        sentences = _generic(_Ctx(ctx))
    if not sentences:
        return "No cited facts are available for this section yet."
    return " ".join(sentences)
