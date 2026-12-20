"""Track A verification: automated extraction across all 8/8 AU domains on Tonbo Imaging's real filings
and approved time-stamped market snapshots, with verbatim quote verification, ProofGraph bounding boxes,
mandatory missing-field criticality flags, and Decimal-only arithmetic."""
from __future__ import annotations

import io
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image

from verideal import app as appmod
from verideal import llm_narrator as N
from verideal.extraction import Candidate, RuleExtractor, _norm, to_records, verify_candidate
from verideal.market_snapshot import extract_market_snapshot, verify_market_candidate
from verideal.models import AU_DOMAINS, ExceptionCategory, SourceTier, ValidationStatus
from verideal.pipeline import DATA, FILINGS, RATING_FILE, SNAPSHOTS, Session
from verideal.recalc import find_soffice, recalc_copy
from verideal.xlsx_export import build as build_xlsx

RHP = FILINGS / "Tonbo_RHP_2026-10-10.pdf"
AP = FILINGS / "Tonbo_Abridged_Prospectus_2026-10.pdf"
ANC = FILINGS / "Tonbo_Anchor_Intimation_2026-10-14.pdf"
SUB_HTML = SNAPSHOTS / "tonbo_subscription_nse_2026-10-19.html"
MKT_JSON = SNAPSHOTS / "tonbo_market_listing_peers_2026-10-23.json"

pytestmark = pytest.mark.skipif(
    not (RHP.exists() and AP.exists() and ANC.exists() and SUB_HTML.exists() and MKT_JSON.exists()),
    reason="Tonbo real filings or approved snapshots not present",
)

H = lambda u, r: {"X-User": u, "X-Role": r}


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag.lower() in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data:
            self.parts.append(data)

    @property
    def flat(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self.parts)).strip()


@pytest.fixture(scope="module")
def auto_session() -> Session:
    """Pure auto-extraction session (reference=False) over Tonbo's real filings & approved snapshots."""
    s = Session(reference=False, scenario_on=False)
    s.ingest_pdf(RHP, "TONBO-RHP", "Red Herring Prospectus", SourceTier.RHP, "2026-10-10", recompute=False)
    s.ingest_pdf(AP, "TONBO-AP", "Abridged Prospectus (with RHP)", SourceTier.OFFICIAL_FILING, "2026-10", recompute=False)
    s.ingest_pdf(ANC, "TONBO-ANCHOR", "Anchor Intimation Letter to BSE/NSE", SourceTier.ANCHOR_FILING, "2026-10-14", recompute=False)
    if RATING_FILE.exists():
        s.ingest_rating(RATING_FILE, "CRISIL-RR", "2026-08-14", recompute=False)
    s.ingest_market_snapshot(SUB_HTML, "SNAP-TONBO-SUB", "NSE / Chittorgarh approved snapshot", recompute=False)
    s.ingest_market_snapshot(MKT_JSON, "SNAP-TONBO-MKT", "NSE / BSE approved market snapshot", recompute=False)
    s.recompute()
    return s


