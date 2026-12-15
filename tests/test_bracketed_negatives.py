"""Unit tests for general bracketed-negative parsing and Ind AS 33 consolidated EPS labels."""
from __future__ import annotations

from decimal import Decimal

import pytest

from verideal.extraction import parse_number, to_records
from verideal.icdr_extractor import ICDRStandardExtractor
from verideal.models import SourceTier
from verideal.parsing import ParsedDocument, ParsedPage


def _doc(pages: list[str]) -> ParsedDocument:
    return ParsedDocument(
        file_name="synthetic_neg.pdf",
        checksum="0" * 64,
        page_count=len(pages),
        pages=[ParsedPage(pdf_page=i + 1, printed_page=None, text=t, tables=[], method="TEXT_LAYER")
               for i, t in enumerate(pages)],
    )


@pytest.mark.parametrize("raw,expected", [
    ("(3.09)", Decimal("-3.09")),
    ("(67.05%)", Decimal("-67.05")),
    ("(67.05)%", Decimal("-67.05")),
    ("( 1,488.81 )", Decimal("-1488.81")),
    ("₹(120.50)", Decimal("-120.50")),
    ("(₹120.50)", Decimal("-120.50")),
    ("₹ ( 120.50 )", Decimal("-120.50")),
    ("( ₹ 120.50 )", Decimal("-120.50")),
    ("(₹ 5)", Decimal("-5")),
    ("₹(5)", Decimal("-5")),
    ("Rs.(120.50)", Decimal("-120.50")),
    ("(Rs. 120.50)", Decimal("-120.50")),
    ("INR(120.50)", Decimal("-120.50")),
    ("(INR 120.50)", Decimal("-120.50")),
    ("–3.09", Decimal("-3.09")),
    ("—3.09", Decimal("-3.09")),
    ("−3.09", Decimal("-3.09")),
    ("-3.09", Decimal("-3.09")),
    ("– 67.05%", Decimal("-67.05")),
    ("5.86%", Decimal("5.86")),
    ("-₹3.09", Decimal("-3.09")),
    ("₹-3.09", Decimal("-3.09")),
])
def test_parse_number_supports_bracketed_negatives_and_dashes(raw, expected):
    assert parse_number(raw) == expected


@pytest.mark.parametrize("raw", [
    "(i)",
    "(a)",
    "(ii)",
    "(1)",
    "(2)",
    "(4)",
    "(12)",
    "(99)",
    "(2026)",
    "(2025)",
    "(1999)",
    "(-3.09)",
    "-",
    "NA",
    "",
])
def test_parse_number_rejects_footnotes_list_markers_and_years(raw):
    assert parse_number(raw) is None


def test_icdr_extracts_bracketed_ronw_pct_and_indas33_consolidated_eps():
    doc = _doc([
        "OTHER FINANCIAL INFORMATION Accounting Ratios (in ₹ million, unless otherwise stated) "
        "For the six month period ended September 30, 2026 September 30, 2025 "
        "March 31, 2026 March 31, 2025 March 31, 2024 "
        "Diluted profit/(loss) per equity share attributable to owners of the Holding Company [In ₹] (2) "
        "0.49 (1.49) (3.09) (2.62) (5.07) "
        "Return on net worth (%) (4) 5.86% (128.20%) (67.05%) (108.80%) (98.83%)",
        "OTHER FINANCIAL INFORMATION Accounting Ratios (in ₹ million, unless otherwise stated) "
        "For the Financial Year ended March 31, 2026 March 31, 2025 March 31, 2024 "
        "Diluted earnings per equity share attributable to owners of the Parent [In INR] "
        "₹(4.10) (₹2.05) –1.15 "
        "Return on net worth (%) (67.05)% (108.80)% –98.83%",
    ])
    cands = ICDRStandardExtractor().extract(doc)
    recs, rejected = to_records(cands, doc, "TEST-RHP", SourceTier.RHP, "TEST-RHP")
    assert not rejected
    by_fp = {(r.field_name, r.period): (r.value, r.unit) for r in recs}
    assert by_fp[("eps_diluted", "H1FY2027")] == (Decimal("0.49"), "INR")
    assert by_fp[("eps_diluted", "FY2026")] == (Decimal("-3.09"), "INR")
    assert by_fp[("eps_diluted", "FY2025")] == (Decimal("-2.62"), "INR")
    assert by_fp[("eps_diluted", "FY2024")] == (Decimal("-5.07"), "INR")
    assert by_fp[("ronw_reported", "H1FY2027")] == (Decimal("5.86"), "%")
    assert by_fp[("ronw_reported", "FY2026")] == (Decimal("-67.05"), "%")
    assert by_fp[("ronw_reported", "FY2025")] == (Decimal("-108.80"), "%")
    assert by_fp[("ronw_reported", "FY2024")] == (Decimal("-98.83"), "%")

    # Also verify the Parent + ₹(x) + (x)% + en-dash page directly
    doc2 = _doc([doc.pages[1].text])
    recs2, rej2 = to_records(ICDRStandardExtractor().extract(doc2), doc2, "TEST2", SourceTier.RHP, "TEST2")
    assert not rej2
    by_fp2 = {(r.field_name, r.period): (r.value, r.unit) for r in recs2}
    assert by_fp2[("eps_diluted", "FY2026")] == (Decimal("-4.10"), "INR")
    assert by_fp2[("eps_diluted", "FY2025")] == (Decimal("-2.05"), "INR")
    assert by_fp2[("eps_diluted", "FY2024")] == (Decimal("-1.15"), "INR")
    assert by_fp2[("ronw_reported", "FY2026")] == (Decimal("-67.05"), "%")
    assert by_fp2[("ronw_reported", "FY2024")] == (Decimal("-98.83"), "%")


def test_parse_number_and_icdr_ignore_footnotes_list_numbers_and_years():
    # Even in table mode, bracketed years must never parse as negative numbers
    assert parse_number("(2026)", allow_table_parens=True) is None
    assert parse_number("(1999)", allow_table_parens=True) is None
    assert parse_number("(i)", allow_table_parens=True) is None
    assert parse_number("(a)", allow_table_parens=True) is None

    # In a financial table, footnote markers (2) after the label and list numbers (1) before it are ignored
    doc = _doc([
        "OTHER FINANCIAL INFORMATION Accounting Ratios (in ₹ million, unless otherwise stated) "
        "For the Financial Year ended March 31, 2026 March 31, 2025 March 31, 2024 "
        "(1) Diluted earnings per equity share (in ₹) (2) 10.00 8.00 6.00 "
        "(2) Return on net worth (%) (4) 15.00% 12.00% 10.00%"
    ])
    recs, rejected = to_records(ICDRStandardExtractor().extract(doc), doc, "TEST3", SourceTier.RHP, "TEST3")
    assert not rejected
    by_fp = {(r.field_name, r.period): r.value for r in recs}
    assert by_fp[("eps_diluted", "FY2026")] == Decimal("10.00")
    assert by_fp[("ronw_reported", "FY2026")] == Decimal("15.00")
