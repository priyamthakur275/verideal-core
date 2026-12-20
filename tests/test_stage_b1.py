"""Stage B1 verification tests:
1. Slash-ID record verify/correct route support ({record_id:path}) + /favicon.ico 204.
2. Generic SEBI ICDR price band extraction + Upper Price Band normalization & lower-band flagging.
3. P/S & EV/EBITDA Decimal calculation, LibreOffice Excel reconciliation, and missing-debt/cash guard.
4. /api/state valuation_basis and ipo_benchmarks audit metadata.
5. Zero issuer names in verideal/icdr_extractor.py.
"""
from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from verideal import app as appmod
from verideal.audit import AuditLog, Workflow
from verideal.calc import public_valuation_basis, resolve_valuation_price, run_metrics
from verideal.icdr_extractor import ICDRStandardExtractor
from verideal.models import (
    Confidentiality,
    DocumentRecord,
    ExceptionStatus,
    ExtractedFieldRecord,
    SourceTier,
    ValidationStatus,
    now_utc,
)
from verideal.parsing import ParsedDocument, ParsedPage
from verideal.pipeline import FILINGS, REAL_FILINGS, Session, run
from verideal.recalc import find_soffice, recalc_copy
from verideal.store import FactStore
from verideal.xlsx_export import build

ROOT = Path(__file__).resolve().parent.parent
_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)
_SKIP_TONBO = pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")
H = lambda u, r: {"X-User": u, "X-Role": r}


@pytest.fixture()
def _fresh_app_state():
    appmod.STATE.clear()
    appmod.STATE.update({"session": Session(), "db_path": None})
    yield
    appmod.STATE.clear()
    appmod.STATE.update({"session": Session(), "db_path": None})


def _rec(rid: str, field: str, val: str, unit: str = "INR_mn", period: str = "FY2026",
         domain: str = "financial", doc_id: str = "DOC1", src: str = "rhp.pdf",
         tier: SourceTier = SourceTier.RHP) -> ExtractedFieldRecord:
    return ExtractedFieldRecord(
        record_id=rid,
        field_name=field,
        domain=domain,
        value=Decimal(val),
        unit=unit,
        period=period,
        source_file=src,
        document_id=doc_id,
        page_or_section="p.1",
        confidence=Decimal("0.95"),
        validation_status=ValidationStatus.EXTRACTED,
        source_tier=tier,
    )


def _store(recs: list[ExtractedFieldRecord]) -> FactStore:
    now = now_utc()
    docs = [
        DocumentRecord(
            document_id="DOC1", file_name="rhp.pdf", type="RHP", version_or_date="2026-12-01",
            source_owner="Issuer", confidentiality=Confidentiality.PUBLIC, checksum="0" * 64,
            ingestion_timestamp=now, source_tier=SourceTier.RHP,
        ),
        DocumentRecord(
            document_id="EXCH", file_name="nse_filing.pdf", type="Exchange Filing", version_or_date="2026-12-02",
            source_owner="Exchange", confidentiality=Confidentiality.PUBLIC, checksum="1" * 64,
            ingestion_timestamp=now, source_tier=SourceTier.OFFICIAL_FILING,
        ),
    ]
    return FactStore(docs, recs, now)


def _dummy_res(store: FactStore, metrics: list) -> dict:
    log = AuditLog()
    return {
        "store": store,
        "metrics": metrics,
        "exposure": [],
        "anchor": None,
        "anchor_metrics": [],
        "tests": [],
        "exceptions": [],
        "sections": [],
        "log": log,
        "workflow": Workflow(log),
        "policy": {"policy_version": "TEST", "policy_source": "test", "rules": [], "limits": []},
        "scenario": None,
        "template": {"label": "Mainboard IPO", "template_id": "MAINBOARD"},
        "conclusion": {"blocked": True, "text": "AUTOMATED CONCLUSION BLOCKED", "reasons": [], "note": ""},
        "badges": {"synthetic_inputs": False, "exposure_real": False},
        "valuation_basis": public_valuation_basis(resolve_valuation_price(store)),
    }


