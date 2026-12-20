"""Tests for opt-in SQLite state persistence (`verideal/persistence.py` + `VERIDEAL_STATE_DB`)."""
from __future__ import annotations

import sqlite3
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from tests.fixtures.make_fixture import build as build_fixture
from verideal import app as appmod
from verideal.models import ExceptionCategory, ValidationStatus
from verideal.persistence import SQLiteStateStore, configured_db_path
from verideal.pipeline import FILINGS, REAL_FILINGS, Session, apply_demo_review

_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)
_SKIP_TONBO = pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")

H = lambda u, r: {"X-User": u, "X-Role": r}


@pytest.fixture(autouse=True)
def _restore_in_memory_app_state():
    yield
    # Guarantee subsequent test modules see a clean in-memory default STATE after monkeypatch teardown
    appmod.STATE.clear()
    appmod.STATE.update({"session": Session(), "db_path": None})


def test_default_is_in_memory_without_sqlite(monkeypatch):
    monkeypatch.delenv("VERIDEAL_STATE_DB", raising=False)
    assert configured_db_path() is None
    appmod.reload_state()
    assert appmod.STATE.get("db_path") is None


@_SKIP_TONBO
def test_sqlite_store_roundtrip_preserves_overlays_conflicts_workflow_and_chain(tmp_path):
    db_file = tmp_path / "session.db"
    store = SQLiteStateStore(db_file)

    s = Session()
    apply_demo_review(s, reviewer="reviewer_b")

    # Verify a profit field and correct lot_size via non-destructive overlays
    pat_rec, _ = s.store.resolve("restated_profit", "FY2026")
    s.verify_field(pat_rec.record_id, "reviewer_b", "Confirmed on RHP restated statement")
    s.correct_field("lot_size", "22", "reviewer_b", "Addendum lot adjustment test")

    # Acknowledge a non-conflict exception as well
    non_conflict = next(e for e in s.exceptions if e.category != ExceptionCategory.CONFLICTING_VALUE and not e.resolved)
    s.acknowledge_exception(non_conflict.exception_id, "reviewer_b", "Reviewed and noted for IC")

    # Draft narratives + set manual narrative + complete maker-checker approval
    s.draft_narratives(author="analyst_a")
    s.set_narrative("Strengths", "[REVIEWER] Strong defence electronics margin profile per RHP.", "analyst_a")
    s.prepare("analyst_a")
    s.approve("reviewer_b", "CHECKER", "All conflicts resolved and checked")

    expected_events = len(s.log.events)
    expected_last_hash = s.log.events[-1].hash
    expected_version = s.log.version

    store.save(s)
    assert store.has_saved_session()

    # Reload into a brand-new Session instance
    reloaded = store.load()

    # 1. Immutable originals vs reviewer overlays
    assert reloaded.store.original("lot_size").value == Decimal("21")
    assert reloaded.store.effective("lot_size").value == Decimal("22")
    assert reloaded.store.effective("lot_size").validation_status == ValidationStatus.VERIFIED
    assert reloaded.store.original(pat_rec.record_id).validation_status == ValidationStatus.EXTRACTED
    assert reloaded.store.effective(pat_rec.record_id).validation_status == ValidationStatus.VERIFIED

    # 2. Conflict resolutions & derived metrics
    m = {x.metric: x.result for x in reloaded.metrics}
    assert m["pat_margin_FY2026"].quantize(Decimal("0.01")) == Decimal("14.03")
    resolved_ids = {e.exception_id for e in reloaded.exceptions if e.resolved}
    assert non_conflict.exception_id in resolved_ids
    assert len(resolved_ids) >= 4

    # 3. Narratives & workflow approvals
    sec_map = {sec.section_name: sec.narrative for sec in reloaded.sections}
    assert sec_map["Strengths"].startswith("[REVIEWER] Strong defence electronics")
    assert sec_map["Valuation"].startswith("[AI NARRATIVE]")
    assert reloaded.wf.prepared_by == "analyst_a"
    assert reloaded.wf.approved_by == "reviewer_b"

    # 4. SHA-256 hash-chained audit trail integrity + seamless continuation after reload
    assert len(reloaded.log.events) == expected_events
    assert reloaded.log.version == expected_version
    assert reloaded.log.events[-1].hash == expected_last_hash
    assert reloaded.log.verify() is True

    # Post-reload edit must invalidate prior approval and extend the valid hash chain
    reloaded.correct_field("lot_size", "23", "reviewer_b", "Post-restart correction")
    assert reloaded.wf.approved_by is None
    assert len(reloaded.log.events) == expected_events + 2  # CORRECT_FIELD + APPROVAL_INVALIDATED
    assert reloaded.log.verify() is True


