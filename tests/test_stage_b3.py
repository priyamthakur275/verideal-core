"""Stage B3 unit tests for the 4 generic SEBI / Ind-AS fixes (zero issuer names)."""
from __future__ import annotations

import re
from pathlib import Path

from verideal.extraction import ObjectsOfIssueExtractor, RuleExtractor, SequenceExtractor, page_periods
from verideal.icdr_extractor import ICDRStandardExtractor
from verideal.parsing import ParsedDocument, ParsedPage

ROOT = Path(__file__).resolve().parent.parent


def _doc(pages: list[str]) -> ParsedDocument:
    return ParsedDocument(
        file_name="synthetic_b3.pdf",
        checksum="0" * 64,
        page_count=len(pages),
        pages=[ParsedPage(pdf_page=i + 1, printed_page=None, text=t, tables=[], method="TEXT_LAYER")
               for i, t in enumerate(pages)],
    )


def test_fix1_sequence_note_jv_reclassification_guard_and_stub_periods():
    # Generalized interim stubs beyond June 30
    assert page_periods("For the six month period ended September 30, 2026 September 30, 2025 March 31, 2026 March 31, 2025 March 31, 2024") == [
        "H1FY2027", "H1FY2026", "FY2026", "FY2025", "FY2024"
    ]
    assert page_periods("For H1 FY27 and Fiscals ended March 31, 2026 March 31, 2025 March 31, 2024") == [
        "H1FY2027", "FY2026", "FY2025", "FY2024"
    ]
    assert page_periods("For 9M FY26 and Fiscals ended March 31, 2025 March 31, 2024 March 31, 2023") == [
        "9MFY2026", "FY2025", "FY2024", "FY2023"
    ]

    # Note-level JV / associate summary and reclassification pages must be skipped by SequenceExtractor & ICDR
    doc = _doc([
        "SUMMARY OF RESTATED CONSOLIDATED STATEMENT OF PROFIT AND LOSS (in ₹ million) "
        "Particulars For the six month period ended September 30, 2026 September 30, 2025 March 31, 2026 March 31, 2025 March 31, 2024 "
        "Revenue from operations 54,964.62 44,666.55 87,087.90 89,064.95 79,424.91 "
        "Total income (I) 55,433.76 45,275.60 88,149.60 90,181.46 80,225.42",
        "48 Investment accounted for using equity method (Rupees in million) "
        "Interest in Joint venture Alpha Closures Pvt Ltd "
        "Summarised Restated Consolidated Statement of Profit and Loss "
        "As at September 30, 2026 September 30, 2025 March 31, 2026 March 31, 2025 March 31, 2024 "
        "Total Income 598.02 505.99 988.05 910.00 800.00",
        "Annexure V - Notes forming part of Restated Consolidated Financial Information "
        "As at and For the year ended March 31, 2025 March 31, 2024 March 31, 2023 "
        "Revised amount Previously reported audited amount Change in amount "
        "Revenue from Operations 89,064.95 89,388.53 (323.58)",
    ])
    seq = SequenceExtractor().extract(doc)
    assert all(c.pdf_page == 1 for c in seq)
    icdr = ICDRStandardExtractor().extract(doc)
    assert all(c.pdf_page == 1 for c in icdr)

    # When SequenceExtractor hits a non-₹-million page (unit=UNKNOWN), ICDR consolidated statement supersedes it
    doc_unknown_override = _doc([
        "Key Financial Metrics As at March 31, 2026 March 31, 2025 March 31, 2024 "
        "Revenue from operations 111.11 222.22 333.33",
        "RESTATED CONSOLIDATED STATEMENT OF PROFIT AND LOSS (in ₹ million) "
        "For the fiscal ended March 31, 2026 March 31, 2025 March 31, 2024 "
        "Revenue from operations 5,000.00 4,500.00 4,000.00",
    ])
    cands = RuleExtractor().extract(doc_unknown_override)
    rev_26 = [c for c in cands if c.field_name == "revenue_from_operations" and c.period == "FY2026"]
    assert len(rev_26) == 1
    assert rev_26[0].value == "5,000.00" and rev_26[0].unit == "INR_mn"


def test_fix2_indas_profit_plus_formula_and_diluted_eps_parent_unit():
    doc = _doc([
        "SUMMARY OF RESTATED CONSOLIDATED STATEMENT OF PROFIT AND LOSS (in ₹ million) "
        "For the six month period ended September 30, 2026 September 30, 2025 March 31, 2026 March 31, 2025 March 31, 2024 "
        "Restated profit for the period/year (VII + VIII = IX) 3,063.87 2,907.58 5,345.07 4,379.43 3,210.25",
        "OTHER FINANCIAL INFORMATION Restated Accounting Ratios (in ₹ million, unless otherwise stated) "
        "Six month period ended September 30, 2026 September 30, 2025 Fiscal ended March 31, 2026 Fiscal ended March 31, 2025 Fiscal ended March 31, 2024 "
        "Restated earnings per Equity Share (in ₹) "
        "- Basic (1) 5.32* 5.05* 9.28 7.60 5.57 "
        "- Diluted (2) 5.32* 3.54* 6.75 5.44 3.91",
    ])
    got = {(c.field_name, c.period): (c.value, c.unit) for c in ICDRStandardExtractor().extract(doc)}
    assert got[("restated_profit", "H1FY2027")] == ("3,063.87", "INR_mn")
    assert got[("restated_profit", "FY2026")] == ("5,345.07", "INR_mn")
    assert got[("restated_profit", "FY2024")] == ("3,210.25", "INR_mn")
    assert got[("eps_diluted", "FY2026")] == ("6.75", "INR")
    assert got[("eps_diluted", "H1FY2027")] == ("5.32", "INR")


