"""Generalisation beyond Tonbo: the issuer-agnostic ICDR layer and a second real IPO (TMC Transformers, RHP 27 Nov 2026)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from verideal.icdr_extractor import header_periods  # noqa: E402
from verideal.recalc import find_soffice  # noqa: E402

TMC_RHP = ROOT / "data" / "second_ipo" / "TMC_Transformers_RHP_2026-11-27.pdf"
TMC_AP = ROOT / "data" / "second_ipo" / "TMC_Transformers_Abridged_Prospectus_2026-11.pdf"
GOLD = ROOT / "bench" / "gold_set_second_ipo_v1.json"


@pytest.mark.parametrize("header,expected", [
    ("For the three months period ended on Fiscals June 30, 2026 2026 2025 2024 I. Revenue",
     ["Q1FY2027", "FY2026", "FY2025", "FY2024"]),
    ("For the three months ended June 30, 2026* Fiscal 2026 Fiscal 2025 Fiscal 2024",
     ["Q1FY2027", "FY2026", "FY2025", "FY2024"]),
    ("As at and for the Fiscal ended March 31, 2026 March 31, 2025 March 31, 2024",
     ["FY2026", "FY2025", "FY2024"]),
    ("For the six months ended September 30, 2026 Fiscal 2026 Fiscal 2025 Fiscal 2024",
     ["H1FY2027", "FY2026", "FY2025", "FY2024"]),
])
def test_header_periods_cover_common_rhp_layouts(header, expected):
    assert header_periods(header) == expected


def test_icdr_layer_has_no_issuer_specific_terms():
    src = (ROOT / "verideal" / "icdr_extractor.py").read_text(encoding="utf-8").lower()
    for term in ("tonbo", "tmc", "transformer", "thermal", "defence", "inc42"):
        assert not re.search(rf"\b{term}\b", src), term


def test_gold_set_is_hand_verified_and_spans_domains():
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    assert 15 <= len(gold["fields"]) <= 20
    assert len({f["domain"] for f in gold["fields"]}) >= 5
    assert all(f["source_document_id"] == "TMC-RHP" and f["pdf_page"] for f in gold["fields"])


@pytest.mark.skipif(not TMC_RHP.exists(), reason="TMC Transformers RHP not present")
def test_second_real_ipo_unmodified_pipeline(tmp_path):
    from eval_second_ipo import run

    r = run(str(GOLD), str(TMC_RHP), str(TMC_AP) if TMC_AP.exists() else None, str(tmp_path))
    assert r["extraction"]["scored_fields"] == 20
    assert r["extraction"]["matched"] == 20, [g for g in r["gold_rows"] if g["result"] != "MATCH"]
    assert r["extraction"]["verbatim_quote_pct"] == 100.0
    assert r["conclusion_blocked"] is True
    if find_soffice():
        assert r["numerical"]["workbook_formula_errors"] == 0
        assert r["numerical"]["numerical_accuracy_pct"] == 100.0