def test_all_eight_au_domains_auto_extracted_with_verbatim_quotes_and_bboxes(auto_session: Session):
    recs = auto_session.store.all_effective()
    by_dom = {d: [r for r in recs if r.domain == d] for d in AU_DOMAINS}
    assert set(by_dom.keys()) == set(AU_DOMAINS)
    for dom in AU_DOMAINS:
        assert len(by_dom[dom]) > 0, f"domain {dom} had 0 auto-extracted records"

    html_visible = {}
    for p in (SUB_HTML,):
        vp = _VisibleText()
        vp.feed(p.read_text(encoding="utf-8"))
        html_visible[p.name] = vp.flat
    json_raw = {MKT_JSON.name: MKT_JSON.read_text(encoding="utf-8")}

    pdf_total = 0
    pdf_with_bbox = 0
    for r in recs:
        # 1. Numeric values must always be Python Decimal, never float
        assert not isinstance(r.value, float), f"{r.record_id} stored as float"
        assert "evidence: " in r.note, f"{r.record_id} missing evidence quote"
        quote = r.note.split("evidence: ", 1)[1]

        if r.document_id in ("TONBO-RHP", "TONBO-AP", "TONBO-ANCHOR"):
            pdf_total += 1
            # 2. Verbatim quote check on cited PDF page
            pno = int(r.page_or_section.split()[0].lstrip("p."))
            flat_page = re.sub(r"\s+", " ", auto_session.parsed[r.document_id].page(pno).text)
            assert quote in flat_page, f"{r.record_id} quote not verbatim on {r.document_id} p.{pno}"
            # 3. ProofGraph bounding box check (4 valid PDF-point coords)
            assert r.bbox is not None and len(r.bbox) == 4, f"{r.record_id} missing ProofGraph bbox"
            x0, y0, x1, y1 = r.bbox
            assert 0 <= x0 < x1 and 0 <= y0 < y1, f"{r.record_id} invalid bbox {r.bbox}"
            pdf_with_bbox += 1
        elif r.document_id == "CRISIL-RR":
            header_text = auto_session.parsed["CRISIL-RR"].page(1).text
            assert quote in header_text
        elif r.source_file in html_visible:
            assert _norm(quote) in _norm(html_visible[r.source_file])
        elif r.source_file in json_raw:
            assert _norm(quote) in _norm(json_raw[r.source_file])
        else:
            raise AssertionError(f"unexpected source for {r.record_id}: {r.source_file}")

    assert pdf_total > 0 and pdf_with_bbox == pdf_total
    assert auto_session.rejected == []


def test_issuer_risk_and_objects_of_issue_fields_and_citations(auto_session: Session):
    st = auto_session.store

    # Issuer domain
    assert st.resolve("issuer_name", "n/a")[0].value == "Tonbo Imaging India Limited"
    assert st.resolve("cin", "n/a")[0].value == "U26700KA2003PLC033043"
    assert st.resolve("incorporation_date", "n/a")[0].value == "December 18, 2003"
    reg_office = st.resolve("registered_office", "n/a")[0]
    assert "Bengaluru 560 034" in str(reg_office.value)
    assert "ANKIT KUMAR" in str(st.resolve("promoters", "as at RHP")[0].value)
    assert "defence electronics" in str(st.resolve("business_overview", "as at RHP")[0].value).lower()
    assert "electro optics and infrared systems" in str(st.resolve("electro_optics_segment", "as at RHP")[0].value).lower()
    assert st.resolve("thermal_imaging_export_market_share_pct", "FY2024-FY2026")[0].value == Decimal("94")
    assert st.resolve("systems_deployed_count", "Q1FY2027")[0].value == Decimal("28000")
    assert st.resolve("countries_deployed_count", "Q1FY2027")[0].value == Decimal("24")
    assert st.resolve("order_book", "Q1FY2027")[0].value == Decimal("3142.40")
    assert st.resolve("rd_engineers_count", "Q1FY2027")[0].value == Decimal("130")
    assert st.resolve("export_revenue_pct", "FY2025")[0].value == Decimal("65.52")

    # Objects of Issue domain
    ofs_obj = st.resolve("objects_ofs_shares", "offer")[0]
    assert ofs_obj.value == Decimal("12174046")
    assert "OBJECTS OF THE OFFER" in ofs_obj.page_or_section
    assert "printed 134" in ofs_obj.page_or_section or ofs_obj.document_id == "TONBO-AP"
    assert st.resolve("fresh_issue_amount", "offer")[0].value == Decimal("0")
    assert st.resolve("fresh_issue_size_disclosure", "offer")[0].value == "Not applicable"
    assert "will not receive any proceeds" in str(st.resolve("fresh_issue_vs_ofs_split", "offer")[0].value)
    assert "achieve the benefits of listing" in str(st.resolve("stated_objects_of_issue", "offer")[0].value)

    # Risk domain (top material risks with exact RHP section headings & PDF/printed pages)
    cyc = st.resolve("risk_defence_procurement_cyclicality", "as at RHP")[0]
    assert "SECTION II – RISK FACTORS" in cyc.page_or_section and "p.27 (printed 22)" in cyc.page_or_section
    assert st.resolve("top5_customer_revenue_pct", "Q1FY2027")[0].value == Decimal("92.06")
    assert st.resolve("top10_customer_revenue_pct", "Q1FY2027")[0].value == Decimal("98.17")
    q1_loss = st.resolve("risk_q1_fy27_loss_disclosure", "Q1FY2027")[0]
    assert q1_loss.value == Decimal("-177.37") and "p.28 (printed 23)" in q1_loss.page_or_section
    assert st.resolve("risk_deferred_order_west_asia", "FY2026")[0].value == Decimal("514.41")
    assert st.resolve("operating_cash_flow", "Q1FY2027")[0].value == Decimal("-146.83")
    assert st.resolve("operating_cash_flow", "FY2026")[0].value == Decimal("-632.16")
    assert st.resolve("operating_cash_flow", "FY2025")[0].value == Decimal("-1361.19")
    scomet = st.resolve("risk_scomet_export_licences", "as at RHP")[0]
    assert "SCOMET" in str(scomet.value) and "p.34 (printed 29)" in scomet.page_or_section
    assert st.resolve("tax_proceedings_count", "as at RHP")[0].value == Decimal("6")
    assert st.resolve("tax_proceedings_amount", "as at RHP")[0].value == Decimal("35.62")
    comp = st.resolve("complaints_on_previous_drhp", "as at RHP")[0]
    assert "SECTION II – RISK FACTORS" in comp.page_or_section and "p.43 (printed 38)" in comp.page_or_section


