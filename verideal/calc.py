"""Deterministic calculation engine (Task 4). Python Decimal on UNROUNDED inputs; rounding happens
only at display time. No language model performs arithmetic anywhere in FolioProof.

Inputs are looked up by (field, period) through the source hierarchy. If sources disagree and no
reviewer has chosen, the metric is NOT computed (UNRESOLVED_CONFLICT): conflicts are never resolved
silently. Each metric also carries an Excel template so the IPO Working uses live formulas."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, getcontext
from typing import Callable

from .models import CalculatedMetricRecord, ExceptionStatus, ExtractedFieldRecord
from .store import FactStore

getcontext().prec = 34
D = Decimal


@dataclass
class MetricSpec:
    metric: str
    inputs: list[tuple[str, str]]                 # (field_name, period)
    fn: Callable[[list[Decimal]], Decimal]
    excel: str                                    # template over {0},{1},... input cells
    formula: str
    period: str
    unit: str
    denominators: tuple[int, ...] = (1,)
    same_unit: tuple[int, ...] = ()               # indices that must share a unit
    same_basis: bool = False
    post: Callable[[Decimal], tuple[ExceptionStatus, str]] | None = None
    expected_units: dict[int, str] = field(default_factory=dict)


def _eps_post(v: Decimal):
    if v > 2:
        return ExceptionStatus.NON_COMPARABLE, ("basic EPS is more than 2x diluted EPS: share-capital changes make "
                                                "per-share history non-comparable across periods")
    return ExceptionStatus.OK, ""


def growth(metric, f, cur, prev):
    return MetricSpec(metric, [(f, cur), (f, prev)], lambda v: (v[0] / v[1] - 1) * 100, "(({0})/({1})-1)*100",
                      f"({f} {cur} / {f} {prev} - 1) x 100", cur, "%", same_unit=(0, 1), same_basis=True)


def pct(metric, num, den, per, label):
    return MetricSpec(metric, [(num, per), (den, per)], lambda v: v[0] / v[1] * 100, "{0}/{1}*100", label, per, "%",
                      same_unit=(0, 1))


SPECS: list[MetricSpec] = [
    growth("revenue_growth_FY2026", "revenue_from_operations", "FY2026", "FY2025"),
    growth("revenue_growth_FY2025", "revenue_from_operations", "FY2025", "FY2024"),
    growth("pat_growth_FY2026", "restated_profit", "FY2026", "FY2025"),
    pct("pat_margin_FY2026", "restated_profit", "revenue_from_operations", "FY2026", "PAT / Revenue from operations x 100"),
    pct("pat_margin_FY2025", "restated_profit", "revenue_from_operations", "FY2025", "PAT / Revenue from operations x 100"),
    pct("pat_margin_FY2024", "restated_profit", "revenue_from_operations", "FY2024", "PAT / Revenue from operations x 100"),
    MetricSpec("gross_debt_to_net_worth_FY2026", [("total_borrowings", "FY2026"), ("net_worth", "FY2026")],
               lambda v: v[0] / v[1], "{0}/{1}", "Total borrowings / Net worth (gross, not net of cash)", "FY2026", "x", same_unit=(0, 1)),
    pct("return_on_net_worth_FY2026", "restated_profit", "net_worth", "FY2026", "PAT / closing Net worth x 100"),
    MetricSpec("pe_at_issue_price_FY2026_diluted", [("valuation_price", "offer"), ("eps_diluted", "FY2026")],
               lambda v: v[0] / v[1], "{0}/{1}", "Valuation price / Diluted EPS FY26", "FY2026", "x"),
    MetricSpec("price_to_book_at_issue_FY2026", [("valuation_price", "offer"), ("nav_per_share", "FY2026")],
               lambda v: v[0] / v[1], "{0}/{1}", "Valuation price / NAV per share FY26", "FY2026", "x"),
    MetricSpec("post_issue_market_cap", [("valuation_price", "offer"), ("post_issue_shares", "post-issue")],
               lambda v: v[0] * v[1] / 1000000, "{0}*{1}/1000000", "Valuation price x Post-issue shares / 1,000,000",
               "post-issue", "INR_mn", denominators=()),
    MetricSpec("issue_size_at_valuation_price", [("valuation_price", "offer"), ("offer_shares_for_size", "offer")],
               lambda v: v[0] * v[1] / 1000000, "{0}*{1}/1000000", "Valuation price x Offer shares / 1,000,000",
               "offer", "INR_mn", denominators=()),
    MetricSpec("price_to_sales_x",
               [("valuation_price", "offer"), ("post_issue_shares", "post-issue"), ("revenue_from_operations", "FY2026")],
               lambda v: (v[0] * v[1] / Decimal("1000000")) / v[2],
               "(({0}*{1}/1000000)/{2})",
               "Post-issue market cap / Latest FY Revenue from operations",
               "FY2026", "x", denominators=(2,), expected_units={2: "INR_mn"}),
    MetricSpec("enterprise_value_inr_mn",
               [("valuation_price", "offer"), ("post_issue_shares", "post-issue"),
                ("total_borrowings", "FY2026"), ("cash_and_cash_equivalents", "FY2026")],
               lambda v: (v[0] * v[1] / Decimal("1000000")) + v[2] - v[3],
               "(({0}*{1}/1000000)+{2}-{3})",
               "Post-issue market cap + Total borrowings - Cash & cash equivalents",
               "FY2026", "INR_mn", denominators=(), same_unit=(2, 3), expected_units={2: "INR_mn", 3: "INR_mn"}),
    MetricSpec("ev_to_ebitda_x",
               [("valuation_price", "offer"), ("post_issue_shares", "post-issue"),
                ("total_borrowings", "FY2026"), ("cash_and_cash_equivalents", "FY2026"), ("ebitda", "FY2026")],
               lambda v: ((v[0] * v[1] / Decimal("1000000")) + v[2] - v[3]) / v[4],
               "((({0}*{1}/1000000)+{2}-{3})/{4})",
               "(Post-issue market cap + Total borrowings - Cash & cash equivalents) / Latest FY EBITDA",
               "FY2026", "x", denominators=(4,), same_unit=(2, 3, 4),
               expected_units={2: "INR_mn", 3: "INR_mn", 4: "INR_mn"}),
    MetricSpec("shares_implied_by_equity_capital", [("equity_share_capital", "FY2026"), ("face_value", "offer")],
               lambda v: v[0] / v[1], "{0}/{1}", "Equity share capital (Rs mn) / Face value (Rs)", "FY2026", "mn shares"),
    MetricSpec("anchor_amount_computed", [("anchor_shares_allotted", "2026-10-14"), ("issue_price", "offer")],
               lambda v: v[0] * v[1] / 1000000, "{0}*{1}/1000000", "Anchor shares x Issue price / 1,000,000",
               "2026-10-14", "INR_mn", denominators=()),
    MetricSpec("anchor_share_of_offer_pct", [("anchor_shares_allotted", "2026-10-14"), ("offer_for_sale_shares", "offer")],
               lambda v: v[0] / v[1] * 100, "{0}/{1}*100", "Anchor shares / Offer shares x 100", "offer", "%"),
    MetricSpec("offer_shares_pct_of_post_issue", [("offer_for_sale_shares", "offer"), ("post_issue_shares", "post-issue")],
               lambda v: v[0] / v[1] * 100, "{0}/{1}*100",
               "Offer shares / Post-issue shares x 100 (free-float lower bound)", "post-issue", "%"),
    pct("pat_margin_Q1FY2027", "restated_profit", "revenue_from_operations", "Q1FY2027",
        "PAT / Revenue from operations x 100 (interim quarter, not annualised)"),
    MetricSpec("gross_debt_to_net_worth_Q1FY2027", [("total_borrowings", "Q1FY2027"), ("net_worth", "Q1FY2027")],
               lambda v: v[0] / v[1], "{0}/{1}", "Total borrowings / Net worth at 30 Jun 2026", "Q1FY2027", "x", same_unit=(0, 1)),
    pct("pat_margin_on_total_income_FY2026", "restated_profit", "total_income", "FY2026",
        "PAT / Total income x 100 (the RHP's own PAT-margin definition)"),
    MetricSpec("ronw_on_average_net_worth_FY2026", [("restated_profit", "FY2026"), ("net_worth", "FY2026"), ("net_worth", "FY2025")],
               lambda v: v[0] / ((v[1] + v[2]) / 2) * 100, "{0}/(({1}+{2})/2)*100",
               "PAT / average of opening and closing Net worth x 100 (the RHP's RoNW definition)", "FY2026", "%",
               denominators=(1, 2), same_unit=(0, 1, 2)),
    MetricSpec("eps_basic_to_diluted_FY2024", [("eps_basic", "FY2024"), ("eps_diluted", "FY2024")],
               lambda v: v[0] / v[1], "{0}/{1}", "basic EPS / diluted EPS", "FY2024", "x", post=_eps_post),
    MetricSpec("eps_basic_to_diluted_FY2026", [("eps_basic", "FY2026"), ("eps_diluted", "FY2026")],
               lambda v: v[0] / v[1], "{0}/{1}", "basic EPS / diluted EPS", "FY2026", "x", post=_eps_post),
]
SPEC_BY_METRIC = {s.metric: s for s in SPECS}


def _resolve_first(store: FactStore, fields: tuple[str, ...], period: str) -> tuple[ExtractedFieldRecord | None, str]:
    saw_conflict = False
    for fname in fields:
        r, st = store.resolve(fname, period)
        if r is not None:
            return r, st
        if st == "CONFLICT":
            saw_conflict = True
    return None, "CONFLICT" if saw_conflict else "MISSING"


def resolve_valuation_price(store: FactStore) -> dict:
    """Resolve the authoritative valuation price using AU Treasury's Upper Price Band rule.

    Priority 1: verified/resolved upper end of price band (`price_band_upper_inr` / `price_band_upper`).
    Flags any lower-band figure in exchange/issue records and records the exact upper-band normalization.
    Priority 2: single verified `issue_price_inr` / `issue_price` when no separate band table exists.
    """
    upper_rec, upper_st = _resolve_first(store, ("price_band_upper_inr", "price_band_upper"), "offer")
    lower_rec, _ = _resolve_first(store, ("price_band_lower_inr", "price_band_lower"), "offer")
    lower_val = lower_rec.value if lower_rec is not None and isinstance(lower_rec.value, Decimal) else None

    if upper_rec is not None and isinstance(upper_rec.value, Decimal):
        upper_val = upper_rec.value
        lower_flagged = False
        lower_exch_val = None
        lower_exch_src = None
        if lower_val is not None and lower_val < upper_val:
            for fname in ("issue_price_inr", "issue_price", "exchange_issue_price"):
                for cand in store.candidates(fname, "offer"):
                    if isinstance(cand.value, Decimal) and cand.value == lower_val:
                        lower_flagged = True
                        lower_exch_val = str(cand.value)
                        lower_exch_src = f"{cand.source_file}, {cand.page_or_section}"
                        break
                if lower_flagged:
                    break
        if lower_flagged and lower_exch_val is not None:
            uplift = (upper_val - lower_val) / lower_val * Decimal("100")
            note = (
                f"Upper price band ₹{fmt(upper_val, 2)} selected ({upper_rec.source_file}, {upper_rec.page_or_section}; "
                f"band ₹{fmt(lower_val, 2)}–₹{fmt(upper_val, 2)}). Lower-band figure ₹{fmt(lower_val, 2)} "
                f"({lower_exch_src}) flagged and normalized +{fmt(uplift, 2)}% to upper band, per AU Treasury's stated practice of valuing on the upper price band."
            )
        elif lower_val is not None:
            note = (
                f"Normalized to upper price band ₹{fmt(upper_val, 2)} (band ₹{fmt(lower_val, 2)}–₹{fmt(upper_val, 2)}; "
                f"{upper_rec.source_file}, {upper_rec.page_or_section}) per AU Treasury's stated practice of valuing on the upper price band."
            )
        else:
            note = (
                f"Normalized to upper price band ₹{fmt(upper_val, 2)} ({upper_rec.source_file}, "
                f"{upper_rec.page_or_section}) per AU Treasury's stated practice of valuing on the upper price band."
            )
        return {
            "_record": upper_rec,
            "resolution": upper_st,
            "status": "OK",
            "valuation_price_basis": "upper_price_band",
            "basis_label": "Upper Price Band",
            "price_inr": str(upper_val),
            "price_field": upper_rec.field_name,
            "price_record_id": upper_rec.record_id,
            "source_file": upper_rec.source_file,
            "page_or_section": upper_rec.page_or_section,
            "source_tier": int(upper_rec.source_tier),
            "price_band_lower_inr": str(lower_val) if lower_val is not None else None,
            "price_band_upper_inr": str(upper_val),
            "lower_band_flagged": lower_flagged,
            "lower_band_exchange_value": lower_exch_val,
            "normalization_note": note,
        }

    if upper_st == "CONFLICT":
        return {
            "_record": None,
            "resolution": "CONFLICT",
            "status": "CONFLICT",
            "valuation_price_basis": "upper_price_band_conflict",
            "basis_label": "Upper Price Band Conflict",
            "price_inr": None,
            "price_field": None,
            "price_record_id": None,
            "source_file": None,
            "page_or_section": None,
            "source_tier": None,
            "price_band_lower_inr": str(lower_val) if lower_val is not None else None,
            "price_band_upper_inr": None,
            "lower_band_flagged": False,
            "lower_band_exchange_value": None,
            "normalization_note": "Conflicting upper price band values across sources; awaiting checker resolution.",
        }

    ip_rec, ip_st = _resolve_first(store, ("issue_price_inr", "issue_price"), "offer")
    if ip_rec is not None and isinstance(ip_rec.value, Decimal):
        return {
            "_record": ip_rec,
            "resolution": ip_st,
            "status": "OK",
            "valuation_price_basis": "issue_price_verified",
            "basis_label": "Verified Issue Price (single price)",
            "price_inr": str(ip_rec.value),
            "price_field": ip_rec.field_name,
            "price_record_id": ip_rec.record_id,
            "source_file": ip_rec.source_file,
            "page_or_section": ip_rec.page_or_section,
            "source_tier": int(ip_rec.source_tier),
            "price_band_lower_inr": str(lower_val) if lower_val is not None else None,
            "price_band_upper_inr": None,
            "lower_band_flagged": False,
            "lower_band_exchange_value": None,
            "normalization_note": (
                f"Computed on verified issue price ₹{fmt(ip_rec.value, 2)} ({ip_rec.source_file}, "
                f"{ip_rec.page_or_section}; tier {int(ip_rec.source_tier)}). No separate price band table was present "
                f"in the ingested filings; basis is transparently labelled issue_price_verified."
            ),
        }

    basis = "issue_price_conflict" if ip_st == "CONFLICT" else "unavailable"
    label = "Issue Price Conflict" if ip_st == "CONFLICT" else "Unavailable"
    note = ("Conflicting issue price values across sources; awaiting checker resolution."
            if ip_st == "CONFLICT" else "No verified price band upper end or issue price resolved.")
    return {
        "_record": None,
        "resolution": ip_st,
        "status": ip_st,
        "valuation_price_basis": basis,
        "basis_label": label,
        "price_inr": None,
        "price_field": None,
        "price_record_id": None,
        "source_file": None,
        "page_or_section": None,
        "source_tier": None,
        "price_band_lower_inr": str(lower_val) if lower_val is not None else None,
        "price_band_upper_inr": None,
        "lower_band_flagged": False,
        "lower_band_exchange_value": None,
        "normalization_note": note,
    }


def public_valuation_basis(info: dict) -> dict:
    """Return JSON-safe valuation basis metadata (without the internal ExtractedFieldRecord)."""
    return {k: v for k, v in info.items() if k != "_record"}


def _latest_fy(store: FactStore, field_name: str = "revenue_from_operations", default: str = "FY2026") -> str:
    fys = sorted({
        r.period for r in store.all_effective()
        if r.field_name == field_name and re.fullmatch(r"FY\d{4}", r.period) and r.value is not None
    })
    return fys[-1] if fys else default


def compute(store: FactStore, spec: MetricSpec) -> CalculatedMetricRecord:
    recs, inputs, status = [], {}, ExceptionStatus.OK
    vb_used: dict | None = None
    for f, p in spec.inputs:
        if f == "valuation_price":
            vb_used = resolve_valuation_price(store)
            r, st = vb_used["_record"], vb_used["resolution"]
            key = f"{r.field_name}@{r.period}" if r is not None else f"valuation_price@{p}"
        elif f == "offer_shares_for_size":
            if store.candidates("total_offer_shares", p):
                r, st = store.resolve("total_offer_shares", p)
                key = f"total_offer_shares@{p}"
            else:
                r, st = store.resolve("offer_for_sale_shares", p)
                key = f"offer_for_sale_shares@{p}"
        else:
            r, st = store.resolve(f, p)
            key = f"{f}@{p}"
        if r is None:
            inputs[key] = st
            status = (ExceptionStatus.UNRESOLVED_CONFLICT if st == "CONFLICT" else ExceptionStatus.MISSING_INPUT) \
                if status == ExceptionStatus.OK else status
            continue
        inputs[key] = {"record_id": r.record_id, "value": str(r.value), "unit": r.unit, "source_file": r.source_file,
                       "page_or_section": r.page_or_section, "tier": int(r.source_tier),
                       "status": r.validation_status.value, "resolution": st}
        recs.append(r)
    mk = lambda res=None, st=status, note="": CalculatedMetricRecord(
        metric=spec.metric, result=res, formula=spec.formula, inputs=inputs, period=spec.period, unit=spec.unit,
        exception_status=st, note=note)
    if status != ExceptionStatus.OK:
        if spec.metric == "pe_at_issue_price_FY2026_diluted" and status == ExceptionStatus.MISSING_INPUT:
            eps_rec, _ = store.resolve("eps_diluted", spec.period)
            if eps_rec is not None and isinstance(eps_rec.value, Decimal) and eps_rec.value <= 0:
                return mk(
                    st=ExceptionStatus.NEGATIVE_DENOMINATOR,
                    note="not meaningful: loss-making (diluted EPS is negative or zero; see Policy checks R3_PROFITABILITY_3Y and Exceptions)",
                )
        missing_keys = [k for k, v in inputs.items() if isinstance(v, str)]
        if spec.metric in {"ev_to_ebitda_x", "enterprise_value_inr_mn"} and missing_keys:
            return mk(note=f"Missing/unverified required input(s): {', '.join(missing_keys)} — Debt and Cash are never assumed zero; left uncomputed until verified inputs are present.")
        if missing_keys:
            return mk(note=f"Missing/conflicting input(s): {', '.join(missing_keys)}.")
        return mk()
    if any(not isinstance(r.value, Decimal) for r in recs):
        return mk(st=ExceptionStatus.MISSING_INPUT, note="non-numeric input")
    for idx, exp_u in spec.expected_units.items():
        if recs[idx].unit != exp_u:
            return mk(st=ExceptionStatus.NON_COMPARABLE,
                      note=f"unit mismatch on {recs[idx].field_name}: expected {exp_u}, got {recs[idx].unit}")
    if spec.same_unit and len({recs[i].unit for i in spec.same_unit}) > 1:
        return mk(st=ExceptionStatus.NON_COMPARABLE, note="unit mismatch")
    if spec.same_basis and len({r.basis for r in recs}) > 1:
        return mk(st=ExceptionStatus.NON_COMPARABLE, note="basis mismatch (e.g. standalone vs consolidated)")
    vals = [r.value for r in recs]
    for i in spec.denominators:
        if vals[i] == 0:
            if spec.metric == "pe_at_issue_price_FY2026_diluted":
                return mk(
                    st=ExceptionStatus.NEGATIVE_DENOMINATOR,
                    note="not meaningful: loss-making (diluted EPS is negative or zero; see Policy checks R3_PROFITABILITY_3Y and Exceptions)",
                )
            return mk(st=ExceptionStatus.DIVISION_BY_ZERO)
        if vals[i] < 0:
            if spec.metric == "pe_at_issue_price_FY2026_diluted":
                return mk(
                    st=ExceptionStatus.NEGATIVE_DENOMINATOR,
                    note="not meaningful: loss-making (diluted EPS is negative; see Policy checks R3_PROFITABILITY_3Y and Exceptions)",
                )
            if spec.metric == "ev_to_ebitda_x":
                return mk(
                    st=ExceptionStatus.NEGATIVE_DENOMINATOR,
                    note="not meaningful: loss-making (EBITDA is negative; see Policy checks and Exceptions)",
                )
            return mk(st=ExceptionStatus.NEGATIVE_DENOMINATOR, note="negative base: ratio/growth not meaningful")
    v = spec.fn(vals)
    st, note = spec.post(v) if spec.post else (ExceptionStatus.OK, "")
    if st == ExceptionStatus.OK and vb_used is not None:
        parts = [f"Basis: {vb_used['valuation_price_basis']}"]
        if vb_used.get("lower_band_flagged"):
            parts.append(f"normalized from lower band ₹{vb_used['lower_band_exchange_value']} to upper band ₹{vb_used['price_inr']}")
        if note:
            parts.append(note)
        note = "; ".join(parts)
    return mk(res=v, st=st, note=note)


def peer_median_pe(store: FactStore) -> CalculatedMetricRecord:
    recs = sorted((r for r in store.all_effective() if r.field_name.startswith("peer_pe_") and isinstance(r.value, Decimal)),
                  key=lambda r: r.value)
    inputs = {r.record_id: {"record_id": r.record_id, "value": str(r.value), "unit": r.unit, "source_file": r.source_file,
                            "page_or_section": r.page_or_section, "tier": int(r.source_tier),
                            "status": r.validation_status.value, "resolution": "OK"} for r in recs}
    if not recs:
        return CalculatedMetricRecord(metric="peer_median_pe_FY2026", result=None, formula="median of listed-peer P/E",
                                      inputs={}, period="FY2026", unit="x", exception_status=ExceptionStatus.MISSING_INPUT)
    n = len(recs)
    mid = recs[n // 2].value if n % 2 else (recs[n // 2 - 1].value + recs[n // 2].value) / 2
    return CalculatedMetricRecord(metric="peer_median_pe_FY2026", result=mid, formula="median of listed-peer P/E (RHP peer table)",
                                  inputs=inputs, period="FY2026", unit="x", exception_status=ExceptionStatus.OK)


_LATEST_FY_METRICS = frozenset({"price_to_sales_x", "enterprise_value_inr_mn", "ev_to_ebitda_x"})


def run_metrics(store: FactStore, specs: list[MetricSpec] = SPECS) -> list[CalculatedMetricRecord]:
    latest_fy = _latest_fy(store, "revenue_from_operations", default="FY2026")
    out = []
    for s in specs:
        eff_spec = s
        if s.metric in _LATEST_FY_METRICS and latest_fy != s.period:
            eff_spec = MetricSpec(
                metric=s.metric,
                inputs=[(f, latest_fy if p == s.period else p) for f, p in s.inputs],
                fn=s.fn,
                excel=s.excel,
                formula=s.formula,
                period=latest_fy,
                unit=s.unit,
                denominators=s.denominators,
                same_unit=s.same_unit,
                same_basis=s.same_basis,
                post=s.post,
                expected_units=s.expected_units,
            )
        out.append(compute(store, eff_spec))
    return out + [peer_median_pe(store)]


def ratio(store, metric, num, den, formula, period, unit, **_):
    """Record-id based helper kept for unit tests of the guard rails."""
    from .models import SourceTier
    recs, inputs = [], {}
    for rid in (num, den):
        r = store.effective(rid)
        if r is None or r.source_tier == SourceTier.PREVIOUS_NOTE:
            st = ExceptionStatus.INADMISSIBLE_SOURCE if r is not None else ExceptionStatus.MISSING_INPUT
            return CalculatedMetricRecord(metric=metric, result=None, formula=formula, inputs={rid: st.value},
                                          period=period, unit=unit, exception_status=st)
        recs.append(r)
        inputs[rid] = str(r.value)
    spec = MetricSpec(metric, [], lambda v: v[0] / v[1], "", formula, period, unit, same_unit=(0, 1),
                      same_basis=_.get("require_same_basis", False))
    st = ExceptionStatus.OK
    if recs[0].unit != recs[1].unit or (spec.same_basis and recs[0].basis != recs[1].basis):
        st = ExceptionStatus.NON_COMPARABLE
    elif recs[1].value == 0:
        st = ExceptionStatus.DIVISION_BY_ZERO
    elif recs[1].value < 0:
        st = ExceptionStatus.NEGATIVE_DENOMINATOR
    res = recs[0].value / recs[1].value if st == ExceptionStatus.OK else None
    return CalculatedMetricRecord(metric=metric, result=res, formula=formula, inputs=inputs, period=period, unit=unit,
                                  exception_status=st)


def fmt(v: Decimal | None, places: int = 2) -> str:
    """Display-only rounding."""
    if v is None:
        return "UNAVAILABLE"
    return f"{v:,.{places}f}"