@_SKIP_TONBO
def test_slash_id_verify_and_correct_routes_and_favicon(_fresh_app_state):
    client = TestClient(appmod.app)
    fav = client.get("/favicon.ico")
    assert fav.status_code == 204

    st = client.get("/api/state", headers=H("checker_b", "CHECKER")).json()
    slash_recs = [f for f in st["fields"] if "/" in f["record_id"]]
    assert len(slash_recs) >= 6

    cin_rec = next(f for f in slash_recs if f["field_name"] == "cin" and f["document_id"] == "TONBO-RHP")
    rid = cin_rec["record_id"]
    assert "n/a" in rid

    # Raw slash path
    r_ver = client.post(
        f"/api/fields/{rid}/verify",
        data={"reason": "Verified CIN against RHP cover page"},
        headers=H("checker_b", "CHECKER"),
    )
    assert r_ver.status_code == 200 and r_ver.json()["ok"] is True

    # Percent-encoded slash path on another slash-ID record
    inc_rec = next(f for f in slash_recs if f["field_name"] == "incorporation_date" and f["document_id"] == "TONBO-RHP")
    enc_rid = quote(inc_rec["record_id"], safe="")
    r_cor = client.post(
        f"/api/fields/{enc_rid}/correct",
        data={"value": "December 23, 2003", "reason": "Confirmed exact date format from RHP"},
        headers=H("checker_b", "CHECKER"),
    )
    assert r_cor.status_code == 200 and r_cor.json()["ok"] is True

    st_after = client.get("/api/state", headers=H("checker_b", "CHECKER")).json()
    assert st_after["audit_valid"] is True
    cin_after = next(f for f in st_after["fields"] if f["record_id"] == rid)
    assert cin_after["validation_status"] == "VERIFIED"
    inc_after = next(f for f in st_after["fields"] if f["record_id"] == inc_rec["record_id"])
    assert inc_after["validation_status"] == "VERIFIED"
    assert inc_after["value"] == "December 23, 2003"
    assert inc_after["original_value"] == inc_rec["value"]


def test_icdr_price_band_extraction_and_placeholder_guards():
    doc = ParsedDocument(
        file_name="price_band.pdf",
        checksum="0" * 64,
        page_count=3,
        pages=[
            ParsedPage(
                pdf_page=1,
                printed_page=None,
                text="PUBLIC ISSUE OF EQUITY SHARES. Price Band: ₹ 665 to ₹ 700 per Equity Share of face value ₹2 each.",
                tables=[],
                method="TEXT_LAYER",
            ),
            ParsedPage(
                pdf_page=2,
                printed_page=None,
                text="Floor Price is ₹410 per Equity Share and Cap Price is ₹432 per Equity Share.",
                tables=[],
                method="TEXT_LAYER",
            ),
            ParsedPage(
                pdf_page=3,
                printed_page=None,
                text="Price Band: ₹ [●] to ₹ [●] per Equity Share. The Floor Price is 50 times the face value of ₹10 each.",
                tables=[],
                method="TEXT_LAYER",
            ),
        ],
    )
    cands = ICDRStandardExtractor().extract(doc)
    p1 = {(c.field_name, c.value, c.pdf_page) for c in cands if c.field_name.startswith("price_band_")}
    assert ("price_band_lower_inr", "665", 1) in p1
    assert ("price_band_upper_inr", "700", 1) in p1
    assert not any(c.pdf_page == 3 and c.field_name.startswith("price_band_") for c in cands)

    doc_fc = ParsedDocument(
        file_name="floor_cap.pdf",
        checksum="1" * 64,
        page_count=1,
        pages=[doc.pages[1]],
    )
    fc = {c.field_name: c.value for c in ICDRStandardExtractor().extract(doc_fc)}
    assert fc["price_band_lower_inr"] == "410"
    assert fc["price_band_upper_inr"] == "432"


