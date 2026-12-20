"""scripts/eval_gold_set.py and scripts/verify_setup.py run end to end and produce valid, honest reports."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import eval_gold_set as E  # noqa: E402
import verify_setup as V  # noqa: E402
from verideal.pipeline import FILINGS, REAL_FILINGS  # noqa: E402

_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)
_SKIP_TONBO = pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")

RUBRIC_KEYS = {"extraction_accuracy_pct", "numerical_accuracy_pct", "source_traceability_pct",
               "ic_note_completeness_pct", "end_to_end_runtime_s"}


@_SKIP_TONBO
def test_eval_cli_outputs_valid_rubric_json(tmp_path):
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "eval_gold_set.py"), "--gold",
                        str(ROOT / "data" / "gold_tonbo_starter.json"), "--out", str(tmp_path), "--json"],
                       cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert p.returncode == 0, p.stderr[-2000:]
    rubric = json.loads(p.stdout)
    assert set(rubric) == RUBRIC_KEYS
    card = json.loads((tmp_path / "scorecard.json").read_text())
    assert card["rubric"] == rubric and (tmp_path / "scorecard.md").read_text().startswith("# FolioProof rubric scorecard")
    assert card["extraction"]["scored_fields"] >= 27 and card["rubric"]["extraction_accuracy_pct"] >= 95
    assert card["rubric"]["source_traceability_pct"] == 100.0
    for v in rubric.values():
        assert v is None or isinstance(v, (int, float))


@_SKIP_TONBO
def test_eval_reports_misses_instead_of_hiding_them(tmp_path):
    gold = json.loads((ROOT / "data" / "gold_tonbo_starter.json").read_text())
    gold["fields"] = gold["fields"][:3] + [
        {"source_document_id": "TONBO-RHP", "field": "revenue_from_operations", "period": "FY2026", "expected": "9999.99",
         "unit": "INR_mn", "pdf_page": 94, "printed_page": "89", "tolerance_pct": 0},
        {"source_document_id": "TONBO-RHP", "field": "order_book", "period": "FY2026", "expected": "1",
         "unit": "INR_mn", "pdf_page": 1, "printed_page": None, "tolerance_pct": 0}]
    g = tmp_path / "g.json"
    g.write_text(json.dumps(gold))
    card = E.run_eval(str(g), None, draft=False)
    res = {f["field"] + f["period"]: f["result"] for f in card["extraction"]["fields"]}
    assert res["revenue_from_operationsFY2026"] == "WRONG_VALUE" and res["order_bookFY2026"] == "MISSED"
    assert card["rubric"]["extraction_accuracy_pct"] == 60.0
    assert "## Misses" in E.to_markdown(card)


def test_verify_setup_quick_json():
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_setup.py"), "--quick", "--json", "--who", "ci"],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    rep = json.loads(p.stdout)
    names = {c["check"] for c in rep["checks"]}
    assert {"Python >= 3.10", "Python packages", "Tesseract OCR", "LibreOffice (Excel recalculation)"} <= names
    assert rep["overall"] in ("OK", "WARN", "FAIL") and (p.returncode == 0) == (rep["overall"] != "FAIL")


def test_verify_setup_reports_missing_package(monkeypatch):
    monkeypatch.setattr(V, "PACKAGES", V.PACKAGES + [("definitely_not_installed_pkg", "nope-pkg")])
    row = next(r for r in V.run_checks() if r["check"] == "Python packages")
    assert row["status"] == "FAIL" and "nope-pkg" in row["detail"] and "requirements.txt" in row["fix"]
