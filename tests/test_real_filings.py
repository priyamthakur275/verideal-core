"""Tests on Tonbo Imaging's real public filings (RHP 10 Oct 2026, Abridged Prospectus, Anchor letter 14 Oct 2026).
Skipped if the PDFs are not present in data/filings/."""
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pytest

from verideal import anchor
from verideal.extraction import RuleExtractor, to_records, verify_candidate
from verideal.models import SourceTier
from verideal.parsing import parse_pdf
from verideal.pipeline import run

F = Path(__file__).resolve().parent.parent / "data" / "filings"
RHP, AP, ANC = F / "Tonbo_RHP_2026-10-10.pdf", F / "Tonbo_Abridged_Prospectus_2026-10.pdf", F / "Tonbo_Anchor_Intimation_2026-10-14.pdf"
pytestmark = pytest.mark.skipif(not (RHP.exists() and AP.exists() and ANC.exists()), reason="real filings not present")


@pytest.fixture(scope="module")
def recs():
    out = {}
    for path, tier in [(RHP, SourceTier.RHP), (AP, SourceTier.OFFICIAL_FILING)]:
        d = parse_pdf(path)
        r, rejected = to_records(RuleExtractor().extract(d), d, path.stem, tier, path.stem)
        out[path] = (d, r, rejected)
    return out


def _get(records, field, period):
    return {r.value for r in records if r.field_name == field and r.period == period}


def test_rhp_has_554_pages_and_cover_offer(recs):
    d, r, _ = recs[RHP]
    assert len(d.pages) == 554
    assert "Up to 12,174,046 Equity Shares of face value of ₹2 each" in " ".join(d.page(1).text.split())
    assert _get(r, "offer_for_sale_shares", "offer") == {Decimal("12174046")}


def test_restated_financials_and_q1_loss_from_rhp(recs):
    _, r, _ = recs[RHP]
    assert _get(r, "revenue_from_operations", "FY2026") == {Decimal("3626.48")}
    assert _get(r, "revenue_from_operations", "FY2025") == {Decimal("4690.80")}
    assert _get(r, "revenue_from_operations", "FY2024") == {Decimal("4281.89")}
    assert _get(r, "restated_profit", "FY2026") == {Decimal("508.80")}
    assert _get(r, "restated_profit", "Q1FY2027") == {Decimal("-177.37")}      # quarterly loss, printed (177.37)
    q1 = next(x for x in r if x.field_name == "restated_profit" and x.period == "Q1FY2027")
    assert "(printed 258)" in q1.page_or_section and "(177.37)" in q1.note


def test_every_record_is_verbatim_on_its_cited_page(recs):
    for path in (RHP, AP):
        d, r, _ = recs[path]
        for x in r:
            pg = int(x.page_or_section.split()[0].lstrip("p."))
            flat = " ".join(d.page(pg).text.split())
            quote = " ".join(x.note.split("evidence: ", 1)[1].split())
            assert quote in flat, x.record_id


def test_rhp_and_abridged_prospectus_agree(recs):
    seen = defaultdict(set)
    for path in (RHP, AP):
        for x in recs[path][1]:
            seen[(x.field_name, x.period)].add(x.value)
    assert {k: v for k, v in seen.items() if len(v) > 1} == {}


def test_peer_median_pe_from_rhp(recs):
    _, r, _ = recs[RHP]
    pes = sorted(x.value for x in r if x.field_name.startswith("peer_pe_"))
    assert pes == [Decimal("45.70"), Decimal("73.44"), Decimal("83.92"), Decimal("87.29"), Decimal("117.74")]


def test_anchor_letter_reconciles_and_concentration():
    d = parse_pdf(ANC)
    p = anchor.parse_letter(d)
    assert len(p["allocations"]) == 43
    ms = {m.metric: m.result for m in anchor.metrics(p, Decimal("12174046"))}
    assert ms["anchor_shares_sum_of_rows"] == Decimal("3648013") == p["total_shares"]
    assert p["total_amount"] == Decimal("3648013") * Decimal("700") == Decimal("2553609100")
    assert ms["anchor_reconciliation"] == 1
    assert round(ms["anchor_top5_allocation_pct"], 2) == Decimal("31.69")
    assert round(ms["anchor_dmf_share_pct"], 2) == Decimal("57.72")
    assert round(ms["anchor_insurer_share_pct"], 2) == Decimal("7.83")
    for c in anchor.candidates(p):
        assert verify_candidate(c, d)[0], c.field_name


def test_real_package_session_metrics_and_q1_flag():
    res = run(demo_review=True)
    m = {x.metric: x for x in res["metrics"] + res["anchor_metrics"]}
    assert round(m["pat_margin_on_total_income_FY2026"].result, 2) == Decimal("13.75")   # RHP's own definition
    assert round(m["ronw_on_average_net_worth_FY2026"].result, 2) == Decimal("9.75")     # RHP p.146 reports 9.75
    assert m["peer_median_pe_FY2026"].result == Decimal("83.92")
    r3 = next(t for t in res["tests"] if t.rule == "R3_PROFITABILITY_3Y")
    assert "177.37" in r3.system_note
    ofs = res["store"].resolve("offer_for_sale_shares", "offer")[0]
    assert ofs.value == Decimal("12174046") and ofs.source_tier == SourceTier.RHP


def test_issue_price_and_share_count_come_from_filings_not_snapshots():
    res = run(demo_review=True)
    st = res["store"]
    price = st.resolve("issue_price", "offer")[0]
    assert price.value == Decimal("700.00") and price.source_tier == SourceTier.ANCHOR_FILING
    assert price.page_or_section == "p.1" and "Anchor Investor Allocation Price of ₹700.00" in price.note
    shares = st.resolve("post_issue_shares", "post-issue")[0]
    assert shares.value == Decimal("57282100") and shares.source_tier == SourceTier.RHP
    eps = st.resolve("eps_diluted", "FY2026")[0]
    assert eps.source_tier == SourceTier.RHP
    m = {x.metric: x for x in res["metrics"]}
    for metric in ("pe_at_issue_price_FY2026_diluted", "post_issue_market_cap", "price_to_book_at_issue_FY2026"):
        tiers = [v["tier"] for v in m[metric].inputs.values() if isinstance(v, dict)]
        assert tiers and max(tiers) <= 3, metric          # no public-snapshot input
    assert round(m["post_issue_market_cap"].result, 2) == Decimal("40097.47")


RATING = F.parent / "confidential" / "Tonbo_CRISIL_Rating_Rationale_2026-08-14.html"


@pytest.mark.skipif(not RATING.exists(), reason="licensed rating rationale not present")
def test_rating_rationale_keeps_header_only_and_drives_r1():
    from verideal.rating import extract, parse_rationale
    d = parse_rationale(RATING)
    text = d.page(1).text
    assert "Long Term Rating Crisil BBB+/Stable (Assigned)" in text
    assert "asset light" not in text.lower() and "Key Rating Drivers" not in text   # prose discarded (licensing)
    recs = {r.field_name: r.value for r in extract(d, "RR", SourceTier.OFFICIAL_FILING)}
    assert recs["credit_rating"] == "BBB+" and recs["rating_outlook"] == "Stable"
    assert recs["rating_date"] == "August 14, 2026"
    res = run(demo_review=True)
    r1 = next(t for t in res["tests"] if t.rule == "R1_CREDIT_RATING")
    assert r1.status.value == "CONDITIONAL" and "BBB+ (Stable)" in r1.actual_value
    assert res["store"].documents["CRISIL-RR"].confidentiality.value == "CONFIDENTIAL"