def test_upper_price_band_normalization_and_lower_band_flag(tmp_path):
    store = _store([
        _rec("pb_lo", "price_band_lower_inr", "665", unit="INR", period="offer", domain="issue"),
        _rec("pb_hi", "price_band_upper_inr", "700", unit="INR", period="offer", domain="issue"),
        _rec("ip_exch", "issue_price", "665", unit="INR", period="offer", domain="issue", doc_id="EXCH", src="nse_filing.pdf", tier=SourceTier.OFFICIAL_FILING),
        _rec("shares", "post_issue_shares", "50000000", unit="shares", period="post-issue", domain="issue"),
        _rec("ofs", "offer_for_sale_shares", "10000000", unit="shares", period="offer", domain="issue"),
        _rec("rev", "revenue_from_operations", "5000", unit="INR_mn", period="FY2026"),
        _rec("ebitda", "ebitda", "1000", unit="INR_mn", period="FY2026"),
        _rec("debt", "total_borrowings", "500", unit="INR_mn", period="FY2026"),
        _rec("cash", "cash_and_cash_equivalents", "200", unit="INR_mn", period="FY2026"),
        _rec("eps", "eps_diluted", "14", unit="INR", period="FY2026"),
        _rec("nav", "nav_per_share", "140", unit="INR", period="FY2026"),
    ])
    vb = resolve_valuation_price(store)
    assert vb["valuation_price_basis"] == "upper_price_band"
    assert vb["price_inr"] == "700"
    assert vb["lower_band_flagged"] is True
    assert vb["lower_band_exchange_value"] == "665"
    assert "normalized" in vb["normalization_note"].lower()

    ms = {m.metric: m for m in run_metrics(store)}
    assert ms["post_issue_market_cap"].result == Decimal("35000")
    assert ms["issue_size_at_valuation_price"].result == Decimal("7000")
    assert ms["pe_at_issue_price_FY2026_diluted"].result == Decimal("50")
    assert ms["price_to_book_at_issue_FY2026"].result == Decimal("5")
    assert ms["price_to_sales_x"].result == Decimal("7")
    assert ms["enterprise_value_inr_mn"].result == Decimal("35300")
    assert ms["ev_to_ebitda_x"].result == Decimal("35.3")

    if find_soffice():
        wb_path = tmp_path / "upper_band.xlsx"
        build(_dummy_res(store, list(ms.values())), str(wb_path))
        rc = recalc_copy(wb_path, tmp_path / "rc")
        assert rc["ok"] and rc["errors"] == 0
        wb_v = load_workbook(rc["path"], data_only=True)
        ca_v = wb_v["Calculations"]
        assert [ca_v.cell(r, 9).value for r in range(2, ca_v.max_row + 1)] == ["MATCH"] * len(ms)


@_SKIP_TONBO
def test_tonbo_valuation_multiples_and_excel_reconciliation(tmp_path):
    res = run(demo_review=True)
    vb = res["valuation_basis"]
    assert vb["valuation_price_basis"] == "issue_price_verified"
    assert vb["lower_band_flagged"] is False
    assert vb["price_inr"] == "700.00"

    ms = {m.metric: m for m in res["metrics"]}
    q = lambda x: x.result.quantize(Decimal("0.01"))
    assert q(ms["pe_at_issue_price_FY2026_diluted"]) == Decimal("78.83")
    assert q(ms["price_to_book_at_issue_FY2026"]) == Decimal("7.25")
    assert q(ms["price_to_sales_x"]) == Decimal("11.06")
    assert ms["enterprise_value_inr_mn"].result == Decimal("40871.79")
    assert q(ms["ev_to_ebitda_x"]) == Decimal("39.07")

    if find_soffice():
        wb_path = tmp_path / "tonbo.xlsx"
        build(res, str(wb_path))
        rc = recalc_copy(wb_path, tmp_path / "rc")
        assert rc["ok"] and rc["errors"] == 0 and rc["formulas"] >= 170
        wb_v = load_workbook(rc["path"], data_only=True)
        ca_v = wb_v["Calculations"]
        assert [ca_v.cell(r, 9).value for r in range(2, ca_v.max_row + 1)] == ["MATCH"] * len(res["metrics"])
        ab_v = wb_v["Anchor Book"]
        ab_checks = [ab_v.cell(r, 4).value for r in range(2, ab_v.max_row + 1) if ab_v.cell(r, 4).value in ("MATCH", "MISMATCH")]
        assert ab_checks and set(ab_checks) == {"MATCH"}


