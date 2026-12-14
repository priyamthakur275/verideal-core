"""True blind test on a 7th IPO (Carlsberg India Limited RHP): gold set frozen before first run, code frozen at 9df5cc7.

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

RHP = Path.home() / "Desktop" / "Blind_IPO7_RHP.pdf"
GOLD = ROOT / "bench" / "gold_set_blind7_v1.json"
REPORT = ROOT / "bench" / "blind_ipo7_validation.json"
POSTFIX_REPORT = ROOT / "bench" / "carlsberg_postfix_validation.json"


def test_blind7_protocol_recorded():
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    rep = json.loads(REPORT.read_text(encoding="utf-8"))
    gold_sha = hashlib.sha256(GOLD.read_bytes()).hexdigest()
    assert len(gold["fields"]) == 20
    assert gold["frozen_at_utc"] < rep["generated_at"]
    assert rep["blind_protocol"]["gold_set_sha256"] == gold_sha
    assert rep["blind_protocol"]["code_frozen_at_commit"] == "9df5cc7"
    assert rep["blind_protocol"]["code_fingerprint_before_and_after"].startswith("d5f1da475453a0b5d3714c4f887987be")
    assert rep["blind_protocol"]["code_changes_after_gold_set"] == "none"
    assert rep["extraction"]["matched"] == 10
    assert rep["wrong_values_accepted"] == 6
    assert rep["result_counts"] == {"MATCH": 10, "MISSED": 6, "WRONG_UNIT": 3, "WRONG_VALUE": 1}


@pytest.mark.skipif(not RHP.exists(), reason="Blind IPO 7 RHP not present")
def test_blind_ipo7_floor_and_safety_invariants(tmp_path):
    from eval_second_ipo import run

    r = run(str(GOLD), str(RHP), None, str(tmp_path))
    results = [g["result"] for g in r["gold_rows"]]
    assert r["extraction"]["matched"] >= 19                      # Stage B3 post-fix score (true blind 10/20 stays in blind_ipo7_validation.json)
    assert sum(1 for x in results if x == "WRONG_VALUE") == 0
    assert sum(1 for x in results if x == "WRONG_UNIT") == 0
    assert not [x for x in results if x == "UNVERIFIED_QUOTE"]
    assert r["conclusion_blocked"] is True
    if find_soffice():
        assert r["numerical"]["workbook_formula_errors"] == 0
        assert r["numerical"]["numerical_accuracy_pct"] == 100.0


def test_carlsberg_postfix_validation_recorded():
    assert POSTFIX_REPORT.exists()
    rep = json.loads(POSTFIX_REPORT.read_text(encoding="utf-8"))
    assert rep["extraction"]["matched"] >= 19
    assert rep["wrong_values_accepted"] == 0
    assert rep["numerical"]["workbook_formula_errors"] == 0
    assert rep["numerical"]["numerical_accuracy_pct"] == 100.0
    assert rep["conclusion_blocked"] is True
    assert len(rep["stage_b1_metrics"]["cash_and_cash_equivalents_records"]) >= 1
