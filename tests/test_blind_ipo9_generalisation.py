"""True blind test on a 9th IPO (Anjali LabTech Limited RHP): gold set frozen before first run, code frozen at baebd83.

Pins the recorded blind result and safety invariants honestly with zero tuning after freezing.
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

RHP = Path.home() / "Desktop" / "Blind_IPO9_RHP.pdf"
GOLD = ROOT / "bench" / "gold_set_blind9_v1.json"
REPORT = ROOT / "bench" / "blind_ipo9_validation.json"


def test_blind9_protocol_recorded():
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    rep = json.loads(REPORT.read_text(encoding="utf-8"))
    gold_sha = hashlib.sha256(GOLD.read_bytes()).hexdigest()
    assert len(gold["fields"]) == 20
    assert gold["selection_rule"]["chosen_issuer"] == "Anjali LabTech Limited"
    assert gold["frozen_at_utc"] < rep["generated_at"]
    assert rep["blind_protocol"]["gold_set_sha256"] == gold_sha
    assert rep["blind_protocol"]["code_frozen_at_commit"] == "baebd83"
    assert rep["blind_protocol"]["code_fingerprint_before_and_after"].startswith("579212f0d719da8f87f277e09e9fcca0")
    assert rep["blind_protocol"]["code_changes_after_gold_set"] == "none"
    assert rep["extraction"]["matched"] == 20
    assert rep["wrong_values_accepted"] == 0
    assert rep["result_counts"] == {"MATCH": 20, "MISSED": 0, "WRONG_UNIT": 0, "WRONG_VALUE": 0}
    assert rep["numerical"]["workbook_formula_errors"] == 0
    assert rep["numerical"]["formulas_reconciled"] == 26


@pytest.mark.skipif(not RHP.exists(), reason="Blind IPO 9 RHP not present")
def test_blind_ipo9_live_rerun(tmp_path):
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