def test_missing_debt_or_cash_guard_never_assumes_zero(tmp_path):
    base = [
        _rec("ip", "issue_price", "500", unit="INR", period="offer", domain="issue"),
        _rec("sh", "post_issue_shares", "10000000", unit="shares", period="post-issue", domain="issue"),
        _rec("rev", "revenue_from_operations", "2500", unit="INR_mn", period="FY2026"),
        _rec("ebitda", "ebitda", "500", unit="INR_mn", period="FY2026"),
    ]
    # Missing borrowings & cash: P/S computes, EV & EV/EBITDA stay cleanly uncomputed with audit note
    s_no_debt = _store(base + [_rec("cash", "cash_and_cash_equivalents", "100", unit="INR_mn", period="FY2026")])
    m1 = {m.metric: m for m in run_metrics(s_no_debt)}
    assert m1["price_to_sales_x"].exception_status == ExceptionStatus.OK
    assert m1["price_to_sales_x"].result == Decimal("2")
    assert m1["enterprise_value_inr_mn"].result is None
    assert m1["enterprise_value_inr_mn"].exception_status == ExceptionStatus.MISSING_INPUT
    assert "never assumed zero" in m1["enterprise_value_inr_mn"].note
    assert m1["ev_to_ebitda_x"].result is None
    assert m1["ev_to_ebitda_x"].exception_status == ExceptionStatus.MISSING_INPUT
    assert "total_borrowings@FY2026" in m1["ev_to_ebitda_x"].note

    # Missing cash: EV & EV/EBITDA stay cleanly uncomputed
    s_no_cash = _store(base + [_rec("debt", "total_borrowings", "300", unit="INR_mn", period="FY2026")])
    m2 = {m.metric: m for m in run_metrics(s_no_cash)}
    assert m2["ev_to_ebitda_x"].result is None
    assert m2["ev_to_ebitda_x"].exception_status == ExceptionStatus.MISSING_INPUT
    assert "cash_and_cash_equivalents@FY2026" in m2["ev_to_ebitda_x"].note

    # Negative EBITDA / zero revenue guards
    s_neg = _store([
        _rec("ip", "issue_price", "500", unit="INR", period="offer", domain="issue"),
        _rec("sh", "post_issue_shares", "10000000", unit="shares", period="post-issue", domain="issue"),
        _rec("rev", "revenue_from_operations", "0", unit="INR_mn", period="FY2026"),
        _rec("ebitda", "ebitda", "-50", unit="INR_mn", period="FY2026"),
        _rec("debt", "total_borrowings", "300", unit="INR_mn", period="FY2026"),
        _rec("cash", "cash_and_cash_equivalents", "100", unit="INR_mn", period="FY2026"),
    ])
    m3 = {m.metric: m for m in run_metrics(s_neg)}
    assert m3["price_to_sales_x"].exception_status == ExceptionStatus.DIVISION_BY_ZERO
    assert m3["ev_to_ebitda_x"].exception_status == ExceptionStatus.NEGATIVE_DENOMINATOR

    if find_soffice():
        wb_path = tmp_path / "missing_debt.xlsx"
        build(_dummy_res(s_no_debt, list(m1.values())), str(wb_path))
        rc = recalc_copy(wb_path, tmp_path / "rc")
        assert rc["ok"] and rc["errors"] == 0
        wb_v = load_workbook(rc["path"], data_only=True)
        ca_v = wb_v["Calculations"]
        assert [ca_v.cell(r, 9).value for r in range(2, ca_v.max_row + 1)] == ["MATCH"] * len(m1)


@_SKIP_TONBO
def test_api_state_exposes_valuation_basis_and_ipo_benchmarks(_fresh_app_state):
    client = TestClient(appmod.app)
    st = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    assert st["valuation_basis"]["valuation_price_basis"] == "issue_price_verified"
    assert st["readiness"]["formulas_note"].startswith("170 live Excel formulas")
    bms = st["ipo_benchmarks"]
    assert len(bms) == 9
    assert {b["key"] for b in bms} == {"tonbo", "tmc", "encube", "crystal", "travelstack", "apar", "carlsberg", "atomberg", "anjali"}
    assert all(b["wrong_values_accepted"] == 0 for b in bms)
    assert all(b["workbook_formula_errors"] == 0 for b in bms)
    assert all(b["rhp_filename"] and b["page_count"] for b in bms)


def test_icdr_extractor_has_zero_issuer_names():
    src = (ROOT / "verideal" / "icdr_extractor.py").read_text(encoding="utf-8").lower()
    for term in ("tonbo", "tmc", "encube", "crystal", "crop", "ethicals", "transformer",
                 "thermal", "defence", "pharma", "agro", "travelstack", "casa2", "inc42",
                 "apar", "carlsberg", "ncc", "crowns", "breweries"):
        assert not re.search(rf"\b{term}\b", src), f"unexpected issuer term: {term}"
