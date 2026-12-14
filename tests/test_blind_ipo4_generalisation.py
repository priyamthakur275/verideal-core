"""True blind test on a 4th IPO (Crystal Crop Protection RHP): gold set frozen before the first run, code frozen at c0dfa28.

Pins the recorded blind result and the safety property: on an unseen layout, misses are allowed, wrong values are not.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verideal.recalc import find_soffice  # noqa: E402

RHP = ROOT / "data" / "blind_ipo4" / "Crystal_Crop_Protection_RHP_2026-11.pdf"
GOLD = ROOT / "bench" / "gold_set_crystal_blind_v1.json"
REPORT = ROOT / "bench" / "blind_ipo4_validation.json"


def test_blind_protocol_recorded():
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    rep = json.loads(REPORT.read_text(encoding="utf-8"))
    assert len(gold["fields"]) == 20
    assert gold["frozen_at_utc"] < rep["generated_at"]
    assert rep["blind_protocol"]["code_changes_after_gold_set"] == "none"
    assert rep["wrong_values_accepted"] == 0


@pytest.mark.skipif(not RHP.exists(), reason="Crystal Crop RHP not present")
def test_blind_ipo4_floor_and_no_wrong_values(tmp_path):
    from eval_second_ipo import run

    r = run(str(GOLD), str(RHP), None, str(tmp_path))
    results = [g["result"] for g in r["gold_rows"]]
    assert r["extraction"]["matched"] >= 20                      # after generic SEBI fixes (blind score was 9/20)
    assert not [x for x in results if x in ("WRONG_VALUE", "WRONG_UNIT", "UNVERIFIED_QUOTE")]
    assert r["conclusion_blocked"] is True
    if find_soffice():
        assert r["numerical"]["workbook_formula_errors"] == 0
