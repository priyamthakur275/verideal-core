"""Deterministic calculation engine (Task 4). Python Decimal on UNROUNDED inputs; rounding happens
only at display time. No language model performs arithmetic anywhere in FolioProof.

Inputs are looked up by (field, period) through the source hierarchy. If sources disagree and no
reviewer has chosen, the metric is NOT computed (UNRESOLVED_CONFLICT): conflicts are never resolved
silently. Each metric also carries an Excel template so the IPO Working uses live formulas."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, getcontext
from typing import Callable

from .models import CalculatedMetricRecord, ExceptionStatus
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
    MetricSpec("pe_at_issue_price_FY2026_diluted", [("issue_price", "offer"), ("eps_diluted", "FY2026")],
               lambda v: v[0] / v[1], "{0}/{1}", "Issue price / Diluted EPS FY26", "FY2026", "x"),
    MetricSpec("price_to_book_at_issue_FY2026", [("issue_price", "offer"), ("nav_per_share", "FY2026")],
               lambda v: v[0] / v[1], "{0}/{1}", "Issue price / NAV per share FY26", "FY2026", "x"),
    MetricSpec("post_issue_market_cap", [("issue_price", "offer"), ("post_issue_shares", "post-issue")],
               lambda v: v[0] * v[1] / 1000000, "{0}*{1}/1000000", "Issue price x Post-issue shares / 1,000,000",
               "post-issue", "INR_mn", denominators=()),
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


def compute(store: FactStore, spec: MetricSpec) -> CalculatedMetricRecord:
    recs, inputs, status = [], {}, ExceptionStatus.OK
    for f, p in spec.inputs:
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
        return mk()
    if any(not isinstance(r.value, Decimal) for r in recs):
        return mk(st=ExceptionStatus.MISSING_INPUT, note="non-numeric input")
    if spec.same_unit and len({recs[i].unit for i in spec.same_unit}) > 1:
        return mk(st=ExceptionStatus.NON_COMPARABLE, note="unit mismatch")
    if spec.same_basis and len({r.basis for r in recs}) > 1:
        return mk(st=ExceptionStatus.NON_COMPARABLE, note="basis mismatch (e.g. standalone vs consolidated)")
    vals = [r.value for r in recs]
    for i in spec.denominators:
        if vals[i] == 0:
            return mk(st=ExceptionStatus.DIVISION_BY_ZERO)
        if vals[i] < 0:
            return mk(st=ExceptionStatus.NEGATIVE_DENOMINATOR, note="negative base: ratio/growth not meaningful")
    v = spec.fn(vals)
    st, note = spec.post(v) if spec.post else (ExceptionStatus.OK, "")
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


def run_metrics(store: FactStore, specs: list[MetricSpec] = SPECS) -> list[CalculatedMetricRecord]:
    return [compute(store, s) for s in specs] + [peer_median_pe(store)]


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
