"""CHECKER-only Reset demo action: confirmation, audit logging, and pre-drafted IC note recovery."""
from __future__ import annotations

from fastapi.testclient import TestClient

from verideal import app as appmod


def H(u: str, r: str) -> dict[str, str]:
    return {"X-User": u, "X-Role": r}


def test_checker_reset_demo_logs_audit_and_predrafts(monkeypatch):
    monkeypatch.delenv("VERIDEAL_PREDRAFT", raising=False)
    monkeypatch.delenv("VERIDEAL_STATE_DB", raising=False)
    appmod.STATE["session"] = appmod.Session()
    client = TestClient(appmod.app)

    r = client.post(
        "/api/reset",
        data={"template": "mainboard", "reference": "true", "predraft": "true"},
        headers=H("checker_b", "CHECKER"),
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["audit_valid"] is True

    st = client.get("/api/state", headers=H("checker_b", "CHECKER")).json()
    assert st["audit_valid"] is True
    reset_events = [e for e in st["audit"] if e["user_or_system_action"] == "RESET_DEMO"]
    assert reset_events and reset_events[-1]["actor"] == "checker_b" and reset_events[-1]["role"] == "CHECKER"
    assert len(st["sections"]) == 10
    assert all(not (s["narrative"] or "").startswith("Not yet drafted") for s in st["sections"])


def test_viewer_cannot_reset_demo():
    client = TestClient(appmod.app)
    r = client.post(
        "/api/reset",
        data={"template": "mainboard", "reference": "true", "predraft": "true"},
        headers=H("viewer_c", "VIEWER"),
    )
    assert r.status_code == 403


def test_reset_demo_button_is_checker_only_in_ui():
    html = (appmod.ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert 'ui.role === "CHECKER"' in html
    assert '"Reset demo"' in html
    assert "predraft:true" in html
