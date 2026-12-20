"""Tests for DRHP (Aug 2026) -> RHP (Oct 2026) cross-version diff (`verideal/diff.py` & `/api/version-diff`)."""
from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from verideal import app as appmod
from verideal.diff import compute_version_diff
from verideal.models import Confidentiality, DocumentRecord, ExtractedFieldRecord, SourceTier, ValidationStatus, now_utc
from verideal.pipeline import FILINGS, REAL_FILINGS, Session
from verideal.store import FactStore

_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)
_SKIP_TONBO = pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")


@_SKIP_TONBO
def test_tonbo_drhp_to_rhp_diff_detects_ofs_cut_q1_loss_and_unchanged_restated_figures():
    s = Session()
    diff = compute_version_diff(s.store)

    assert diff["available"] is True
    assert diff["earlier_document"]["document_id"] == "TONBO-DAP-2026-08"
    assert diff["later_document"]["document_id"] == "TONBO-RHP"

    by_key = {(r["field_name"], r["period"]): r for r in diff["rows"]}

    # 1. Offer for Sale reduced from 18,085,246 -> 12,174,046 shares (-32.69%)
    ofs = by_key[("offer_for_sale_shares", "offer")]
    assert ofs["status"] == "CHANGED"
    assert ofs["earlier_value"] == "18085246"
    assert ofs["later_value"] == "12174046"
    assert ofs["delta_abs"] == "-5,911,200"
    assert abs(ofs["delta_pct"] - (-32.69)) <= 0.01
    assert "p.139 (printed 134)" in ofs["later_page"]

    # 2. Q1FY2027 interim restated financials added in Oct 2026 RHP
    q1_pat = by_key[("restated_profit", "Q1FY2027")]
    assert q1_pat["status"] == "NEW_PERIOD"
    assert q1_pat["earlier_value"] is None
    assert q1_pat["later_value"] == "-177.37"
    assert "loss" in q1_pat["delta"].lower()
    assert "(printed 258)" in q1_pat["later_page"]

    q1_rev = by_key[("revenue_from_operations", "Q1FY2027")]
    assert q1_rev["status"] == "NEW_PERIOD"
    assert q1_rev["later_value"] == "360.08"

    # 3. Historical restated FY2024-FY2026 figures remain UNCHANGED across DRHP and RHP
    for period, expected_rev, expected_pat in [
        ("FY2024", "4281.89", "685.43"),
        ("FY2025", "4690.80", "727.57"),
        ("FY2026", "3626.48", "508.80"),
    ]:
        rev_row = by_key[("revenue_from_operations", period)]
        pat_row = by_key[("restated_profit", period)]
        assert rev_row["status"] == "UNCHANGED" and rev_row["later_value"] == expected_rev
        assert pat_row["status"] == "UNCHANGED" and pat_row["later_value"] == expected_pat

    assert diff["counts"]["CHANGED"] >= 1
    assert diff["counts"]["NEW_PERIOD"] >= 5
    assert diff["counts"]["UNCHANGED"] >= 10


@_SKIP_TONBO
def test_version_diff_api_requires_auth_and_returns_structured_rows():
    appmod.reload_state()
    c = TestClient(appmod.app)
    assert c.get("/api/version-diff").status_code == 401

    r = c.get("/api/version-diff", headers={"X-User": "analyst_a", "X-Role": "VIEWER"})
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True
    assert body["rows"][0]["status"] == "CHANGED"  # CHANGED sorted to top for instant reviewer visibility
    assert body["rows"][0]["field_name"] == "offer_for_sale_shares"


def test_version_diff_gracefully_handles_single_filing_store():
    t0 = now_utc()
    d1 = DocumentRecord(
        document_id="ONLY-1", file_name="rhp.pdf", type="RHP", version_or_date="2026-10-10",
        source_owner="Issuer", confidentiality=Confidentiality.PUBLIC, checksum="abc",
        ingestion_timestamp=t0, source_tier=SourceTier.RHP,
    )
    rec = ExtractedFieldRecord(
        record_id="r1", field_name="lot_size", domain="issue", value=Decimal("21"), unit="shares",
        period="offer", source_file="rhp.pdf", document_id="ONLY-1", page_or_section="p.1",
        confidence=Decimal("0.9"), validation_status=ValidationStatus.EXTRACTED, source_tier=SourceTier.RHP,
    )
    st = FactStore([d1], [rec], t0)
    diff = compute_version_diff(st)
    assert diff["available"] is False and diff["rows"] == []