def test_fix3_singular_statement_of_cash_flow_split_page():
    doc = _doc([
        "SUMMARY OF RESTATED CONSOLIDATED STATEMENT OF CASH FLOW (in ₹ million, except as otherwise stated) "
        "For the six month period ended September 30, 2026 September 30, 2025 March 31, 2026 March 31, 2025 March 31, 2024 "
        "Net cash inflow from operating activities (A) 6,215.28 4,170.12 3,011.53 4,820.55 1,670.53",
        "Cash flows from financing activities (C) (65.82) (47.72) (6,702.04) (116.61) (78.21) "
        "Cash and cash equivalents at the end of the period/year 103.89 102.31 1,011.16 706.32 1,523.63",
    ])
    got = {(c.field_name, c.period): (c.value, c.unit) for c in ICDRStandardExtractor().extract(doc)}
    assert got[("operating_cash_flow", "FY2026")] == ("3,011.53", "INR_mn")
    assert got[("cash_and_cash_equivalents", "FY2026")] == ("1,011.16", "INR_mn")
    assert got[("cash_and_cash_equivalents", "H1FY2027")] == ("103.89", "INR_mn")


def test_fix4_pure_ofs_without_entirely_and_mixed_offer_guard():
    pure_ofs_doc = _doc([
        "OBJECTS OF THE OFFER "
        "The objects of the Offer are to (i) achieve the benefits of listing; and "
        "(ii) carry out the Offer for Sale of up to 86,418,887 Equity Shares of face value of ₹1 each aggregating to ₹[●] million by the Promoter Selling Shareholder. "
        "Our Company will not receive any proceeds from the Offer. "
        "Utilisation of the Offer Proceeds by the Promoter Selling Shareholder: "
        "Our Company will not receive any proceeds from the Offer and all the Offer Proceeds will be received by the Promoter Selling Shareholder."
    ])
    icdr = {c.field_name: c.value for c in ICDRStandardExtractor().extract(pure_ofs_doc)}
    obj = {c.field_name: c.value for c in ObjectsOfIssueExtractor().extract(pure_ofs_doc)}
    assert icdr["fresh_issue_amount"] == "0"
    assert obj["fresh_issue_amount"] == "0"

    mixed_offer_doc = _doc([
        "OBJECTS OF THE OFFER "
        "The Offer comprises a Fresh Issue aggregating up to ₹ 3,550.00 million and an Offer for Sale by the Selling Shareholders. "
        "Our Company will not receive any proceeds from the Offer for Sale portion of the Offer."
    ])
    icdr_mixed = {c.field_name: c.value for c in ICDRStandardExtractor().extract(mixed_offer_doc)}
    obj_mixed = {c.field_name: c.value for c in ObjectsOfIssueExtractor().extract(mixed_offer_doc)}
    assert icdr_mixed.get("fresh_issue_amount") != "0"
    assert obj_mixed.get("fresh_issue_amount") != "0"


def test_zero_issuer_names_in_extractors():
    icdr_forbidden = (
        "tonbo", "tmc", "encube", "crystal", "crop", "ethicals", "transformer",
        "thermal", "defence", "pharma", "agro", "travelstack", "casa2", "inc42",
        "apar", "carlsberg", "ncc", "crowns", "breweries", "beer", "alcobev",
    )
    icdr_src = (ROOT / "verideal" / "icdr_extractor.py").read_text(encoding="utf-8").lower()
    for term in icdr_forbidden:
        assert not re.search(rf"\b{term}\b", icdr_src), f"verideal/icdr_extractor.py contains issuer term: {term}"

    # extraction.py must also have zero non-Tonbo-legacy or Carlsberg/other-issuer terms
    ext_forbidden = (
        "tonbo", "tmc", "encube", "crystal", "crop", "ethicals", "transformer",
        "pharma", "agro", "travelstack", "casa2",
        "apar", "carlsberg", "ncc", "crowns", "breweries", "beer", "alcobev",
    )
    ext_src = (ROOT / "verideal" / "extraction.py").read_text(encoding="utf-8").lower()
    for term in ext_forbidden:
        assert not re.search(rf"\b{term}\b", ext_src), f"verideal/extraction.py contains issuer term: {term}"
