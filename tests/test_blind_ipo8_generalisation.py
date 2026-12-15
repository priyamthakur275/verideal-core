"""True blind test on an 8th IPO (Atomberg Technologies Limited RHP): gold set frozen before first run, code frozen at 2bc4461.

Pins the recorded blind result and safety invariants honestly without post-hoc rule changes.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verideal.recalc import find_soffice  # noqa: E402

RHP = Path.home() / "Desktop" / "Blind_IPO8_RHP.pdf"
GOLD = ROOT / "bench" / "gold_set_blind8_v1.json"
REPORT = ROOT / "bench" / "blind_ipo8_validation.json"
POSTFIX_REPORT = ROOT / "bench" / "atomberg_postfix_validation.json"


def test_blind8_protocol_recorded():
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    rep = json.loads(REPORT.read_text(encoding="utf-8"))
    gold_sha = hashlib.sha256(GOLD.read_bytes()).hexdigest()
    assert len(gold["fields"]) == 20
    assert gold["frozen_at_utc"] < rep["generated_at"]
    assert rep["blind_protocol"]["gold_set_sha256"] == gold_sha
    assert rep["blind_protocol"]["code_frozen_at_commit"] == "2bc4461"
    assert rep["blind_protocol"]["code_fingerprint_before_and_after"].startswith("5d9a7b2da9c832574325d04d3adb702a")
    assert rep["blind_protocol"]["code_changes_after_gold_set"] == "none"
    assert rep["extraction"]["matched"] == 18
    assert rep["wrong_values_accepted"] == 0
    assert rep["result_counts"] == {"MATCH": 18, "MISSED": 2, "WRONG_UNIT": 0, "WRONG_VALUE": 0}


@pytest.mark.skipif(not RHP.exists(), reason="Blind IPO 8 RHP not present")
def test_blind_ipo8_floor_and_safety_invariants(tmp_path):
    from eval_second_ipo import run

    r = run(str(GOLD), str(RHP), None, str(tmp_path))
    results = [g["result"] for g in r["gold_rows"]]
    assert r["extraction"]["matched"] >= 20
    assert sum(1 for x in results if x == "WRONG_VALUE") == 0
    assert sum(1 for x in results if x == "WRONG_UNIT") == 0
    assert not [x for x in results if x == "UNVERIFIED_QUOTE"]
    assert r["conclusion_blocked"] is True
    if find_soffice():
        assert r["numerical"]["workbook_formula_errors"] == 0
        assert r["numerical"]["numerical_accuracy_pct"] == 100.0


def test_atomberg_postfix_validation_recorded():
    assert POSTFIX_REPORT.exists()
    rep = json.loads(POSTFIX_REPORT.read_text(encoding="utf-8"))
    assert rep["extraction"]["matched"] == 20
    assert rep["wrong_values_accepted"] == 0
    assert rep["numerical"]["workbook_formula_errors"] == 0
    assert rep["numerical"]["numerical_accuracy_pct"] == 100.0
    assert rep["conclusion_blocked"] is True
    assert rep["historical_blind_reference"]["blind_matched"] == 18
