"""Tests for AU Bank Phase 4 onboarding pipeline (Option 2 — clearly labelled synthetic test fixtures only).

Verifies:
  1. Default resolution to data/au_internal/ with fallback to data/au/.
  2. All 8 AU metadata fields and auto-classification across all 7 package roles.
  3. Multi-page eng+hin Tesseract OCR on scanned PDFs with PDF-point word bounding boxes,
     ProofGraph Cropped Box View rendering, and <= 0.85 confidence cap.
  4. Separate Financial Express (EN) and Jansatta (HI) scanned price-band ads cross-checking:
     AGREE -> EXTRACTED (<= 0.85), MISMATCH -> CONFLICT + CONFLICTING_VALUE exception.
  5. Deterministic Python Decimal CME-book loader across CSV, XLSX, and PDF table formats.
  6. One-command onboarding retiring PENDING/SYNTHETIC badges across Session, Excel, Word IC Note,
     Exception Report, and FastAPI /api/state while keeping automated conclusion BLOCKED for human review.
  7. Negative tests proving PENDING/SYNTHETIC badges NEVER disappear on synthetic, forged, incomplete,
     outside-au_internal, or SHA-tampered inputs.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import day1_onboard  # noqa: E402
from tests.fixtures.make_bilingual_scan import _pick_fonts  # noqa: E402
from verideal import app as appmod  # noqa: E402
from verideal import au_ocr, au_package as pkg, cme_book, policy_updater  # noqa: E402
from verideal.au_package import DATA, METADATA_FIELDS, Provenance, Role  # noqa: E402
from verideal.ic_note import render_docx  # noqa: E402
from verideal.models import ExceptionCategory, ValidationStatus  # noqa: E402
from verideal.parsing import find_ocr_rects, parse_pdf, render_page_png  # noqa: E402
from verideal.pipeline import Session, exception_report_md  # noqa: E402
from verideal.xlsx_export import build as build_xlsx  # noqa: E402


# ---------------- synthetic image-only PDF builders (no text layer -> forces OCR) ----------------
def _render_lines_image(lines: list[tuple[str, int]], width: int = 1500, height: int = 980) -> Image.Image:
    reg, bold = _pick_fonts()
    font_path = bold or reg
    img = Image.new("L", (width, height), 242)
    draw = ImageDraw.Draw(img)
    y = 50
    for text, size in lines:
        if font_path:
            f = ImageFont.truetype(font_path, size, layout_engine=ImageFont.Layout.RAQM)
        else:
            f = ImageFont.load_default()
        draw.text((65, y), text, fill=20, font=f)
        y += int(size * 1.9)
    return img


def _make_scanned_pdf(path: Path, pages_lines: list[list[tuple[str, int]]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    w_pt, h_pt = A4
    draw_w = w_pt - 60
    for page_lines in pages_lines:
        img = _render_lines_image(page_lines)
        draw_h = draw_w * (img.height / img.width)
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "PNG")
        c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), 30, h_pt - 40 - draw_h, width=draw_w, height=draw_h)
        c.showPage()
    c.save()
    return path


def _build_synthetic_policy_scan(path: Path) -> Path:
    """3-page scanned image-only policy fixture containing all 10 clauses + SME rule (no text layer)."""
    p1 = [
        ("SYNTHETIC TEST INVESTMENT POLICY EXTRACT (NOT AU DATA)", 30),
        ("Policy Version: TEST-POL-2026-V1", 28),
        ("Clause 2.1 Minimum Credit Rating: External credit rating >= BBB- with Stable outlook.", 26),
        ("Clause 2.2 Post-Issue Market Cap: Post-issue market cap >= Rs 2,000 crore at issue price.", 26),
        ("Clause 2.3 Profitability Track Record: Profit in each of the preceding 3 financial years.", 26),
        ("Page 1", 22),
    ]
    p2 = [
        ("SYNTHETIC TEST INVESTMENT POLICY EXTRACT - PAGE 2", 28),
        ("Clause 3.1 Post-Issue Free Float: Post-issue free float >= 10% of equity.", 26),
        ("Clause 3.2 Bank Holding Cap: Bank holding < 1% of post-issue equity.", 26),
        ("Clause 3.3 Group Concentration: Industry/group allotment concentration <= Rs 50 crore.", 26),
        ("Clause 3.4 Stop-Loss Rule: 5% stop-loss from acquisition price.", 26),
        ("Page 2", 22),
    ]
    p3 = [
        ("SYNTHETIC TEST INVESTMENT POLICY EXTRACT - PAGE 3", 28),
        ("Clause 4.1 Single Issuer Limit: Single issuer prudential limit per CME book.", 26),
        ("Clause 4.2 Annual IPO Limit: Annual IPO investment limit across primary market issues.", 26),
        ("Clause 4.3 Capital Market Exposure: Aggregate CME limit per RBI prudential ceiling.", 26),
        ("Clause 5.1 SME IPO Eligibility: SME IPO on NSE Emerge or BSE SME is permitted subject to prior IC approval.", 26),
        ("Page 3", 22),
    ]
    return _make_scanned_pdf(path, [p1, p2, p3])


def _build_ad_en(path: Path, lower: int = 410, upper: int = 432, lot: int = 34) -> Path:
    return _make_scanned_pdf(path, [[
        ("SYNTHETIC FINANCIAL EXPRESS PRICE BAND NOTICE", 30),
        ("SYNTHETIC TEST OPTICS LIMITED", 32),
        (f"PRICE BAND: Rs {lower} to Rs {upper} per Equity Share", 32),
        (f"Bid Lot: {lot} Equity Shares and in multiples thereof", 30),
        ("Dated: October 12, 2026", 26),
    ]])


def _build_ad_hi(path: Path, lower: int = 410, upper: int = 432, lot: int = 34) -> Path:
    return _make_scanned_pdf(path, [[
        ("जनसत्ता कृत्रिम परीक्षण विज्ञापन", 32),
        ("सिंथेटिक टेस्ट ऑप्टिक्स लिमिटेड", 32),
        (f"मूल्य दायरा: ₹{lower} से ₹{upper} प्रति इक्विटी शेयर", 34),
        (f"न्यूनतम बोली: {lot} इक्विटी शेयर", 32),
        ("दिनांक: 12 अक्टूबर 2026", 28),
    ]])


def _write_cme_csv(path: Path, *, prop: str = "100", ind_used: str = "150", issuer_used: str = "0",
                   annual_used: str = "3800", cme_used: str = "17500") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["SYNTHETIC TEST CME SUMMARY", "As on 30-Sep-2026"])
        w.writerow(["Category", "Limit (Rs mn)", "Utilised (Rs mn)"])
        w.writerow(["Issuer Limit", "250", issuer_used])
        w.writerow(["Annual IPO Limit", "5000", annual_used])
        w.writerow(["Capital Market Exposure (CME)", "20000", cme_used])
        w.writerow(["Industry/Group Concentration", "500", ind_used])
        w.writerow(["Proposed Investment", prop, ""])
        w.writerow(["Acquisition Price", "700", ""])
        w.writerow(["Industry Group", "Defence electronics", ""])
    return path


def _write_cme_xlsx(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CME_Summary"
    ws.append(["SYNTHETIC TEST CME SUMMARY (Rs cr)", "As on 30-Sep-2026"])
    ws.append(["Limit Name", "Limit (Rs cr)", "Utilised (Rs cr)"])
    ws.append(["Single Issuer Limit", 25, 0])                 # 250 mn, 0 mn
    ws.append(["Annual IPO Limit", 500, 380])                 # 5000 mn, 3800 mn
    ws.append(["Capital Market Exposure", 2000, 1750])        # 20000 mn, 17500 mn
    ws.append(["Industry/Group Exposure", 50, 15])            # 500 mn, 150 mn
    ws.append(["Proposed Investment (Rs cr)", 10, ""])        # 100 mn
    ws.append(["Acquisition Price", 700, ""])
    ws.append(["Industry Group", "Defence electronics", ""])
    wb.save(path)
    return path


def _write_cme_pdf(path: Path) -> Path:
    from reportlab.platypus import SimpleDocTemplate, Table
    doc = SimpleDocTemplate(str(path), pagesize=A4)
    data = [
        ["Category", "Limit (Rs mn)", "Utilised (Rs mn)"],
        ["Issuer Limit", "250", "25"],
        ["Annual IPO Limit", "5000", "3800"],
        ["Capital Market Exposure (CME)", "20000", "17500"],
        ["Industry/Group Concentration", "500", "150"],
    ]
    doc.build([Table(data)])
    return path


# ---------------- 1. Default directory resolution & fallback ----------------
def test_onboard_defaults_to_au_internal_with_au_fallback(tmp_path, monkeypatch):
    monkeypatch.delenv("VERIDEAL_AU_DIR", raising=False)
    fake_data = tmp_path / "data"
    au_internal = fake_data / "au_internal"
    au_legacy = fake_data / "au"
    monkeypatch.setattr(pkg, "DEFAULT_AU_DIRS", (au_internal, au_legacy))

    # Neither exists -> resolves to data/au_internal/
    assert pkg.resolve_au_dir() == au_internal

    # Only legacy data/au exists -> falls back to data/au/
    au_legacy.mkdir(parents=True)
    assert pkg.resolve_au_dir() == au_legacy

    # Both exist -> data/au_internal/ takes priority
    au_internal.mkdir(parents=True)
    assert pkg.resolve_au_dir() == au_internal

    # Env override wins over both
    custom = tmp_path / "custom_au"
    monkeypatch.setenv("VERIDEAL_AU_DIR", str(custom))
    assert pkg.resolve_au_dir() == custom


# ---------------- 2. Metadata fields & 7-role classification ----------------
def test_onboard_records_all_8_metadata_fields_and_classifies_all_7_roles(tmp_path):
    au_dir = tmp_path / "au_internal"
    _build_synthetic_policy_scan(au_dir / "AU_Investment_Policy_2026-04-01.pdf")
    _write_cme_csv(au_dir / "AU_CME_Summary_30-Sep-2026.csv")
    _build_ad_en(au_dir / "Financial_Express_Price_Band_12-Oct-2026.pdf")
    _build_ad_hi(au_dir / "Jansatta_Price_Band_12-Oct-2026.pdf")
    (au_dir / "Company_RHP_2026-10-10.pdf").write_bytes(b"%PDF-1.4 dummy rhp placeholder")

    wb = openpyxl.Workbook()
    wb.save(au_dir / "AU_Sample_IPO_Working_2026-10-01.xlsx")
    dx = DocxDocument()
    dx.add_paragraph("Sample IC note template")
    dx.save(au_dir / "AU_Sample_IC_Note_2026-10-01.docx")

    res = day1_onboard.onboard(au_dir, run_ocr=False)
    assert res["file_count"] == 7
    manifest = json.loads(Path(res["manifest_json"]).read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 7

    roles_seen = set()
    for entry in manifest["files"]:
        assert set(METADATA_FIELDS) <= set(entry.keys())
        for k in METADATA_FIELDS:
            assert entry[k], f"missing metadata field {k}"
        assert len(entry["sha256_checksum"]) == 64
        roles_seen.add(entry["role"])

    assert roles_seen == {
        Role.INVESTMENT_POLICY_SCAN.value,
        Role.CME_EXPOSURE_BOOK.value,
        Role.PRICE_BAND_AD_EN.value,
        Role.PRICE_BAND_AD_HI.value,
        Role.RHP_PDF.value,
        Role.SAMPLE_EXCEL_TEMPLATE.value,
        Role.SAMPLE_WORD_TEMPLATE.value,
    }


# ---------------- 3. Multi-page OCR + word bboxes + ProofGraph crop ----------------
def test_multipage_scanned_policy_ocr_and_word_bboxes(tmp_path):
    pdf_path = _build_synthetic_policy_scan(tmp_path / "policy_scan.pdf")
    ocr_doc = au_ocr.ocr_document(pdf_path, lang="eng+hin", cache_dir=tmp_path / "cache")
    assert ocr_doc.page_count == 3
    for pno in (1, 2, 3):
        pg = ocr_doc.page(pno)
        assert pg.coord_space == "pdf_points"
        assert len(pg.words) > 10
        assert pg.capped_confidence <= Decimal("0.85")

    hit = au_ocr.find_bbox(ocr_doc.page(2), "Clause 3.3 Group Concentration")
    assert hit is not None and hit["rects"]
    assert Decimal(hit["confidence"]) <= Decimal("0.85")

    parsed = parse_pdf(pdf_path, use_cache=False)
    assert all(p.method == "OCR" and p.ocr_words for p in parsed.pages)
    rects = find_ocr_rects(parsed.page(2), "Clause 3.3 Group Concentration")
    assert rects
    png_bytes = render_page_png(pdf_path, 2, highlight="Clause 3.3 Group Concentration", crop_to_highlight=True, rects=rects)
    im = Image.open(io.BytesIO(png_bytes))
    assert im.width > 200 and im.height > 100 and im.height < 600   # cropped around the highlighted OCR bbox


# ---------------- 4 & 5. Bilingual ads agree & mismatch ----------------
def test_bilingual_price_band_ads_agree_and_cap_confidence(tmp_path):
    en_pdf = _build_ad_en(tmp_path / "Financial_Express_12-Oct-2026.pdf", lower=410, upper=432, lot=34)
    hi_pdf = _build_ad_hi(tmp_path / "Jansatta_12-Oct-2026.pdf", lower=410, upper=432, lot=34)

    en_doc = au_ocr.ocr_document(en_pdf, lang="eng+hin")
    hi_doc = au_ocr.ocr_document(hi_pdf, lang="eng+hin")
    chk = au_ocr.cross_check_price_band([(en_doc, "AD-EN", "en"), (hi_doc, "AD-HI", "hi")])
    assert chk.status == "AGREE"
    assert chk.conflicts == []
    assert chk.fields["price_band_lower"]["en"] == ["410"] and chk.fields["price_band_lower"]["hi"] == ["410"]
    assert chk.fields["price_band_upper"]["en"] == ["432"] and chk.fields["price_band_upper"]["hi"] == ["432"]
    assert chk.fields["lot_size"]["en"] == ["34"] and chk.fields["lot_size"]["hi"] == ["34"]
    assert len(chk.records) == 6
    for rec in chk.records:
        assert rec.confidence <= Decimal("0.85")
        assert rec.validation_status == ValidationStatus.EXTRACTED   # unverified until Checker review
        assert rec.bbox and len(rec.bbox) == 4


def test_bilingual_price_band_ads_mismatch_flags_conflict(tmp_path):
    en_pdf = _build_ad_en(tmp_path / "Financial_Express_12-Oct-2026.pdf", lower=410, upper=432, lot=34)
    hi_pdf = _build_ad_hi(tmp_path / "Jansatta_12-Oct-2026.pdf", lower=410, upper=433, lot=34)  # 433 vs 432 (< 0.5% spread!)

    s = Session(reference=False, scenario_on=False, filings=False, au_dir=tmp_path)
    rep = s.ingest_price_band_ads([(en_pdf, "AD-EN", "en"), (hi_pdf, "AD-HI", "hi")])
    assert rep["status"] == "CONFLICT"
    assert len(rep["conflicts"]) == 1 and rep["conflicts"][0]["field"] == "price_band_upper"
    upper_recs = s.store.by_field("price_band_upper", "offer")
    assert len(upper_recs) == 2 and all(r.validation_status == ValidationStatus.CONFLICT for r in upper_recs)
    # Must raise CONFLICTING_VALUE even though 432 vs 433 is within 0.5% numeric tolerance
    conflict_excs = [e for e in s.exceptions if e.category == ExceptionCategory.CONFLICTING_VALUE
                     and e.subject == "price_band_upper offer"]
    assert len(conflict_excs) == 1


# ---------------- 6. Deterministic Decimal CME loader (CSV, XLSX, PDF) ----------------
def test_cme_loader_csv_xlsx_and_pdf_decimal_headroom(tmp_path):
    csv_p = _write_cme_csv(tmp_path / "cme.csv")
    xlsx_p = _write_cme_xlsx(tmp_path / "cme.xlsx")
    pdf_p = _write_cme_pdf(tmp_path / "cme.pdf")

    r_csv = cme_book.load_cme_book(csv_p)
    r_xlsx = cme_book.load_cme_book(xlsx_p)
    r_pdf = cme_book.load_cme_book(pdf_p, proposed_investment_inr_mn="100", industry_group="Defence electronics")

    for res in (r_csv, r_xlsx, r_pdf):
        assert res.complete
        assert res.limits["issuer"].limit_inr_mn == Decimal("250")
        assert res.limits["annual_ipo"].headroom_after_inr_mn == Decimal("1100")    # 5000 - (3800 + 100)
        assert res.limits["cme"].headroom_after_inr_mn == Decimal("2400")           # 20000 - (17500 + 100)
        assert res.limits["cme"].utilisation_after_pct == Decimal("88")             # (17500 + 100) / 20000 * 100
        assert res.limits["industry_group"].headroom_after_inr_mn == Decimal("250") # 500 - (150 + 100)
        assert isinstance(res.limits["cme"].utilisation_after_pct, Decimal)
    assert r_pdf.limits["issuer"].utilised_inr_mn == Decimal("25")


# ---------------- 7. One-command onboarding retires badges end-to-end ----------------
def test_one_command_onboard_retires_pending_and_synthetic_badges_end_to_end(tmp_path, monkeypatch):
    au_dir = tmp_path / "au_internal"
    _build_synthetic_policy_scan(au_dir / "AU_Investment_Policy_2026-04-01.pdf")
    _write_cme_csv(au_dir / "AU_CME_Summary_30-Sep-2026.csv")
    _build_ad_en(au_dir / "Financial_Express_12-Oct-2026.pdf", lower=410, upper=432, lot=34)
    _build_ad_hi(au_dir / "Jansatta_12-Oct-2026.pdf", lower=410, upper=432, lot=34)

    target_policy = tmp_path / "policy_theme2_copy.json"
    target_policy.write_text((DATA / "policy_theme2.json").read_text(encoding="utf-8"), encoding="utf-8")
    target_sme = tmp_path / "sme_copy.json"
    target_sme.write_text((DATA / "templates" / "sme.json").read_text(encoding="utf-8"), encoding="utf-8")

    res = day1_onboard.onboard(
        au_dir,
        run_ocr=True,
        update_policy_ruleset=target_policy,
        update_sme_template=target_sme,
    )
    assert res["policy_updated"]["clause_references_verified"] is True
    assert res["policy_updated"]["matched_rules"] == 10
    assert res["policy_updated"]["sme_status"] == "CONDITIONAL"
    assert res["cme_loaded"]["synthetic"] is False
    assert res["price_band_check"]["status"] == "AGREE"

    # Updated ruleset has zero PENDING strings and valid SME rule
    pol_json = json.loads(target_policy.read_text(encoding="utf-8"))
    for entry in pol_json["rules"] + pol_json["limits"]:
        assert "PENDING" not in entry["policy_clause"].upper()
        assert "(p." in entry["policy_clause"]
    assert json.loads(target_sme.read_text(encoding="utf-8"))["sme_eligibility"]["status"] == "CONDITIONAL"

    # Session auto-discovers verified AU files from au_dir and retires all PENDING / SYNTHETIC badges
    monkeypatch.delenv("VERIDEAL_POLICY_FILE", raising=False)
    monkeypatch.delenv("VERIDEAL_EXPOSURE_FILE", raising=False)
    s = Session(template="sme", reference=True, filings=False, au_dir=au_dir)
    out = s.as_dict()
    assert out["badges"]["pending_clauses"] is False
    assert out["badges"]["synthetic_inputs"] is False
    assert out["badges"]["exposure_real"] is True
    assert out["conclusion"]["blocked"] is True   # still requires human review!
    assert any("Clause 5.1" in r for r in out["conclusion"]["reasons"])

    for t in out["tests"]:
        assert t.is_synthetic is False
        assert t.clause_pending is False
        assert "PENDING" not in t.policy_clause.upper()
        assert "SYNTHETIC" not in t.system_note.upper()

    # Check Exception Report, XLSX, DOCX, and FastAPI /api/state
    md = exception_report_md(out)
    assert "Synthetic inputs are labelled" not in md

    xlsx_path = tmp_path / "working.xlsx"
    build_xlsx(out, str(xlsx_path))
    wb = load_workbook(xlsx_path)
    assert "SYNTHETIC" not in str(wb["README"]["A3"].value)
    assert "SYNTHETIC" not in str(wb["Limits"]["A9"].value)
    for row in wb["Policy Tests"].iter_rows(min_row=2, values_only=True):
        if row[0] == "Conclusion":
            break
        assert "PENDING" not in str(row[1]).upper()
        assert "SYNTHETIC" not in str(row[4]).upper()
        assert "PENDING" not in str(row[4]).upper()

    docx_path = tmp_path / "ic_note.docx"
    render_docx(out, str(docx_path))
    doc = DocxDocument(docx_path)
    comp_tbl = doc.tables[0]
    assert [c.text for c in comp_tbl.rows[0].cells] == ["Rule", "Policy Clause", "Threshold", "Actual", "Status"]
    for row in comp_tbl.rows[1:]:
        assert "PENDING" not in row.cells[1].text.upper()
        assert "SYNTHETIC" not in row.cells[4].text.upper()
        assert "PENDING" not in row.cells[4].text.upper()

    monkeypatch.setenv("VERIDEAL_AU_DIR", str(au_dir))
    monkeypatch.delenv("VERIDEAL_DB", raising=False)
    appmod.STATE["session"] = s
    client = TestClient(appmod.app)
    st = client.get("/api/state", headers={"X-User": "analyst_a", "X-Role": "MAKER"}).json()
    assert st["badges"]["pending_clauses"] is False
    assert st["badges"]["synthetic_inputs"] is False
    assert st["badges"]["exposure_real"] is True
    assert st["conclusion"]["blocked"] is True


# ---------------- 8. Negative tests: badges NEVER disappear on synthetic / unverified inputs ----------------
def test_negative_badges_never_disappear_on_synthetic_or_unverified_inputs(tmp_path, monkeypatch):
    # A) Default session (no real AU files): both PENDING and SYNTHETIC badges stay active
    monkeypatch.delenv("VERIDEAL_POLICY_FILE", raising=False)
    monkeypatch.delenv("VERIDEAL_EXPOSURE_FILE", raising=False)
    s_default = Session(reference=True, filings=False, au_dir=tmp_path / "empty_au")
    d_default = s_default.as_dict()
    assert d_default["badges"]["pending_clauses"] is True
    assert d_default["badges"]["synthetic_inputs"] is True
    assert d_default["badges"]["exposure_real"] is False
    assert any(t.is_synthetic for t in d_default["tests"])
    assert all(t.clause_pending for t in d_default["tests"])

    # B) Forged policy JSON claiming clause_references_verified=True without manifest provenance -> stays PENDING
    forged_pol = json.loads((DATA / "policy_theme2.json").read_text(encoding="utf-8"))
    forged_pol["clause_references_verified"] = True
    for r in forged_pol["rules"] + forged_pol["limits"]:
        r["policy_clause"] = "Clause 9.9 (forged)"
    forged_pol_path = tmp_path / "forged_policy.json"
    forged_pol_path.write_text(json.dumps(forged_pol), encoding="utf-8")
    gated = pkg.gate_policy(forged_pol, forged_pol_path, au_dir=tmp_path / "empty_au")
    assert gated["clause_references_verified"] is False
    assert pkg.policy_stamp(gated).level == Provenance.UNVERIFIED
    assert all(r["policy_clause"].startswith("PENDING") for r in gated["rules"] + gated["limits"])

    # C) Forged exposure JSON with synthetic=False but SYNTHETIC label or missing reviewed_by -> stays SYNTHETIC
    forged_sc = json.loads((DATA / "synthetic_scenario.json").read_text(encoding="utf-8"))
    forged_sc["synthetic"] = False
    assert pkg.stamp_exposure_json(forged_sc, None).level == Provenance.SYNTHETIC
    forged_sc["label"] = "FAKE-AU"
    forged_sc.pop("_warning", None)
    assert pkg.stamp_exposure_json(forged_sc, None).level == Provenance.SYNTHETIC  # missing reviewed_by

    # D) Outside-au_dir CME CSV & Policy PDF -> refused / kept SYNTHETIC
    outside_cme = _write_cme_csv(tmp_path / "outside_cme.csv")
    sc_out = cme_book.load_cme_scenario(outside_cme, au_dir=tmp_path / "empty_au")
    assert sc_out["synthetic"] is True
    assert pkg.exposure_stamp(sc_out).level == Provenance.SYNTHETIC

    outside_pol = _build_synthetic_policy_scan(tmp_path / "outside_policy.pdf")
    with pytest.raises(PermissionError):
        policy_updater.update_policy_from_scan(outside_pol, au_dir=tmp_path / "empty_au")

    # E) Tampering with a verified AU file after manifest generation re-activates PENDING / SYNTHETIC
    au_dir = tmp_path / "au_tamper"
    pol_file = _build_synthetic_policy_scan(au_dir / "AU_Investment_Policy_2026-04-01.pdf")
    cme_file = _write_cme_csv(au_dir / "AU_CME_Summary_30-Sep-2026.csv")
    day1_onboard.onboard(au_dir, run_ocr=True)

    # Tamper both files after onboarding without re-running onboard
    pol_file.write_bytes(pol_file.read_bytes() + b"\n%tamper")
    cme_file.write_text(cme_file.read_text(encoding="utf-8") + "\nExtra,1,1\n", encoding="utf-8")
    # Also tamper cme_2026-09-30.json or load via Session
    s_tampered = Session(reference=True, filings=False, au_dir=au_dir)
    b_tamp = s_tampered.as_dict()["badges"]
    assert b_tamp["pending_clauses"] is True
    assert b_tamp["synthetic_inputs"] is True
    assert b_tamp["exposure_real"] is False
