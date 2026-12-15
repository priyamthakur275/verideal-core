"""Unit tests for loss-making issuer handling and zero cross-issuer leakage."""
from __future__ import annotations

from decimal import Decimal

from verideal.calc import run_metrics
from verideal.models import (
    Confidentiality,
    DocumentRecord,
    ExceptionStatus,
    ExtractedFieldRecord,
    SourceTier,
    ValidationStatus,
    now_utc,
)
from verideal.pipeline import Session
from verideal.store import FactStore


def _rec(rid: str, field: str, val: str, *, unit: str = "INR_mn", period: str = "FY2026", domain: str = "financial") -> ExtractedFieldRecord:
    return ExtractedFieldRecord(
        record_id=rid,
        field_name=field,
        domain=domain,
        value=Decimal(val),
        unit=unit,
        period=period,
        source_file="Issuer_RHP.pdf",
        document_id="ISSUER-RHP",
        page_or_section="p.438",
        confidence=Decimal("0.92"),
        validation_status=ValidationStatus.EXTRACTED,
        source_tier=SourceTier.RHP,
        basis="restated_consolidated",
        note=f"rule extractor; evidence: {field} {val}",
    )


def _store(recs: list[ExtractedFieldRecord]) -> FactStore:
    doc = DocumentRecord(
        document_id="ISSUER-RHP",
        file_name="Issuer_RHP.pdf",
        type="Red Herring Prospectus",
        version_or_date="2026-12-07",
        source_owner="Issuer",
        confidentiality=Confidentiality.PUBLIC,
        source_tier=SourceTier.RHP,
        checksum="0" * 64,
        ingestion_timestamp=now_utc(),
    )
    return FactStore([doc], recs, now_utc())


def test_loss_making_pe_without_price_is_negative_denominator():
    store = _store([_rec("eps1", "eps_diluted", "-3.09", unit="INR", period="FY2026")])
    metrics = {m.metric: m for m in run_metrics(store)}
    pe = metrics["pe_at_issue_price_FY2026_diluted"]
    assert pe.result is None
    assert pe.exception_status == ExceptionStatus.NEGATIVE_DENOMINATOR
    assert "not meaningful: loss-making" in pe.note
    assert "Policy checks" in pe.note


def test_loss_making_pe_and_ev_ebitda_with_price_never_emit_negative_multiple():
    store = _store([
        _rec("ip", "issue_price", "500", unit="INR", period="offer", domain="issue"),
        _rec("sh", "post_issue_shares", "10000000", unit="shares", period="post-issue", domain="issue"),
        _rec("eps", "eps_diluted", "-3.09", unit="INR", period="FY2026"),
        _rec("eb", "ebitda", "-330.04", unit="INR_mn", period="FY2026"),
        _rec("debt", "total_borrowings", "300", unit="INR_mn", period="FY2026"),
        _rec("cash", "cash_and_cash_equivalents", "100", unit="INR_mn", period="FY2026"),
    ])
    metrics = {m.metric: m for m in run_metrics(store)}
    pe = metrics["pe_at_issue_price_FY2026_diluted"]
    ev = metrics["ev_to_ebitda_x"]
    assert pe.result is None and pe.exception_status == ExceptionStatus.NEGATIVE_DENOMINATOR
    assert "not meaningful: loss-making" in pe.note
    assert ev.result is None and ev.exception_status == ExceptionStatus.NEGATIVE_DENOMINATOR
    assert "not meaningful: loss-making" in ev.note


def test_ic_note_and_policy_have_no_tonbo_leak_for_loss_making_issuer():
    s = Session(template="mainboard", scenario_on=True, reference=False, filings=False)
    s.store = _store([
        _rec("eps", "eps_diluted", "-3.09", unit="INR", period="FY2026"),
        _rec("pat24", "restated_profit", "-1990.80", unit="INR_mn", period="FY2024"),
        _rec("pat25", "restated_profit", "-1174.05", unit="INR_mn", period="FY2025"),
        _rec("pat26", "restated_profit", "-1488.81", unit="INR_mn", period="FY2026"),
    ])
    s.recompute()
    val_sec = next(sec for sec in s.sections if sec.section_name == "Valuation")
    pe_line = next(c for c in val_sec.calculated_facts if "pe_at_issue_price_FY2026_diluted" in c)
    assert "not meaningful: loss-making" in pe_line
    r6 = next(t for t in s.tests if t.rule == "R6_CONCENTRATION")
    assert "tonbo" not in r6.system_note.lower()