@_SKIP_TONBO
def test_app_persists_across_server_restarts_and_detects_db_tampering(tmp_path, monkeypatch):
    db_file = tmp_path / "app_state.db"
    pdf_file = build_fixture(tmp_path / "syn_rhp.pdf")
    monkeypatch.setenv("VERIDEAL_STATE_DB", str(db_file))
    monkeypatch.delenv("VERIDEAL_LLM_PROVIDER", raising=False)

    appmod.reload_state()
    client = TestClient(appmod.app)

    # 1. Upload PDF, resolve a conflict, correct a field, draft narratives, prepare & approve
    with open(pdf_file, "rb") as fh:
        r = client.post(
            "/api/ingest",
            files={"file": ("syn_rhp.pdf", fh, "application/pdf")},
            data={"document_id": "SYN-PERSIST", "tier": "1", "doc_type": "RHP"},
            headers=H("analyst_a", "MAKER"),
        )
    assert r.status_code == 200

    st0 = client.get("/api/state", headers=H("reviewer_b", "CHECKER")).json()
    exc = next(e for e in st0["exceptions"] if e["subject"] == "restated_profit FY2026")
    rhp_pat = next(
        f["record_id"] for f in st0["fields"]
        if f["field_name"] == "restated_profit" and f["period"] == "FY2026" and f["document_id"] == "TONBO-RHP"
    )
    assert client.post(
        f"/api/exceptions/{exc['exception_id']}/resolve",
        data={"rationale": "RHP tier-1 restated table", "record_id": rhp_pat},
        headers=H("reviewer_b", "CHECKER"),
    ).status_code == 200

    assert client.post(
        "/api/fields/lot_size/correct",
        data={"value": "25", "reason": "Verified lot override"},
        headers=H("reviewer_b", "CHECKER"),
    ).status_code == 200

    assert client.post("/api/draft-narratives", headers=H("analyst_a", "MAKER")).status_code == 200
    assert client.post("/api/prepare", headers=H("analyst_a", "MAKER")).status_code == 200
    assert client.post(
        "/api/approve",
        data={"reason": "Checked all citations and exceptions"},
        headers=H("reviewer_b", "CHECKER"),
    ).status_code == 200

    pre_restart = client.get("/api/state", headers=H("reviewer_b", "CHECKER")).json()
    assert pre_restart["audit_valid"] is True
    assert pre_restart["workflow"] == {"prepared_by": "analyst_a", "approved_by": "reviewer_b"}

    # 2. Simulate full server restart: wipe in-memory session and reload from SQLite
    appmod.STATE.clear()
    appmod.reload_state()
    restarted_client = TestClient(appmod.app)

    post_restart = restarted_client.get("/api/state", headers=H("reviewer_b", "CHECKER")).json()
    assert post_restart["audit_valid"] is True
    assert len(post_restart["audit"]) == len(pre_restart["audit"])
    assert post_restart["workflow"] == {"prepared_by": "analyst_a", "approved_by": "reviewer_b"}

    lot_field = next(f for f in post_restart["fields"] if f["record_id"] == "lot_size")
    assert lot_field["value"] == "25" and lot_field["original_value"] == "21"

    pat_exc = next(e for e in post_restart["exceptions"] if e["exception_id"] == exc["exception_id"])
    assert pat_exc["resolved"] is True

    # Uploaded PDF page rendering also works after restart
    img = restarted_client.get("/api/page/SYN-PERSIST/2.png?q=1,234.56", headers=H("analyst_a", "MAKER"))
    assert img.status_code == 200 and img.content[:4] == b"\x89PNG"

    # 3. Tamper with an audit row in SQLite and verify restart flags broken hash chain
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute("UPDATE audit_events SET reason = 'TAMPERED' WHERE seq = 2")
        conn.commit()
    appmod.reload_state()
    tampered_state = restarted_client.get("/api/state", headers=H("reviewer_b", "CHECKER")).json()
    assert tampered_state["audit_valid"] is False


def test_reset_to_sme_template_persists_across_restart(tmp_path, monkeypatch):
    db_file = tmp_path / "sme_state.db"
    monkeypatch.setenv("VERIDEAL_STATE_DB", str(db_file))
    appmod.reload_state()
    client = TestClient(appmod.app)

    assert client.post(
        "/api/reset",
        data={"template": "sme", "reference": "true"},
        headers=H("analyst_a", "MAKER"),
    ).status_code == 200

    appmod.STATE.clear()
    appmod.reload_state()
    st = TestClient(appmod.app).get("/api/state", headers=H("analyst_a", "MAKER")).json()
    assert st["template_id"] == "SME"
    assert st["audit_valid"] is True
    assert any(sec["section_name"] == "Market-making arrangement" for sec in st["sections"])

