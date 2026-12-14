"""Blind held-out IPO (Encube Ethicals, RHP 28 Nov 2026): the gold set was frozen before the first run.

These tests pin the honest blind result as a floor and, more importantly, the safety property: on an unfamiliar
layout the pipeline may miss fields, but it must never accept a wrong value and must keep the conclusion blocked.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verideal.recalc import find_soffice  # noqa: E402

RHP = ROOT / "data" / "blind_ipo" / "Encube_Ethicals_RHP_2026-11.pdf"
GOLD = ROOT / "bench" / "gold_set_encube_blind_v1.json"
REPORT = ROOT / "bench" / "blind_ipo_validation.json"


def test_blind_gold_set_was_frozen_before_the_run():
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    rep = json.loads(REPORT.read_text(encoding="utf-8"))
    assert 15 <= len(gold["fields"]) <= 20
    assert gold["frozen_at_utc"] < rep["generated_at"]
    assert rep["blind_protocol"]["code_changes_after_gold_set"].startswith("none")


def test_recorded_blind_result_has_no_wrong_values():
    rep = json.loads(REPORT.read_text(encoding="utf-8"))
    assert rep["wrong_values_accepted"] == 0
    assert set(rep["result_counts"]) <= {"MATCH", "MISSED"}


@pytest.mark.skipif(not RHP.exists(), reason="Encube Ethicals RHP not present")
def test_encube_now_a_development_set_never_accepts_a_wrong_value(tmp_path):
    from eval_second_ipo import run

    r = run(str(GOLD), str(RHP), None, str(tmp_path))
    results = [g["result"] for g in r["gold_rows"]]
    assert r["extraction"]["matched"] >= 20                     # after the multi-column parser (blind score was 2/20)
    assert not [x for x in results if x in ("WRONG_VALUE", "WRONG_UNIT", "UNVERIFIED_QUOTE")]
    assert r["conclusion_blocked"] is True
    if find_soffice():
        assert r["numerical"]["workbook_formula_errors"] == 0