def test_quote_verification_rejects_fabricated_or_non_verbatim_quotes(auto_session: Session):
    rhp_doc = auto_session.parsed["TONBO-RHP"]
    bad_quote = Candidate("cin", "issuer", "U26700KA2003PLC033043", "cin", "n/a", 1,
                          "CORPORATE IDENTITY NUMBER: U99999KA2003PLC033043", "rule")
    ok, why = verify_candidate(bad_quote, rhp_doc)
    assert not ok and "not found verbatim" in why

    missing_val = Candidate("order_book", "issuer", "9999.99", "INR_mn", "Q1FY2027", 255,
                            "As of June 30, 2026, we had an order book of ₹ 3,142.40 million.", "rule")
    ok2, why2 = verify_candidate(missing_val, rhp_doc)
    assert not ok2 and "not contained in evidence" in why2

    recs, rejected = to_records([bad_quote, missing_val], rhp_doc, "TONBO-RHP", SourceTier.RHP, "bad")
    assert recs == [] and len(rejected) == 2


def test_market_snapshot_strict_timestamps_staleness_and_verbatim_guard(tmp_path: Path):
    # 1. Valid HTML & JSON snapshots extract exact Decimal values with timestamps
    _, sub_recs, sub_rej = extract_market_snapshot(SUB_HTML, "SUB-OK")
    assert not sub_rej
    sub_map = {(r.field_name, r.period): r for r in sub_recs}
    assert sub_map[("qib_subscription", "issue close")].value == Decimal("293.56")
    assert sub_map[("nii_subscription", "issue close")].value == Decimal("170.94")
    assert sub_map[("retail_subscription", "issue close")].value == Decimal("31.07")
    assert sub_map[("total_subscription", "issue close")].value == Decimal("132.81")

    _, mkt_recs, mkt_rej = extract_market_snapshot(MKT_JSON, "MKT-OK")
    assert not mkt_rej
    mkt_map = {(r.field_name, r.period): r for r in mkt_recs}
    assert mkt_map[("listing_price", "2026-10-23")].value == Decimal("1160.00")
    assert mkt_map[("market_price_close", "2026-10-23")].value == Decimal("1133.80")
    peer_pes = sorted(r.value for r in mkt_recs if r.field_name.startswith("peer_snapshot_pe_"))
    assert peer_pes == [Decimal("45.70"), Decimal("73.44"), Decimal("83.92"), Decimal("87.29"), Decimal("117.74")]

    # 2. Missing retrieved_at or missing as_of -> strictly rejected (0 records)
    no_ret = tmp_path / "no_ret.html"
    no_ret.write_text(
        '<html><head><meta name="folioproof:as_of" content="2026-12-06T03:00:00+00:00"></head>'
        '<body><tr><td>QIB</td><td>293.56x</td></tr></body></html>',
        encoding="utf-8",
    )
    _, r1, j1 = extract_market_snapshot(no_ret, "BAD-1")
    assert r1 == [] and j1 and all("retrieved_at" in why for _, why in j1)

    no_as_of = tmp_path / "no_as_of.json"
    no_as_of.write_text(
        json.dumps({"retrieved_at": "2026-12-06T04:00:00+00:00", "listing": {"listing_price": "1160.00"}}),
        encoding="utf-8",
    )
    _, r2, j2 = extract_market_snapshot(no_as_of, "BAD-2")
    assert r2 == [] and j2 and all("as_of" in why for _, why in j2)

    # 3. Non-verbatim market quote rejected
    ok, why = verify_market_candidate(
        "293.56", "QIB 999.00x", "QIB 293.56x",
        datetime(2026, 12, 6, 4, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 6, 3, 0, tzinfo=timezone.utc),
    )
    assert not ok and "not found verbatim" in why

    # 4. >24h data flagged STALE_MARKET_DATA, <24h fresh snapshot NOT flagged stale
    s_stale = Session(reference=False, scenario_on=False)
    s_stale.store.as_of = datetime(2026, 12, 6, 4, 30, tzinfo=timezone.utc)
    s_stale.ingest_market_snapshot(SUB_HTML, "SNAP-OLD")
    assert any(e.category == ExceptionCategory.STALE_MARKET_DATA for e in s_stale.exceptions)

    fresh_json = tmp_path / "fresh_2026-12-06.json"
    fresh_json.write_text(
        json.dumps({
            "retrieved_at": "2026-12-06T04:00:00+00:00",
            "as_of": "2026-12-06T03:00:00+00:00",
            "subscription": {"qib": "293.56", "total": "132.81"},
            "listing": {"listing_price": "1160.00", "market_price_close": "1133.80"},
        }, indent=2),
        encoding="utf-8",
    )
    s_fresh = Session(reference=False, scenario_on=False)
    s_fresh.store.as_of = datetime(2026, 12, 6, 4, 30, tzinfo=timezone.utc)
    rep_fresh = s_fresh.ingest_market_snapshot(fresh_json, "SNAP-FRESH")
    assert rep_fresh["accepted"] == 4
    assert not any(e.category == ExceptionCategory.STALE_MARKET_DATA for e in s_fresh.exceptions)


