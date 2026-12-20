"""End-to-end automated test executing the exact 5-minute `DEMO_RUNBOOK.md` click-through
via FastAPI `TestClient` with `VERIDEAL_STATE_DB` SQLite persistence enabled."""
from __future__ import annotations

import io

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image

from verideal import app as appmod
from verideal import llm_narrator as N
from verideal.pipeline import FILINGS, REAL_FILINGS, Session

_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)

H = lambda u, r: {"X-User": u, "X-Role": r}


@pytest.fixture(autouse=True)
def _clean_app_state():
    yield
    appmod.STATE.clear()
    appmod.STATE.update({"session": Session(), "db_path": None})


@pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")
def test_full_five_minute_demo_runbook_e2e_with_sqlite_restart(tmp_path, monkeypatch):
    db_path = tmp_path / "demo_rehearsal.db"
    monkeypatch.setenv("VERIDEAL_STATE_DB", str(db_path))
    monkeypatch.delenv("VERIDEAL_LLM_PROVIDER", raising=False)

    appmod.reload_state()
    client = TestClient(appmod.app)

    # 0. Verify UI HTML serves cleanly with new Version Diff tab and Readiness Strip hooks
    html_resp = client.get("/")
    assert html_resp.status_code == 200
    assert "Version diff" in html_resp.text
    assert "Cropped Box View" in html_resp.text
    assert "FAIL · SYNTHETIC INPUT" in html_resp.text

    # 1. Load /api/state: verify blocked conclusion & 3 open CONFLICTING_VALUE exceptions
    st0 = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    assert st0["conclusion"]["blocked"] is True
    assert st0["readiness"]["persistence_enabled"] is True
    open_conflicts = [
        e for e in st0["exceptions"]
        if e["category"] == "CONFLICTING_VALUE" and not e["resolved"]
    ]
    assert {e["subject"] for e in open_conflicts} == {
        "offer_for_sale_shares offer",
        "restated_profit FY2026",
        "total_subscription issue close",
    }

    # 2. Fetch /api/page/... PNG for Q1 FY27 restated profit (cropped & full page)
    q1_pat = next(
        f for f in st0["fields"]
        if f["field_name"] == "restated_profit" and f["period"] == "Q1FY2027" and f["document_id"] == "TONBO-RHP"
    )
    assert "p.263 (printed 258)" in q1_pat["page_or_section"]
    crop_png = client.get(
        f"/api/page/TONBO-RHP/263.png?record_id={q1_pat['record_id']}&crop=true",
        headers=H("analyst_a", "MAKER"),
    )
    full_png = client.get(
        f"/api/page/TONBO-RHP/263.png?record_id={q1_pat['record_id']}&crop=false",
        headers=H("analyst_a", "MAKER"),
    )
    assert crop_png.status_code == 200 and crop_png.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert full_png.status_code == 200 and full_png.content[:8] == b"\x89PNG\r\n\x1a\n"
    crop_img = Image.open(io.BytesIO(crop_png.content))
    full_img = Image.open(io.BytesIO(full_png.content))
    assert crop_img.height < full_img.height

    # 3. Resolve all 3 Tonbo conflicts as reviewer_b / CHECKER with audit rationales
    decisions = [
        ("offer_for_sale_shares", "offer", "TONBO-RHP", "RHP cover p.139 (printed 134), tier 1"),
        ("restated_profit", "FY2026", "TONBO-RHP", "RHP p.263 restated statement; Inc42 mislabelled revenue"),
        ("total_subscription", "issue close", "SNAP-CHITTORGARH", "Carries close-of-issue timestamp"),
    ]
    for fname, period, doc_id, reason in decisions:
        subject = f"{fname} {period}"
        exc = next(e for e in open_conflicts if e["subject"] == subject)
        rec = next(
            f for f in st0["fields"]
            if f["field_name"] == fname and f["period"] == period and f["document_id"] == doc_id
        )
        res = client.post(
            f"/api/exceptions/{exc['exception_id']}/resolve",
            data={"rationale": reason, "record_id": rec["record_id"]},
            headers=H("reviewer_b", "CHECKER"),
        )
        assert res.status_code == 200

    # 4. Check /api/version-diff: verify DRHP -> RHP offer cut & Q1 FY27 addition
    vdiff = client.get("/api/version-diff", headers=H("reviewer_b", "CHECKER")).json()
    assert vdiff["available"] is True
    ofs_diff = next(r for r in vdiff["rows"] if r["field_name"] == "offer_for_sale_shares" and r["period"] == "offer")
    assert ofs_diff["status"] == "CHANGED"
    assert ofs_diff["earlier_value"] == "18085246" and ofs_diff["later_value"] == "12174046"
    q1_diff = next(r for r in vdiff["rows"] if r["field_name"] == "restated_profit" and r["period"] == "Q1FY2027")
    assert q1_diff["status"] == "NEW_PERIOD" and q1_diff["later_value"] == "-177.37"

    # Task 1: every public-snapshot value exposes its retrieval timestamp to the reviewer UI
    st_now = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    assert all(f["retrieved_at"] for f in st_now["fields"] if f["tier"] == 5)

    # 5. Draft narratives as analyst_a / MAKER and verify 0 uncited numbers / 0 recommendation words
    draft_resp = client.post("/api/draft-narratives", headers=H("analyst_a", "MAKER"))
    assert draft_resp.status_code == 200
    draft_map = draft_resp.json()
    assert draft_map and all(v == "DRAFTED" for v in draft_map.values())
    live_session = appmod.S()
    for sec in live_session.sections:
        if sec.section_name in draft_map:
            ctx = N.section_context(live_session, sec.section_name)
            body = sec.narrative.removeprefix("[AI NARRATIVE] (offline template)").removeprefix("[AI NARRATIVE]").strip()
            assert N.validate(body, ctx) == []

    # 6. Mark prepared as analyst_a / MAKER -> maker self-approval returns 403 -> approve as reviewer_b / CHECKER
    assert client.post("/api/prepare", headers=H("analyst_a", "MAKER")).status_code == 200
    assert client.post(
        "/api/approve", data={"reason": "self-approve attempt"}, headers=H("analyst_a", "MAKER")
    ).status_code == 403
    assert client.post(
        "/api/approve", data={"reason": "self-approve with checker header"}, headers=H("analyst_a", "CHECKER")
    ).status_code == 403
    assert client.post(
        "/api/approve",
        data={"reason": "All 3 conflicts resolved and policy checks verified"},
        headers=H("reviewer_b", "CHECKER"),
    ).status_code == 200

    # 7. Regenerate outputs -> verify all 4 downloads (.xlsx, .docx, .md, .csv) return HTTP 200 & valid files
    regen = client.post("/api/regenerate", headers=H("reviewer_b", "CHECKER"))
    assert regen.status_code == 200
    files = regen.json()
    assert appmod.S().log.events[-1].role == "CHECKER"      # audit keeps the caller's real role
    assert {"ipo_working", "ic_note", "exception_report", "audit_trail"} <= set(files.keys()) <= {
        "ipo_working", "ic_note", "ic_note_pdf", "exception_report", "audit_trail"
    }

    xlsx_dl = client.get(f"/api/download/{files['ipo_working']}?u=reviewer_b&r=CHECKER")
    docx_dl = client.get(f"/api/download/{files['ic_note']}?u=reviewer_b&r=CHECKER")
    md_dl = client.get(f"/api/download/{files['exception_report']}?u=reviewer_b&r=CHECKER")
    csv_dl = client.get(f"/api/download/{files['audit_trail']}?u=reviewer_b&r=CHECKER")

    assert xlsx_dl.status_code == 200 and len(xlsx_dl.content) > 5000
    wb = load_workbook(io.BytesIO(xlsx_dl.content))
    assert {"Calculations", "Policy Tests", "Limits", "Anchor Book"} <= set(wb.sheetnames)

    assert docx_dl.status_code == 200 and len(docx_dl.content) > 5000
    doc = Document(io.BytesIO(docx_dl.content))
    assert any("MACHINE-GENERATED DRAFT" in p.text for p in doc.paragraphs)

    assert md_dl.status_code == 200 and md_dl.text.startswith("# FolioProof Exception Report")
    assert csv_dl.status_code == 200 and "prev_hash,hash" in csv_dl.text.splitlines()[0]

    # 8. Verify audit_valid == True
    st_pre = client.get("/api/state", headers=H("reviewer_b", "CHECKER")).json()
    assert st_pre["audit_valid"] is True
    assert st_pre["workflow"] == {"prepared_by": "analyst_a", "approved_by": "reviewer_b"}

    # 9. Simulate server restart on the same SQLite DB -> verify state & hash chain survive intact
    appmod.STATE.clear()
    appmod.reload_state()
    restarted = TestClient(appmod.app)
    st_post = restarted.get("/api/state", headers=H("reviewer_b", "CHECKER")).json()

    assert st_post["audit_valid"] is True
    assert len(st_post["audit"]) == len(st_pre["audit"])
    assert st_post["version"] == st_pre["version"]
    assert st_post["workflow"] == {"prepared_by": "analyst_a", "approved_by": "reviewer_b"}
    still_open_conflicts = [
        e for e in st_post["exceptions"]
        if e["category"] == "CONFLICTING_VALUE" and not e["resolved"]
    ]
    assert still_open_conflicts == []
    assert next(m for m in st_post["metrics"] if m["metric"] == "pat_margin_FY2026")["status"] == "OK"
