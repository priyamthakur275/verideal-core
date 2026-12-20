"""Adversarial edge-case test suite (Slide 14 / HackerEarth Phase 4 production-readiness verification).

Covers:
  1. Undated public snapshot rejection (HTTP 422) & >24h stale snapshot flagging (STALE_MARKET_DATA), plus HTML/JSON/CSV upload.
  2. Free-text reviewer comments on Evidence Explorer records, Policy Checks, and IC Note sections:
     persistence, SHA-256 audit-chain logging, inclusion in .docx + audit CSV, non-mutation of original records.
  3. SSO reverse-proxy header enforcement (X-Auth-User / X-Auth-Role), toggleable demo role switcher,
     VIEWER masking of CONFIDENTIAL values/notes/comments, and Maker != Checker HTTP 403 self-approval block.
  4. Audit-chain tamper detection (audit_valid = False and /health status = degraded).
  5. Negative PAT / zero-denominator handling (UNAVAILABLE without crashing), Inc42 conflict blocking,
     and Mainboard vs. SME template switching.
  6. /health endpoint JSON contract, Verified Rubric Scorecard loading/hiding, SQLite WAL + concurrency,
     optional PostgreSQL DATABASE_URL backend, and Docker packaging hygiene.
"""
from __future__ import annotations

import csv
import io
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient

from verideal import app as appmod
from verideal.calc import run_metrics
from verideal.ic_note import render_docx
from verideal.models import (
    Confidentiality,
    DocumentRecord,
    ExceptionCategory,
    ExceptionStatus,
    ExtractedFieldRecord,
    SourceTier,
    ValidationStatus,
)
from verideal.persistence import PostgresStateStore, SQLiteStateStore, configured_state_store
from verideal.pipeline import FILINGS, RATING_FILE, REAL_FILINGS, Session
from verideal.store import FactStore
from verideal.xlsx_export import build as build_xlsx

_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)
_SKIP_TONBO = pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")

