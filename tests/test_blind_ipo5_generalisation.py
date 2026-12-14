"""True blind test on a 5th IPO (Travelstack Tech Limited RHP): gold set frozen before first run, code frozen at 0d2eaae.

Pins the recorded blind result and the safety property: on an unseen layout, misses are allowed, wrong values are not.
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

RHP = Path.home() / "Desktop" / "Blind_IPO5_RHP.pdf"
GOLD = ROOT / "bench" / "gold_set_blind5_v1.json"
REPORT = ROOT / "bench" / "blind_ipo5_validation.json"


def test_blind5_protocol_recorded():
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    rep = json.loads(REPORT.read_text(encoding="utf-8"))
    gold_sha = hashlib.sha256(GOLD.read_bytes()).hexdigest()
    assert len(gold["fields"]) == 20
    assert gold["frozen_at_utc"] < rep["generated_at"]
    assert rep["blind_protocol"]["gold_set_sha256"] == gold_sha
    assert rep["blind_protocol"]["code_changes_after_gold_set"] == "none"
    assert rep["wrong_values_accepted"] == 0


@pytest.mark.skipif(not RHP.exists(), reason="Blind IPO 5 RHP not present")
def test_blind_ipo5_floor_and_no_wrong_values(tmp_path):
    from eval_second_ipo import run

    r = run(str(GOLD), str(RHP), None, str(tmp_path))
    results = [g["result"] for g in r["gold_rows"]]
    assert r["extraction"]["matched"] >= 19                      # recorded true blind score (95%)
    assert not [x for x in results if x in ("WRONG_VALUE", "WRONG_UNIT", "UNVERIFIED_QUOTE")]
    assert r["conclusion_blocked"] is True
    if find_soffice():
        assert r["numerical"]["workbook_formula_errors"] == 0
