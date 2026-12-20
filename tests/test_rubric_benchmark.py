"""Tests for AU Bank 7-criteria rubric benchmark, 60-field gold set, LLM cost table, and 1-click PDF export."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import eval_gold_set as E  # noqa: E402
from verideal import app as appmod  # noqa: E402
from verideal.models import AU_DOMAINS  # noqa: E402
from verideal.pipeline import FILINGS, REAL_FILINGS  # noqa: E402
from verideal.recalc import find_soffice  # noqa: E402

_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)


def H(u: str, r: str) -> dict[str, str]:
    return {"X-User": u, "X-Role": r}


def test_gold_set_au_v1_schema_and_balance():
    gold_path = ROOT / "bench" / "gold_set_au_v1.json"
    assert gold_path.exists()
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    assert gold["gold_set_id"] == "AU-TONBO-60-v1"
    fields = gold["fields"]
    assert len(fields) == 60
    domains = {f["domain"] for f in fields}
    assert domains == set(AU_DOMAINS)
    req_keys = {
        "field_name",
        "domain",
        "period",
        "expected_value",
        "unit",
        "source_file",
        "page_or_section",
        "mandatory_level",
    }
    for entry in fields:
        assert req_keys <= set(entry)
        assert entry["mandatory_level"] in {"CRITICAL", "NON_CRITICAL"}
        assert str(entry["expected_value"]) != ""


@pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")
def test_eval_gold_set_scores_all_7_criteria(tmp_path):
    card = E.run_eval(str(ROOT / "bench" / "gold_set_au_v1.json"), str(tmp_path), cold=False, draft=True)
    assert card["extraction"]["scored_fields"] == 60
    assert card["rubric"]["extraction_accuracy_pct"] >= 95.0
    assert card["rubric"]["source_traceability_pct"] == 100.0
    assert card["rubric"]["ic_note_completeness_pct"] >= 90.0
    if find_soffice():
        assert card["rubric"]["numerical_accuracy_pct"] == 100.0
        assert card["numerical"]["workbook_formula_errors"] == 0
    assert card["policy_compliance"]["rules_evaluated"] == 10
    assert card["policy_compliance"]["conclusion_blocked_guard_ok"] is True
    assert card["policy_compliance"]["policy_compliance_pct"] == 100.0
    assert card["productivity"]["time_saved_cold_pct"] >= 60.0
    assert card["usability_auditability"]["usability_auditability_pct"] == 100.0
    assert set(card["rubric_7_criteria"]) == {
        "extraction_accuracy",
        "numerical_accuracy",
        "source_traceability",
        "policy_compliance",
        "output_completeness",
        "productivity",
        "usability_auditability",
    }
    if find_soffice():
        assert card["weighted_score"]["all_targets_met"] is True
        assert card["weighted_score"]["score"] == 100.0


def test_bench_rubric_scorecard_and_api_state():
    sc_json = ROOT / "bench" / "rubric_scorecard.json"
    sc_md = ROOT / "bench" / "rubric_scorecard.md"
    trial_json = ROOT / "bench" / "productivity_trial.json"
    assert sc_json.exists() and sc_md.exists() and trial_json.exists()

    data = json.loads(sc_json.read_text(encoding="utf-8"))
    assert data["gold_set_id"] == "AU-TONBO-60-v1"
    assert data["weighted_score"]["score"] >= 95.0
    providers = {row["provider"] for row in data["llm_token_cost"]["provider_table"]}
    assert {"gemini", "openai_compatible", "ollama (local on-prem)", "offline_stub"} <= providers
    md = sc_md.read_text(encoding="utf-8")
    assert "AU Bank 7-Criteria Evaluation Rubric" in md
    assert "Per-IPO LLM Token & Cost Efficiency" in md

    appmod.reload_state()
    client = TestClient(appmod.app)
    st = client.get("/api/state", headers=H("analyst_a", "MAKER"))
    assert st.status_code == 200
    payload = st.json()
    assert payload["rubric_scorecard"]["gold_set_id"] == "AU-TONBO-60-v1"
    assert payload["rubric_scorecard"]["weighted_score"]["score"] == data["weighted_score"]["score"]

    html = client.get("/").text
    assert "Verified Rubric Scorecard" in html
    assert "/api/download/ic_note_pdf" in html


def test_ic_note_pdf_export_and_graceful_degradation(tmp_path, monkeypatch):
    monkeypatch.setattr(appmod, "OUT", tmp_path)
    appmod.reload_state()
    client = TestClient(appmod.app)

    if find_soffice():
        regen = client.post("/api/regenerate", headers=H("analyst_a", "MAKER"))
        assert regen.status_code == 200
        files = regen.json()
        assert "ic_note_pdf" in files and files["ic_note_pdf"].endswith(".pdf")

        pdf_dl = client.get("/api/download/ic_note_pdf", headers=H("analyst_a", "MAKER"))
        assert pdf_dl.status_code == 200
        assert pdf_dl.headers.get("content-type", "").startswith("application/pdf")
        assert pdf_dl.content[:4] == b"%PDF"

        named_dl = client.get(f"/api/download/{files['ic_note_pdf']}?u=analyst_a&r=MAKER")
        assert named_dl.status_code == 200 and named_dl.content[:4] == b"%PDF"

    # Graceful degradation when soffice is absent
    sub_dir = tmp_path / "no_soffice"
    monkeypatch.setattr(appmod, "OUT", sub_dir)
    monkeypatch.setattr("verideal.recalc.find_soffice", lambda: None)
    monkeypatch.setattr(appmod, "find_soffice", lambda: None)

    regen_no_lo = client.post("/api/regenerate", headers=H("analyst_a", "MAKER"))
    assert regen_no_lo.status_code == 200
    files_no_lo = regen_no_lo.json()
    assert set(files_no_lo) == {"ipo_working", "ic_note", "exception_report", "audit_trail"}

    pdf_missing = client.get("/api/download/ic_note_pdf", headers=H("analyst_a", "MAKER"))
    assert pdf_missing.status_code == 503


def test_live_llm_proof_logs_clean_and_violation_free():
    for fname in ("live_llm_extraction_result.json", "live_llm_narration_result.json"):
        p = ROOT / "bench" / fname
        assert p.exists()
        raw = p.read_text(encoding="utf-8")
        assert "AIza" not in raw and "sk-ant-" not in raw
        assert "Key Rating Drivers" not in raw
        data = json.loads(raw)
        if "guard_rejected_count" in data:
            assert data["guard_rejected_count"] == 0
            assert data["verbatim_verified_accepted_count"] >= 20
        if "all_passed_guard" in data:
            assert data["all_passed_guard"] is True
            assert data["audit_chain_verified"] is True
            assert all(s["guard_violations_count"] == 0 for s in data["sections"])
