"""Day 1: AU's real exposure file and transcribed policy plug in by environment variable, with no code change."""
import json

from openpyxl import load_workbook

from verideal.pipeline import DATA, Session, apply_demo_review, exception_report_md
from verideal.xlsx_export import build


def test_real_exposure_file_drops_synthetic_labels(tmp_path, monkeypatch):
    t = json.loads((DATA / "templates" / "au_exposure_template.json").read_text())
    # TEST FIXTURE values only (not AU data): just enough to run the limit checks
    t.update(label="TEST-FIXTURE-CME", proposed_investment_inr_mn="100", industry_group="Defence electronics",
             reviewed_by="test")
    t["exposures"] = {"industry_group_existing_inr_mn": "100", "issuer": {"limit_inr_mn": "250", "utilised_inr_mn": "0"},
                      "annual_ipo": {"limit_inr_mn": "5000", "utilised_inr_mn": "1000"},
                      "cme": {"limit_inr_mn": "20000", "utilised_inr_mn": "10000"}}
    f = tmp_path / "cme.json"
    f.write_text(json.dumps(t))
    monkeypatch.setenv("VERIDEAL_EXPOSURE_FILE", str(f))
    s = Session()
    apply_demo_review(s)
    r6 = next(x for x in s.tests if x.rule == "R6_CONCENTRATION")
    assert "ILLUSTRATIVE" not in r6.system_note and "TEST-FIXTURE-CME" in r6.system_note
    assert r6.status.value == "CONDITIONAL"                       # 10 + 10 cr <= 50 cr, pending verification
    res = s.as_dict()
    assert "Synthetic inputs are labelled" not in exception_report_md(res)
    build(res, str(tmp_path / "w.xlsx"))
    wb = load_workbook(tmp_path / "w.xlsx")
    assert "SYNTHETIC" not in str(wb["Limits"]["A9"].value)
    assert all("SYNTHETIC" not in str(c.value) for c in wb["Policy Tests"]["E"])
    monkeypatch.delenv("VERIDEAL_EXPOSURE_FILE")
    build(Session().as_dict(), str(tmp_path / "syn.xlsx"))           # sanity: the synthetic run is still tagged
    assert any("SYNTHETIC INPUT" in str(c.value) for c in load_workbook(tmp_path / "syn.xlsx")["Policy Tests"]["E"])


def test_policy_file_override(tmp_path, monkeypatch):
    p = json.loads((DATA / "policy_theme2.json").read_text())
    p["policy_version"] = "AU-POLICY-TEST"
    f = tmp_path / "policy.json"
    f.write_text(json.dumps(p))
    monkeypatch.setenv("VERIDEAL_POLICY_FILE", str(f))
    assert Session().policy["policy_version"] == "AU-POLICY-TEST"
