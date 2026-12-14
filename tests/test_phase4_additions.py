"""Tests for Phase 4 additions: SME IPO smoke validation report & human stopwatch trial tool."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FROZEN_VERIDEAL_MD5 = "f68c03f07195f235985d0ffeafd473c5"


def test_sme_smoke_validation_report_invariants():
    p = ROOT / "bench" / "sme_smoke_validation.json"
    assert p.exists(), "bench/sme_smoke_validation.json must exist"
    rep = json.loads(p.read_text(encoding="utf-8"))
    assert rep["template_id"] == "SME"
    assert rep["verideal_py_md5_before"] == FROZEN_VERIDEAL_MD5
    assert rep["verideal_py_md5_after"] == FROZEN_VERIDEAL_MD5
    assert rep["wrong_values_accepted"] == 0
    assert rep["unverified_quotes"] == 0
    assert rep["records_total"] >= 20
    assert rep["numerical"]["workbook_formula_errors"] == 0
    assert rep["numerical"]["numerical_accuracy_pct"] == 100.0
    assert rep["sme_checks"]["market_making_section_present"] is True
    assert rep["sme_checks"]["market_maker_exception_flagged"] is True
    assert rep["sme_checks"]["sme_eligibility_status"] == "PENDING"
    assert rep["sme_checks"]["conclusion_blocked"] is True
    assert rep["audit_chain_valid"] is True
    for k in ("ipo_working", "ic_note", "ic_note_pdf", "exception_report", "audit_trail"):
        assert rep["deliverables"][k]["ok"] is True


def test_record_human_trial_non_interactive(tmp_path):
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "record_human_trial.py"),
        "--non-interactive",
        "--analyst",
        "Sarim Ali",
        "--ipo",
        "travelstack",
        "--manual-min",
        "100.0",
        "--review-min",
        "20.0",
        "--pipeline-s",
        "40.40",
        "--out-dir",
        str(tmp_path),
    ]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    assert "PASTE INTO SLIDE 13:" in proc.stdout
    assert "Travelstack Tech Limited" in proc.stdout

    out_json = json.loads((tmp_path / "human_time_trial.json").read_text(encoding="utf-8"))
    assert out_json["analyst"] == "Sarim Ali"
    assert out_json["folioproof_total_min"] == 20.67
    assert out_json["time_saved_min"] == 79.33
    assert out_json["time_saved_pct"] == 79.3
    assert out_json["meets_au_60pct_target"] is True
    assert (tmp_path / "human_time_trial.md").exists()