def test_mandatory_missing_fields_flagged_critical_and_non_critical_and_left_blank(auto_session: Session):
    # On Tonbo's real filings alone (without DAP), post_issue_public_shareholding_pct is intentionally absent -> CRITICAL
    missing = {e.subject: e for e in auto_session.exceptions if e.category == ExceptionCategory.MISSING_FIELD}
    assert "post_issue_public_shareholding_pct" in missing
    assert missing["post_issue_public_shareholding_pct"].severity == "CRITICAL"
    assert auto_session.store.resolve("post_issue_public_shareholding_pct", "post-issue")[0] is None

    # On an empty session, both CRITICAL (e.g. cin, objects_ofs_shares) and NON_CRITICAL (e.g. qib_subscription) are flagged
    empty = Session(reference=False, scenario_on=False)
    empty_missing = {e.subject: e for e in empty.exceptions if e.category == ExceptionCategory.MISSING_FIELD}
    assert empty_missing["cin"].severity == "CRITICAL"
    assert empty_missing["objects_ofs_shares"].severity == "CRITICAL"
    assert empty_missing["qib_subscription"].severity == "NON_CRITICAL"
    assert empty_missing["incorporation_date"].severity == "NON_CRITICAL"
    assert empty.store.all_effective() == []


def test_ui_api_ic_note_and_excel_wire_all_eight_domains(tmp_path: Path):
    appmod.STATE["session"] = Session()
    client = TestClient(appmod.app)

    html = client.get("/").text
    assert "All 8 domains" in html and "BBox:" in html

    st = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    assert [d["id"] for d in st["domains"]] == list(AU_DOMAINS)
    assert all(d["count"] > 0 for d in st["domains"])

    # Verify ProofGraph cropped PNG highlights work for newly automated issuer, risk, and objects domains
    for dom, fname in [("issuer", "cin"), ("objects", "objects_ofs_shares"), ("risk", "risk_q1_fy27_loss_disclosure")]:
        rec = next(f for f in st["fields"] if f["domain"] == dom and f["field_name"] == fname and f["document_id"] == "TONBO-RHP")
        assert rec["bbox"] is not None and len(rec["bbox"]) == 4
        pno = int(rec["page_or_section"].split()[0].lstrip("p."))
        crop = client.get(f"/api/page/TONBO-RHP/{pno}.png?record_id={rec['record_id']}&crop=true", headers=H("analyst_a", "MAKER"))
        full = client.get(f"/api/page/TONBO-RHP/{pno}.png?record_id={rec['record_id']}&crop=false", headers=H("analyst_a", "MAKER"))
        assert crop.status_code == 200 and full.status_code == 200
        assert Image.open(io.BytesIO(crop.content)).height < Image.open(io.BytesIO(full.content)).height

    # Offline stub IC Note drafting produces valid grounded narratives with 0 violations across enriched sections
    live_s = appmod.S()
    drafts = live_s.draft_narratives()
    assert drafts and all(v == "DRAFTED" for v in drafts.values())
    for sec in live_s.sections:
        if sec.section_name in drafts:
            ctx = N.section_context(live_s, sec.section_name)
            body = sec.narrative.removeprefix("[AI NARRATIVE] (offline template)").removeprefix("[AI NARRATIVE]").strip()
            assert N.validate(body, ctx) == []

    # Word IC Note contains extracted facts from issuer, objects, risk, and market domains
    docx_path = tmp_path / "ic_note.docx"
    from verideal.ic_note import render_docx
    render_docx(live_s.as_dict(), str(docx_path))
    doc_txt = "\n".join(p.text for p in Document(docx_path).paragraphs)
    for expected in (
        "U26700KA2003PLC033043", "12,174,046", "293.56", "-₹177.37 mn", "35.62",
        "Issuer name", "Objects: OFS shares", "Revenue growth FY2025",
        "PAT margin on total income FY2026", "Gross debt to net worth FY2026",
    ):
        assert expected in doc_txt
    import re as _re
    assert "INR_mn" not in doc_txt and "(n/a)" not in doc_txt and "Not yet drafted" not in doc_txt
    assert "[TEMPLATE DRAFT]" in doc_txt and "[AI NARRATIVE]" not in doc_txt and "AI DRAFT" not in doc_txt
    assert set(_re.findall(r"\b[a-z0-9]+(?:_[a-z0-9]+)+\b", doc_txt, _re.I)) <= {"analyst_a"}

    # Excel Extracted sheet carries all 8 domains + ProofGraph BBox column, and live formulas still reconcile
    xlsx_path = tmp_path / "ipo_working.xlsx"
    build_xlsx(live_s.as_dict(), str(xlsx_path))
    wb = load_workbook(xlsx_path)
    ex = wb["Extracted"]
    headers = [ex.cell(1, c).value for c in range(1, ex.max_column + 1)]
    assert "Evidence panel crops" in headers and "Data as of" in headers
    excel_domains = {ex.cell(r, 3).value for r in range(2, ex.max_row + 1)}
    assert set(AU_DOMAINS) <= excel_domains
    if find_soffice():
        rc = recalc_copy(xlsx_path, tmp_path / "rc")
        assert rc["ok"] and rc["errors"] == 0