H = lambda u, r: {"X-User": u, "X-Role": r}
SSO = lambda u, r: {"X-Auth-User": u, "X-Auth-Role": r}


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    monkeypatch.delenv("VERIDEAL_STATE_DB", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERIDEAL_ALLOW_DEMO_ROLE_SWITCH", raising=False)
    monkeypatch.delenv("VERIDEAL_LLM_PROVIDER", raising=False)
    yield
    appmod.STATE.clear()
    appmod.STATE.update({"session": Session(), "db_path": None})


# ---------------------------------------------------------------------------
# 1. Undated public snapshot rejection (422) + >24h stale snapshot flagging
# ---------------------------------------------------------------------------
def test_undated_public_snapshot_rejected_422_and_stale_flagged(tmp_path, monkeypatch):
    monkeypatch.setenv("VERIDEAL_STATE_DB", str(tmp_path / "snap.db"))
    appmod.reload_state()
    client = TestClient(appmod.app)

    good_json = json.dumps({
        "subscription": {"qib": "195.25", "total": "98.40"},
        "listing": {"listing_price": "1140.00"},
    }).encode("utf-8")

    # Missing retrieved_at -> HTTP 422
    r1 = client.post(
        "/api/ingest-snapshot",
        files={"file": ("snap.json", good_json, "application/json")},
        data={"source_name": "NSE Snapshot", "retrieved_at": "", "data_as_of": "2026-12-13T09:00:00Z"},
        headers=H("analyst_a", "MAKER"),
    )
    assert r1.status_code == 422

    # Missing data_as_of -> HTTP 422
    r2 = client.post(
        "/api/ingest-snapshot",
        files={"file": ("snap.json", good_json, "application/json")},
        data={"source_name": "NSE Snapshot", "retrieved_at": "2026-12-13T10:00:00Z", "data_as_of": ""},
        headers=H("analyst_a", "MAKER"),
    )
    assert r2.status_code == 422

    # Naive timestamp without timezone -> HTTP 422
    r3 = client.post(
        "/api/ingest-snapshot",
        files={"file": ("snap.json", good_json, "application/json")},
        data={"source_name": "NSE Snapshot", "retrieved_at": "2026-12-13T10:00:00", "data_as_of": "2026-12-13T09:00:00Z"},
        headers=H("analyst_a", "MAKER"),
    )
    assert r3.status_code == 422

    # Missing source_name -> HTTP 422
    r4 = client.post(
        "/api/ingest-snapshot",
        files={"file": ("snap.json", good_json, "application/json")},
        data={"source_name": "   ", "retrieved_at": "2026-12-13T10:00:00Z", "data_as_of": "2026-12-13T09:00:00Z"},
        headers=H("analyst_a", "MAKER"),
    )
    assert r4.status_code == 422

    # Unsupported extension -> HTTP 422
    r5 = client.post(
        "/api/ingest-snapshot",
        files={"file": ("snap.txt", b"QIB 195.25x", "text/plain")},
        data={"source_name": "NSE Snapshot", "retrieved_at": "2026-12-13T10:00:00Z", "data_as_of": "2026-12-13T09:00:00Z"},
        headers=H("analyst_a", "MAKER"),
    )
    assert r5.status_code == 422

    # Stale snapshot (>24h older than retrieval / upload time) -> accepted with STALE_MARKET_DATA exception
    now = datetime.now(timezone.utc)
    stale_as_of = (now - timedelta(hours=48)).isoformat()
    ret_now = now.isoformat()
    csv_bytes = (
        "field_name,value,unit,period\n"
        "qib_subscription,210.50x,times,issue close\n"
        "listing_price,1155.25,INR,2026-12-11\n"
    ).encode("utf-8")
    r_stale = client.post(
        "/api/ingest-snapshot",
        files={"file": ("nse_stale.csv", csv_bytes, "text/csv")},
        data={
            "source_name": "NSE CSV Feed",
            "retrieved_at": ret_now,
            "data_as_of": stale_as_of,
            "document_id": "SNAP-CSV-STALE",
        },
        headers=H("analyst_a", "MAKER"),
    )
    assert r_stale.status_code == 200
    body_stale = r_stale.json()
    assert body_stale["accepted"] == 2
    assert body_stale["stale"] is True
    assert len(body_stale["stale_exceptions"]) == 2

    st = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    stale_rec_ids = {f["record_id"] for f in st["fields"] if f["document_id"] == "SNAP-CSV-STALE"}
    flagged = [
        e for e in st["exceptions"]
        if e["category"] == "STALE_MARKET_DATA" and e["subject"] in stale_rec_ids
    ]
    assert len(flagged) == 2

    # Fresh HTML snapshot (<24h relative to current upload time) -> NOT flagged stale
    fresh_ret = now.isoformat()
    fresh_aof = (now - timedelta(hours=2)).isoformat()
    html_bytes = b"<html><body><p>Listing Price: Rs 1172.50</p></body></html>"
    r_fresh = client.post(
        "/api/ingest-snapshot",
        files={"file": ("bse_fresh.html", html_bytes, "text/html")},
        data={
            "source_name": "BSE Live Snapshot",
            "retrieved_at": fresh_ret,
            "data_as_of": fresh_aof,
            "document_id": "SNAP-HTML-FRESH",
        },
        headers=H("analyst_a", "MAKER"),
    )
    assert r_fresh.status_code == 200
    assert r_fresh.json()["accepted"] == 1
    assert r_fresh.json()["stale"] is False


# ---------------------------------------------------------------------------
# 2. Free-text reviewer comments: persistence, audit chain, .docx, .csv, non-mutation
# ---------------------------------------------------------------------------
@_SKIP_TONBO
def test_reviewer_comments_persist_audit_export_and_never_mutate_originals(tmp_path, monkeypatch):
    db_path = tmp_path / "comments.db"
    monkeypatch.setenv("VERIDEAL_STATE_DB", str(db_path))
    appmod.reload_state()
    client = TestClient(appmod.app)

    st0 = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    pat_rec = next(
        f for f in st0["fields"]
        if f["field_name"] == "restated_profit" and f["period"] == "FY2026" and f["document_id"] == "TONBO-RHP"
    )
    orig_snapshot = appmod.S().store.original(pat_rec["record_id"]).model_copy()

    # VIEWER cannot post comments -> HTTP 403
    assert client.post(
        "/api/comments",
        data={"target_type": "field", "target_id": pat_rec["record_id"], "text": "Read-only viewer attempt"},
        headers=H("viewer_u", "VIEWER"),
    ).status_code == 403

    # Empty comment rejected -> HTTP 400
    assert client.post(
        "/api/comments",
        data={"target_type": "field", "target_id": pat_rec["record_id"], "text": "   "},
        headers=H("analyst_a", "MAKER"),
    ).status_code == 400

    # Add comments across Evidence Explorer field, Policy Check, and IC Note section
    c1 = client.post(
        "/api/comments",
        data={"target_type": "field", "target_id": pat_rec["record_id"], "text": "Cross-checked restated PAT against RHP p.263."},
        headers=H("analyst_a", "MAKER"),
    )
    c2 = client.post(
        "/api/comments",
        data={"target_type": "policy", "target_id": "R3_PROFITABILITY_3Y", "text": "Q1 FY27 loss requires IC escalation."},
        headers=H("reviewer_b", "CHECKER"),
    )
    c3 = client.post(
        "/api/comments",
        data={"target_type": "section", "target_id": "Risks", "text": "Highlight customer concentration in top 5 accounts."},
        headers=H("reviewer_b", "CHECKER"),
    )
    assert c1.status_code == 200 and c2.status_code == 200 and c3.status_code == 200

    # Original ExtractedFieldRecord must remain completely unmutated
    after_orig = appmod.S().store.original(pat_rec["record_id"])
    assert after_orig == orig_snapshot

    # Verify comments appear in SHA-256 audit chain and hash chain remains valid
    st1 = client.get("/api/state", headers=H("reviewer_b", "CHECKER")).json()
    assert st1["audit_valid"] is True
    comment_events = [e for e in st1["audit"] if e["user_or_system_action"] == "ADD_COMMENT"]
    assert len(comment_events) == 3
    assert {e["role"] for e in comment_events} == {"MAKER", "CHECKER"}
    assert len(st1["comments"]) == 3

    # Simulate restart and confirm comments survive intact
    appmod.STATE.clear()
    appmod.reload_state()
    restarted = TestClient(appmod.app)
    st_reloaded = restarted.get("/api/state", headers=H("reviewer_b", "CHECKER")).json()
    assert st_reloaded["audit_valid"] is True
    assert len(st_reloaded["comments"]) == 3
    assert {c["text"] for c in st_reloaded["comments"]} == {
        "Cross-checked restated PAT against RHP p.263.",
        "Q1 FY27 loss requires IC escalation.",
        "Highlight customer concentration in top 5 accounts.",
    }

    # Regenerate deliverables -> verify comments appear in exported .docx IC Note and audit CSV
    regen = restarted.post("/api/regenerate", headers=H("reviewer_b", "CHECKER"))
    assert regen.status_code == 200
    files = regen.json()

    docx_dl = restarted.get(f"/api/download/{files['ic_note']}", headers=H("reviewer_b", "CHECKER"))
    assert docx_dl.status_code == 200
    doc_txt = "\n".join(p.text for p in Document(io.BytesIO(docx_dl.content)).paragraphs)
    assert "Reviewer comments" in doc_txt
    assert "Cross-checked restated PAT against RHP p.263." in doc_txt
    assert "Q1 FY27 loss requires IC escalation." in doc_txt
    assert "Highlight customer concentration in top 5 accounts." in doc_txt

    csv_dl = restarted.get(f"/api/download/{files['audit_trail']}", headers=H("reviewer_b", "CHECKER"))
    assert csv_dl.status_code == 200
    rows = list(csv.DictReader(io.StringIO(csv_dl.text)))
    add_comment_rows = [r for r in rows if r["user_or_system_action"] == "ADD_COMMENT"]
    assert len(add_comment_rows) == 3
    assert any(r["actor"] == "analyst_a" and r["role"] == "MAKER" for r in add_comment_rows)
    assert any(r["actor"] == "reviewer_b" and r["role"] == "CHECKER" for r in add_comment_rows)


# ---------------------------------------------------------------------------
# 3. SSO headers, demo switcher toggle, VIEWER masking, Maker != Checker 403
# ---------------------------------------------------------------------------
@pytest.mark.skipif(not RATING_FILE.exists(), reason="licensed rating rationale not present in data/confidential/")
def test_sso_headers_rbac_viewer_masking_and_self_approval_403(monkeypatch):
    appmod.STATE["session"] = Session()
    client = TestClient(appmod.app)

    # Add a comment on a CONFIDENTIAL record (CRISIL-RR) as MAKER first
    st_maker = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    conf_rec = next(f for f in st_maker["fields"] if f["document_id"] == "CRISIL-RR")
    assert conf_rec["value"] != "MASKED"
    assert client.post(
        "/api/comments",
        data={"target_type": "field", "target_id": conf_rec["record_id"], "text": "Licensed rating detail 123"},
        headers=H("analyst_a", "MAKER"),
    ).status_code == 200

    # Disable demo role switcher -> X-User / X-Role must fail with HTTP 401
    monkeypatch.setenv("VERIDEAL_ALLOW_DEMO_ROLE_SWITCH", "0")
    assert client.get("/api/state", headers=H("analyst_a", "MAKER")).status_code == 401
    assert client.get("/api/download/nonexistent.xlsx?u=analyst_a&r=MAKER").status_code == 401

    # SSO headers succeed even when demo role switcher is disabled
    r_sso = client.get("/api/state", headers=SSO("sso_viewer", "VIEWER"))
    assert r_sso.status_code == 200
    st_v = r_sso.json()
    assert st_v["auth"] == {
        "user": "sso_viewer",
        "role": "VIEWER",
        "mode": "sso",
        "allow_demo_role_switch": False,
    }
    # VIEWER masks CONFIDENTIAL values, original_values, notes, and comments on confidential records
    masked_rec = next(f for f in st_v["fields"] if f["record_id"] == conf_rec["record_id"])
    assert masked_rec["value"] == "MASKED"
    assert masked_rec["original_value"] == "MASKED"
    assert masked_rec["note"] == "MASKED (CONFIDENTIAL)"
    masked_cmt = next(c for c in st_v["comments"] if c["target_id"] == conf_rec["record_id"])
    assert masked_cmt["text"] == "MASKED"

    # Spoofed X-User / X-Role cannot override SSO X-Auth-User / X-Auth-Role
    spoof = client.post(
        "/api/prepare",
        headers={**SSO("sso_viewer", "VIEWER"), **H("spoof_maker", "MAKER")},
    )
    assert spoof.status_code == 403

    # Maker != Checker self-approval returns HTTP 403 even with SSO CHECKER role for same user
    assert client.post("/api/prepare", headers=SSO("priyam_au", "MAKER")).status_code == 200
    assert client.post(
        "/api/approve",
        data={"reason": "Self approval via SSO"},
        headers=SSO("priyam_au", "CHECKER"),
    ).status_code == 403
    assert client.post(
        "/api/approve",
        data={"reason": "Independent checker sign-off"},
        headers=SSO("sarim_checker", "CHECKER"),
    ).status_code == 200


# ---------------------------------------------------------------------------
# 4. Audit-chain tamper detection
# ---------------------------------------------------------------------------
def test_audit_chain_tamper_detection_flags_api_and_health(tmp_path, monkeypatch):
    db_file = tmp_path / "tamper.db"
    monkeypatch.setenv("VERIDEAL_STATE_DB", str(db_file))
    appmod.reload_state()
    client = TestClient(appmod.app)

    assert client.get("/health").json()["audit_chain_valid"] is True

    with sqlite3.connect(str(db_file)) as conn:
        conn.execute("UPDATE audit_events SET after_value = 'FORGED' WHERE seq = 0")
        conn.commit()

    appmod.reload_state()
    st = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    assert st["audit_valid"] is False
    hlth = client.get("/health").json()
    assert hlth["audit_chain_valid"] is False
    assert hlth["status"] == "degraded"


# ---------------------------------------------------------------------------
# 5. Negative PAT / zero denominator, Inc42 conflict, Mainboard vs SME switching
# ---------------------------------------------------------------------------
def test_negative_pat_zero_denominator_inc42_conflict_and_template_switch(tmp_path):
    # 5a. Negative denominator & zero denominator -> UNAVAILABLE without crashing
    now = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
    doc = DocumentRecord(
        document_id="ADV-DOC",
        file_name="adv.pdf",
        type="RHP",
        version_or_date="2026-10-10",
        source_owner="Issuer",
        confidentiality=Confidentiality.PUBLIC,
        checksum="abc123",
        ingestion_timestamp=now,
        source_tier=SourceTier.RHP,
    )
    recs = [
        ExtractedFieldRecord(
            record_id="r_rev_25", field_name="revenue_from_operations", domain="financial",
            value=Decimal("0"), unit="INR_mn", period="FY2025", source_file="adv.pdf",
            document_id="ADV-DOC", page_or_section="p.1", confidence=Decimal("0.95"),
            validation_status=ValidationStatus.EXTRACTED, source_tier=SourceTier.RHP,
        ),
        ExtractedFieldRecord(
            record_id="r_rev_26", field_name="revenue_from_operations", domain="financial",
            value=Decimal("100"), unit="INR_mn", period="FY2026", source_file="adv.pdf",
            document_id="ADV-DOC", page_or_section="p.1", confidence=Decimal("0.95"),
            validation_status=ValidationStatus.EXTRACTED, source_tier=SourceTier.RHP,
        ),
        ExtractedFieldRecord(
            record_id="r_pat_25", field_name="restated_profit", domain="financial",
            value=Decimal("-50.00"), unit="INR_mn", period="FY2025", source_file="adv.pdf",
            document_id="ADV-DOC", page_or_section="p.1", confidence=Decimal("0.95"),
            validation_status=ValidationStatus.EXTRACTED, source_tier=SourceTier.RHP,
        ),
        ExtractedFieldRecord(
            record_id="r_pat_26", field_name="restated_profit", domain="financial",
            value=Decimal("-10.00"), unit="INR_mn", period="FY2026", source_file="adv.pdf",
            document_id="ADV-DOC", page_or_section="p.1", confidence=Decimal("0.95"),
            validation_status=ValidationStatus.EXTRACTED, source_tier=SourceTier.RHP,
        ),
        ExtractedFieldRecord(
            record_id="r_nw_26", field_name="net_worth", domain="financial",
            value=Decimal("-200.00"), unit="INR_mn", period="FY2026", source_file="adv.pdf",
            document_id="ADV-DOC", page_or_section="p.1", confidence=Decimal("0.95"),
            validation_status=ValidationStatus.EXTRACTED, source_tier=SourceTier.RHP,
        ),
        ExtractedFieldRecord(
            record_id="r_debt_26", field_name="total_borrowings", domain="financial",
            value=Decimal("75.00"), unit="INR_mn", period="FY2026", source_file="adv.pdf",
            document_id="ADV-DOC", page_or_section="p.1", confidence=Decimal("0.95"),
            validation_status=ValidationStatus.EXTRACTED, source_tier=SourceTier.RHP,
        ),
        ExtractedFieldRecord(
            record_id="r_eps_26", field_name="eps_diluted", domain="valuation",
            value=Decimal("-2.50"), unit="INR", period="FY2026", source_file="adv.pdf",
            document_id="ADV-DOC", page_or_section="p.1", confidence=Decimal("0.95"),
            validation_status=ValidationStatus.EXTRACTED, source_tier=SourceTier.RHP,
        ),
        ExtractedFieldRecord(
            record_id="r_price", field_name="issue_price", domain="issue",
            value=Decimal("100"), unit="INR", period="offer", source_file="adv.pdf",
            document_id="ADV-DOC", page_or_section="p.1", confidence=Decimal("0.95"),
            validation_status=ValidationStatus.EXTRACTED, source_tier=SourceTier.RHP,
        ),
    ]
    store = FactStore([doc], recs, now)
    m_map = {m.metric: m for m in run_metrics(store)}
    assert m_map["revenue_growth_FY2026"].exception_status == ExceptionStatus.DIVISION_BY_ZERO
    assert m_map["revenue_growth_FY2026"].result is None
    assert m_map["pat_growth_FY2026"].exception_status == ExceptionStatus.NEGATIVE_DENOMINATOR
    assert m_map["pat_growth_FY2026"].result is None
    assert m_map["pat_margin_FY2025"].exception_status == ExceptionStatus.DIVISION_BY_ZERO
    assert m_map["gross_debt_to_net_worth_FY2026"].exception_status == ExceptionStatus.NEGATIVE_DENOMINATOR
    assert m_map["pe_at_issue_price_FY2026_diluted"].exception_status == ExceptionStatus.NEGATIVE_DENOMINATOR

    # Ensure full Session recompute + DOCX + XLSX export handle UNAVAILABLE cleanly without crashing
    sess = Session(reference=False, scenario_on=False)
    sess.store.add([doc], recs)
    sess.recompute()
    out_files = sess.regenerate(tmp_path / "adv_out")
    assert all(Path(p).exists() for p in out_files.values())
    doc_txt = "\n".join(p.text for p in Document(out_files["ic_note"]).paragraphs)
    assert "UNAVAILABLE" in doc_txt
    xlsx_path = tmp_path / "adv.xlsx"
    build_xlsx(sess.as_dict(), str(xlsx_path))
    assert xlsx_path.exists()

    # 5b. Inc42 conflict blocking + Mainboard vs. SME template switching via API
    appmod.STATE["session"] = Session()
    client = TestClient(appmod.app)
    st_main = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    assert st_main["template_id"] == "MAINBOARD"
    assert st_main["conclusion"]["blocked"] is True
    assert any(
        e["category"] == "CONFLICTING_VALUE" and e["subject"] == "restated_profit FY2026" and not e["resolved"]
        for e in st_main["exceptions"]
    )
    assert next(m for m in st_main["metrics"] if m["metric"] == "pat_margin_FY2026")["status"] == "UNRESOLVED_CONFLICT"

    # Switch to SME template -> market_maker mandatory & Market-making arrangement section added
    assert client.post("/api/reset", data={"template": "sme", "reference": "true"}, headers=H("analyst_a", "MAKER")).status_code == 200
    st_sme = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    assert st_sme["template_id"] == "SME"
    assert any(sec["section_name"] == "Market-making arrangement" for sec in st_sme["sections"])
    assert any(e["subject"] == "market_maker" and e["severity"] == "CRITICAL" for e in st_sme["exceptions"])

    # Switch back to Mainboard template
    assert client.post("/api/reset", data={"template": "mainboard", "reference": "true"}, headers=H("analyst_a", "MAKER")).status_code == 200
    st_back = client.get("/api/state", headers=H("analyst_a", "MAKER")).json()
    assert st_back["template_id"] == "MAINBOARD"


# ---------------------------------------------------------------------------
# 6. /health, Rubric Scorecard card presence/absence, SQLite WAL, Postgres, Docker hygiene
# ---------------------------------------------------------------------------
@_SKIP_TONBO
def test_health_scorecard_sqlite_wal_postgres_and_docker_hygiene(tmp_path, monkeypatch):
    # /health contract
    client = TestClient(appmod.app)
    h = client.get("/health")
    assert h.status_code == 200
    hd = h.json()
    assert hd["status"] == "ok"
    assert hd["llm_provider"] == "offline_stub"
    assert hd["db_backend"] == "in_memory"
    assert hd["audit_chain_valid"] is True
    assert hd["tests_or_domains_ready"]["all_domains_ready"] is True
    assert hd["tests_or_domains_ready"]["domains_covered_count"] == 8

    # Scorecard present vs absent
    fake_sc = tmp_path / "rubric_scorecard.json"
    fake_sc.write_text(json.dumps({"gold_set_id": "TEST-RUBRIC", "rubric": {"extraction_accuracy_pct": 100.0}}), encoding="utf-8")
    monkeypatch.setattr(appmod, "RUBRIC_SCORECARD_PATH", fake_sc)
    assert client.get("/api/state", headers=H("analyst_a", "MAKER")).json()["rubric_scorecard"]["gold_set_id"] == "TEST-RUBRIC"

    monkeypatch.setattr(appmod, "RUBRIC_SCORECARD_PATH", tmp_path / "does_not_exist.json")
    assert client.get("/api/state", headers=H("analyst_a", "MAKER")).json()["rubric_scorecard"] is None

    # SQLite WAL + busy_timeout + concurrent multi-thread saves/loads
    wal_db = tmp_path / "wal_concurrent.db"
    store = SQLiteStateStore(wal_db)
    s = Session()
    store.save(s)
    with store._connect() as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        busy = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        assert str(mode).lower() == "wal"
        assert int(busy) >= 5000

    errors = []

    def _worker(idx: int):
        try:
            if idx % 2 == 0:
                store.save(s)
            else:
                loaded = store.load()
                assert loaded.log.verify() is True
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []

    # Optional PostgreSQL DATABASE_URL routing + roundtrip via SQLite-backed DB-API shim
    monkeypatch.setenv("DATABASE_URL", "postgresql://folioproof:secret@db.internal:5432/folioproof")
    pg_store, backend, _key = configured_state_store()
    assert backend == "postgresql"
    assert isinstance(pg_store, PostgresStateStore)

    pg_shim_file = tmp_path / "pg_shim.db"

    class _PgCursorShim:
        def __init__(self, cur):
            self._cur = cur

        def execute(self, sql, params=()):
            self._cur.execute(sql.replace("%s", "?"), params)

        def executemany(self, sql, seq):
            self._cur.executemany(sql.replace("%s", "?"), seq)

        def fetchone(self):
            return self._cur.fetchone()

        def fetchall(self):
            return self._cur.fetchall()

    class _PgConnShim:
        def __init__(self, path):
            self._conn = sqlite3.connect(str(path))

        def cursor(self):
            return _PgCursorShim(self._conn.cursor())

        def commit(self):
            self._conn.commit()

        def rollback(self):
            self._conn.rollback()

        def close(self):
            self._conn.close()

    pg_test_store = PostgresStateStore("postgresql://shim", connector=lambda _dsn: _PgConnShim(pg_shim_file))
    s_pg = Session()
    s_pg.add_comment("section", "Strengths", "PG roundtrip comment", "analyst_a", "MAKER")
    pg_test_store.save(s_pg)
    assert pg_test_store.has_saved_session() is True
    s_pg_loaded = pg_test_store.load()
    assert s_pg_loaded.log.verify() is True
    assert len(s_pg_loaded.comments) == 1
    assert s_pg_loaded.comments[0].text == "PG roundtrip comment"

    # Dockerfile & .dockerignore hygiene checks
    repo_root = Path(__file__).resolve().parent.parent
    dockerfile = (repo_root / "Dockerfile").read_text(encoding="utf-8")
    dockerignore = (repo_root / ".dockerignore").read_text(encoding="utf-8")
    assert "python:3.13-slim" in dockerfile
    assert "tesseract-ocr-hin" in dockerfile and "libreoffice-calc" in dockerfile
    assert "/health" in dockerfile
    for secret_path in (".env", "data/confidential/", "data/au_internal/", ".venv/"):
        assert secret_path in dockerignore
