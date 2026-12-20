"""Task 5: the IPO Working uses live Excel formulas and every formula reconciles with the Decimal engine.
Uses the portable LibreOffice recalculation in verideal/recalc.py; skipped only if LibreOffice is not installed."""
import pytest
from openpyxl import load_workbook

from verideal.pipeline import FILINGS, REAL_FILINGS, run
from verideal.recalc import find_soffice, recalc_copy
from verideal.xlsx_export import build

_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed (see scripts/verify_setup.py)")
@pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")
def test_formulas_recalculate_and_match_engine(tmp_path):
    p = tmp_path / "w.xlsx"
    build(run(), str(p))
    rc = recalc_copy(p, tmp_path / "rc")
    assert rc["ok"] and rc["errors"] == 0 and rc["formulas"] > 100
    wb_f, wb_v = load_workbook(p), load_workbook(rc["path"], data_only=True)
    ca_f, ca_v = wb_f["Calculations"], wb_v["Calculations"]
    rows = range(2, ca_f.max_row + 1)
    assert all(str(ca_f.cell(r, 2).value).startswith("=") for r in rows)          # live formulas, not numbers
    assert [ca_v.cell(r, 9).value for r in rows] == ["MATCH"] * len(rows)          # 100% reconciliation
    ab = wb_v["Anchor Book"]
    recon = [ab.cell(r, 4).value for r in range(2, ab.max_row + 1) if ab.cell(r, 4).value in ("MATCH", "MISMATCH")]
    assert recon and set(recon) == {"MATCH"}


def test_original_workbook_is_never_modified_by_recalc(tmp_path):
    p = tmp_path / "w.xlsx"
    build(run(), str(p))
    before = p.read_bytes()
    if find_soffice():
        recalc_copy(p, tmp_path / "rc")
    assert p.read_bytes() == before
