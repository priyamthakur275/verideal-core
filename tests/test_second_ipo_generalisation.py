"""Generalisation beyond Tonbo: the issuer-agnostic ICDR layer and a second real IPO (TMC Transformers, RHP 27 Nov 2026)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verideal.icdr_extractor import ICDRStandardExtractor, header_periods  # noqa: E402
from verideal.parsing import ParsedDocument, ParsedPage  # noqa: E402
from verideal.recalc import find_soffice  # noqa: E402

TMC_RHP = ROOT / "data" / "second_ipo" / "TMC_Transformers_RHP_2026-11-27.pdf"
TMC_AP = ROOT / "data" / "second_ipo" / "TMC_Transformers_Abridged_Prospectus_2026-11.pdf"
GOLD = ROOT / "bench" / "gold_set_second_ipo_v1.json"


@pytest.mark.parametrize("header,expected", [
    ("For the three months period ended on Fiscals June 30, 2026 2026 2025 2024 I. Revenue",
     ["Q1FY2027", "FY2026", "FY2025", "FY2024"]),
    ("For the three months ended June 30, 2026* Fiscal 2026 Fiscal 2025 Fiscal 2024",
     ["Q1FY2027", "FY2026", "FY2025", "FY2024"]),
    ("As at and for the Fiscal ended March 31, 2026 March 31, 2025 March 31, 2024",
     ["FY2026", "FY2025", "FY2024"]),
    ("For the six months ended September 30, 2026 Fiscal 2026 Fiscal 2025 Fiscal 2024",
     ["H1FY2027", "FY2026", "FY2025", "FY2024"]),
    ("30 June 2026 31 March 2026 31 March 2025 31 March 2024",
     ["Q1FY2027", "FY2026", "FY2025", "FY2024"]),
])
def test_header_periods_cover_common_rhp_layouts(header, expected):
    assert header_periods(header) == expected


def test_icdr_layer_has_no_issuer_specific_terms():
    src = (ROOT / "verideal" / "icdr_extractor.py").read_text(encoding="utf-8").lower()
    for term in ("tonbo", "tmc", "encube", "crystal", "crop", "ethicals", "transformer",
                 "thermal", "defence", "pharma", "agro", "travelstack", "casa2", "inc42"):
        assert not re.search(rf"\b{term}\b", src), term


def _doc_from_pages(texts: list[str]) -> ParsedDocument:
    pages = [ParsedPage(pdf_page=i + 1, printed_page=None, text=t, tables=[], method="TEXT_LAYER")
             for i, t in enumerate(texts)]
    return ParsedDocument(file_name="synthetic.pdf", checksum="0" * 64, page_count=len(pages), pages=pages)


def test_icdr_footnote_markers_and_negative_single_digit():
    doc = _doc_from_pages([
        "OTHER FINANCIAL INFORMATION Restated Accounting Ratios (₹ in million, unless otherwise stated) "
        "As at and for the three months ended June 30, 2026 March 31, 2026 March 31, 2025 March 31, 2024 "
        "EBITDA (in ₹ million) (5) 2,417.76 4,562.29 3,152.76 2,090.61 "
        "Diluted earnings per Equity Share (in ₹)^(2) 9.72 11.06^(1) 9.37 7.02 "
        "Return on Net Worth (RoNW) (in %)(3) 6.25 7.14 7.46 5.99 "
        "Restated Profit for the year (5) 100.00 200.00 300.00"
    ])
    got = {(c.field_name, c.period): (c.value, c.unit) for c in ICDRStandardExtractor().extract(doc)}
    assert got[("ebitda", "FY2026")] == ("4,562.29", "INR_mn")
    assert got[("eps_diluted", "FY2026")] == ("11.06", "INR")
    assert got[("ronw_reported", "FY2026")] == ("7.14", "%")
    assert got[("restated_profit", "Q1FY2027")] == ("(5)", "INR_mn")


def test_icdr_profit_variant_and_two_page_split_cashflow():
    doc = _doc_from_pages([
        "RESTATED STANDALONE STATEMENT OF PROFIT AND LOSS (₹ in million) "
        "For the three months ended June 30, 2026 March 31, 2026 March 31, 2025 March 31, 2024 "
        "Profit for the period/ year 1,357.83 1,449.14 1,183.92 872.37",
        "SUMMARY OF RESTATED CONSOLIDATED STATEMENT OF CASH FLOWS (₹ in million) "
        "For the three months ended June 30, 2026 As at March 31, 2026 As at March 31, 2025 As at March 31, 2024 "
        "Cash flows from operating activities 100.00 200.00 300.00 400.00",
        "other liabilities 10.00 20.00 30.00 40.00 "
        "Net cash flow from operating activities (A) 434.68 2,564.15 3,830.29 3,377.87",
    ])
    got = {(c.field_name, c.period): (c.value, c.unit) for c in ICDRStandardExtractor().extract(doc)}
    assert got[("restated_profit", "Q1FY2027")] == ("1,357.83", "INR_mn")
    assert got[("restated_profit", "FY2026")] == ("1,449.14", "INR_mn")
    assert got[("operating_cash_flow", "Q1FY2027")] == ("434.68", "INR_mn")
    assert got[("operating_cash_flow", "FY2026")] == ("2,564.15", "INR_mn")


def test_icdr_cover_wording_variants_and_blank_fresh_issue_guard():
    doc = _doc_from_pages([
        "PROMOTERS OF OUR COMPANY: ALPHA BETA AND GAMMA TRUST "
        "INITIAL PUBLIC OFFERING OF [●] EQUITY SHARES OF FACE VALUE OF ₹ 10 EACH "
        "THE OFFER COMPRISES A FRESH ISSUE OF [●] EQUITY SHARES OF FACE VALUE OF ₹ 10 BY OUR COMPANY "
        "AGGREGATING UP TO ₹ 3,550.03 MILLION AND AN OFFER FOR SALE OF 1,000,000 EQUITY SHARES AGGREGATING UP TO ₹ 9,999.00 MILLION. "
        "DETAILS OF OFFER TO THE PUBLIC"
    ])
    got = {c.field_name: c.value for c in ICDRStandardExtractor().extract(doc)}
    assert got["promoters"] == "ALPHA BETA AND GAMMA TRUST"
    assert got["face_value"] == "10"
    assert got["fresh_issue_amount"] == "3,550.03"

    blank_fresh = _doc_from_pages([
        "THE OFFER COMPRISES A FRESH ISSUE OF [●] EQUITY SHARES AGGREGATING UP TO ₹ [●] MILLION "
        "AND AN OFFER FOR SALE OF 1,000,000 EQUITY SHARES AGGREGATING UP TO ₹ 9,999.00 MILLION."
    ])
    got_blank = {c.field_name: c.value for c in ICDRStandardExtractor().extract(blank_fresh)}
    assert "fresh_issue_amount" not in got_blank


def test_gold_set_is_hand_verified_and_spans_domains():
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    assert 15 <= len(gold["fields"]) <= 20
    assert len({f["domain"] for f in gold["fields"]}) >= 5
    assert all(f["source_document_id"] == "TMC-RHP" and f["pdf_page"] for f in gold["fields"])


@pytest.mark.skipif(not TMC_RHP.exists(), reason="TMC Transformers RHP not present")
def test_second_real_ipo_unmodified_pipeline(tmp_path):
    from eval_second_ipo import run

    r = run(str(GOLD), str(TMC_RHP), str(TMC_AP) if TMC_AP.exists() else None, str(tmp_path))
    assert r["extraction"]["scored_fields"] == 20
    assert r["extraction"]["matched"] == 20, [g for g in r["gold_rows"] if g["result"] != "MATCH"]
    assert r["extraction"]["verbatim_quote_pct"] == 100.0
    assert r["conclusion_blocked"] is True
    if find_soffice():
        assert r["numerical"]["workbook_formula_errors"] == 0
        assert r["numerical"]["numerical_accuracy_pct"] == 100.0
