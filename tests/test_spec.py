"""Tests mapped to AU Bank Theme 2 tasks. Reference values are hand-derivable from the cited inputs."""
import copy
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from verideal import models as M
from verideal.audit import AuditLog, Workflow
from verideal.calc import ratio, run_metrics
from verideal.exceptions import detect, resolve
from verideal.models import CheckStatus, ExceptionCategory, ExceptionStatus, SourceTier, ValidationStatus
from verideal.pipeline import DATA, FILINGS, REAL_FILINGS, run
from verideal.policy import evaluate
from verideal.store import FactStore, load_reference

_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)
_SKIP_TONBO = pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")

T0 = datetime(2026, 12, 6, 4, 30, tzinfo=timezone.utc)


def rec(rid, field, value, unit="INR_mn", period="FY2026", tier=SourceTier.OFFICIAL_FILING, conf="0.95",
        status=ValidationStatus.EXTRACTED, domain="financial", **kw):
    return M.ExtractedFieldRecord(record_id=rid, field_name=field, value=None if value is None else Decimal(value) if
                                  not isinstance(value, str) or value.replace('.', '', 1).lstrip('-').isdigit() else value,
                                  unit=unit, period=period, source_file="doc.pdf", page_or_section="p.1",
                                  confidence=Decimal(conf), validation_status=status, domain=domain, source_tier=tier, **kw)


def store(*recs):
    return FactStore([], list(recs), T0)


# ---------- Task 1: ingestion metadata ----------
def test_document_record_has_eight_mandatory_fields_and_sha256(tmp_path):
    p = tmp_path / "rhp.pdf"
    p.write_bytes(b"%PDF-1.4 test")
    d = M.ingest_file(p, "RHP-1", "RHP", "2026-10-10", "Issuer", M.Confidentiality.PUBLIC, SourceTier.RHP)
    for f in ["document_id", "file_name", "type", "version_or_date", "source_owner", "confidentiality", "checksum",
              "ingestion_timestamp"]:
        assert getattr(d, f) is not None
    assert d.checksum == "9fb06e5ab8bd41b0e81bd2c1d3c0f0c6ae2b0d0fd8bfbf89a48dde6ff8f5a46f"[:0] + __import__("hashlib").sha256(b"%PDF-1.4 test").hexdigest()


def test_snapshot_without_timestamp_rejected():
    with pytest.raises(ValueError):
        store(rec("px", "market_price_close", "100", tier=SourceTier.PUBLIC_SNAPSHOT, domain="market"))


# ---------- Task 2: canonical records ----------
def test_canonical_object_field_names():
    need = {
        M.ExtractedFieldRecord: ["field_name", "value", "unit", "period", "source_file", "page_or_section", "confidence", "validation_status"],
        M.CalculatedMetricRecord: ["metric", "result", "formula", "inputs", "period", "unit", "exception_status"],
        M.ComplianceTestRecord: ["rule", "policy_clause", "threshold", "actual_value", "status", "reviewer_note"],
        M.ICNoteSection: ["section_name", "verified_facts", "calculated_facts", "narrative", "sources", "reviewer_status"],
        M.AuditEvent: ["user_or_system_action", "timestamp", "before_value", "after_value", "reason", "version"],
    }
    for cls, fields in need.items():
        assert set(fields) <= set(cls.model_fields), cls.__name__


def test_missing_mandatory_field_flagged_critical_without_value():
    s = store(rec("a", "revenue_from_operations", "1"))
    ex = detect(s, [{"field_name": "credit_rating", "domain": "issuer", "criticality": "CRITICAL"}], [], [])
    assert ex[0].category == ExceptionCategory.MISSING_FIELD and ex[0].severity == "CRITICAL"


# ---------- Task 3: hierarchy and conflicts ----------
def test_conflict_raised_never_auto_selected_and_resolution_logged():
    s = store(rec("a", "net_worth", "5531.59", tier=SourceTier.OFFICIAL_FILING),
              rec("b", "net_worth", "5000", tier=SourceTier.PUBLIC_SNAPSHOT, conf="0.7", retrieved_at=T0))
    ex = [e for e in detect(s, [], [], []) if e.category == ExceptionCategory.CONFLICTING_VALUE]
    assert len(ex) == 1 and ex[0].selected_value is None and "until a reviewer selects one" in ex[0].message
    log = AuditLog()
    r = resolve(ex[0], "5531.59", "Primary filing outranks portal", "doc.pdf p.1", "reviewer_b", log)
    assert r.selected_value == "5531.59" and r.rationale and r.resolved_at and log.verify()
    with pytest.raises(ValueError):
        resolve(ex[0], "5000", "", "", "reviewer_b", log)


def test_rounding_difference_is_not_a_conflict():
    s = store(rec("a", "net_worth", "5531.59"), rec("b", "net_worth", "5531.60", tier=SourceTier.RHP))
    assert not [e for e in detect(s, [], [], []) if e.category == ExceptionCategory.CONFLICTING_VALUE]


def test_previous_note_is_never_factual_evidence():
    s = store(rec("num", "x", "10"), rec("den", "y", "5", tier=SourceTier.PREVIOUS_NOTE))
    m = ratio(s, "m", "num", "den", "x/y", "FY2026", "x")
    assert m.result is None and m.exception_status == ExceptionStatus.INADMISSIBLE_SOURCE


def test_stale_market_snapshot_flagged():
    s = store(rec("px", "market_price_close", "100", tier=SourceTier.PUBLIC_SNAPSHOT, domain="market",
                  retrieved_at=T0, data_as_of=T0 - timedelta(days=3)))
    assert any(e.category == ExceptionCategory.STALE_MARKET_DATA for e in detect(s, [], [], []))


# ---------- Task 4: deterministic calculation ----------
def test_division_by_zero_and_negative_denominator_flagged():
    s = store(rec("a", "x", "5"), rec("z", "y", "0"), rec("n", "w", "-3"))
    assert ratio(s, "m", "a", "z", "a/z", "p", "x").exception_status == ExceptionStatus.DIVISION_BY_ZERO
    assert ratio(s, "m", "a", "n", "a/n", "p", "x").exception_status == ExceptionStatus.NEGATIVE_DENOMINATOR


def test_non_comparable_units_and_basis():
    s = store(rec("a", "x", "362.65", unit="INR_cr"), rec("b", "x", "4690.80", period="FY2025"),
              rec("c", "x", "4690.80", period="FY2025", basis="standalone"), rec("d", "x", "100", basis="consolidated"))
    assert ratio(s, "m", "a", "b", "", "", "%").exception_status == ExceptionStatus.NON_COMPARABLE
    assert ratio(s, "m", "d", "c", "", "", "%", require_same_basis=True).exception_status == ExceptionStatus.NON_COMPARABLE


def test_calculations_are_unrounded():
    s = store(rec("a", "x", "1"), rec("b", "y", "3"))
    assert ratio(s, "m", "a", "b", "", "", "x").result == Decimal(1) / Decimal(3)


@_SKIP_TONBO
def test_tonbo_reference_values():
    res = run(demo_review=True)
    m = {x.metric: x.result for x in res["metrics"]}
    q = lambda v, p="0.01": v.quantize(Decimal(p))
    assert q(m["revenue_growth_FY2026"]) == Decimal("-22.69")      # 3626.48/4690.80-1
    assert q(m["revenue_growth_FY2025"]) == Decimal("9.55")        # 4690.80/4281.89-1
    assert q(m["pat_margin_FY2026"]) == Decimal("14.03")           # 508.80/3626.48
    assert q(m["gross_debt_to_net_worth_FY2026"]) == Decimal("0.21")  # 1160.64/5531.59
    assert q(m["return_on_net_worth_FY2026"]) == Decimal("9.20")   # 508.80/5531.59
    assert q(m["pe_at_issue_price_FY2026_diluted"]) == Decimal("78.83")  # 700/8.88
    assert m["post_issue_market_cap"] == Decimal("40097.47")       # 700 x 57,282,100 / 1e6 (exact)
    assert m["anchor_amount_computed"] == Decimal("2553.6091")     # 3,648,013 x 700 / 1e6 (exact)
    assert m["shares_implied_by_equity_capital"] == Decimal("57.28")  # 114.56 / 2 corroborates post-issue shares


def test_eps_fy24_flagged_non_comparable():
    res = run()
    e = [x for x in res["metrics"] if x.metric == "eps_basic_to_diluted_FY2024"][0]
    assert e.result.quantize(Decimal("0.01")) == Decimal("4.59")
    assert e.exception_status == ExceptionStatus.NON_COMPARABLE


# ---------- Task 4: policy checks ----------
def _policy():
    return json.loads((DATA / "policy_theme2.json").read_text())


def _tests_by_rule(**kw):
    res = run(**kw)
    return {t.rule: t for t in res["tests"]}, res


def test_all_seven_mandatory_checks_and_three_limits_present():
    t, _ = _tests_by_rule()
    for r in ["R1_CREDIT_RATING", "R2_POST_ISSUE_MCAP", "R3_PROFITABILITY_3Y", "R4_FREE_FLOAT", "R5_BANK_HOLDING",
              "R6_CONCENTRATION", "R7_STOP_LOSS", "L1_ISSUER_LIMIT", "L2_ANNUAL_IPO_LIMIT", "L3_CAPITAL_MARKET_EXPOSURE"]:
        assert r in t


@_SKIP_TONBO
def test_policy_outcomes_on_reference_and_synthetic_scenario():
    t0, _ = _tests_by_rule()
    assert t0["R3_PROFITABILITY_3Y"].status == CheckStatus.MANUAL_REVIEW    # FY26 PAT conflict unresolved
    assert t0["R4_FREE_FLOAT"].status == CheckStatus.MANUAL_REVIEW          # offer-size conflict unresolved
    t, res = _tests_by_rule(demo_review=True)
    from verideal.pipeline import RATING_FILE
    assert t["R1_CREDIT_RATING"].status == (CheckStatus.CONDITIONAL if RATING_FILE.exists()   # BBB+ Stable, unverified
                                            else CheckStatus.MANUAL_REVIEW)                   # rationale not ingested
    assert t["R2_POST_ISSUE_MCAP"].status == CheckStatus.CONDITIONAL         # Rs4,009.75 cr >= 2,000 but snapshot inputs
    assert t["R3_PROFITABILITY_3Y"].status == CheckStatus.CONDITIONAL        # profitable, not yet reviewer-verified
    assert t["R4_FREE_FLOAT"].status == CheckStatus.CONDITIONAL              # lower bound 21.25%
    assert t["R6_CONCENTRATION"].status == CheckStatus.FAIL                  # synthetic 45 + 10 > 50 cr
    assert t["R7_STOP_LOSS"].status == CheckStatus.MANUAL_REVIEW             # price snapshot stale
    assert "665.00" in t["R7_STOP_LOSS"].actual_value                        # 700 x 0.95
    assert res["conclusion"]["blocked"]


@_SKIP_TONBO
def test_reviewer_verification_turns_profitability_to_pass_without_mutating_source():
    t, res = _tests_by_rule(reviewer_verifies=True, demo_review=True)
    assert t["R3_PROFITABILITY_3Y"].status == CheckStatus.PASS
    rid = res["store"].resolve("restated_profit", "FY2026")[0].record_id
    assert res["store"].original(rid).validation_status == ValidationStatus.EXTRACTED
    assert res["store"].effective(rid).validation_status == ValidationStatus.VERIFIED


def test_rating_scale_and_outlook():
    s = load_reference(DATA / "tonbo_reference.json")
    ms = {m.metric: m for m in run_metrics(s)}
    for grade, outlook, expect in [("BBB-", "Stable", CheckStatus.CONDITIONAL), ("BB+", "Stable", CheckStatus.FAIL),
                                   ("A", "Negative", CheckStatus.FAIL)]:
        sc = {"label": "T", "credit_rating": {"grade": grade, "outlook": outlook}}
        tests, _, _ = evaluate(s, ms, _policy(), sc)
        assert {t.rule: t for t in tests}["R1_CREDIT_RATING"].status == expect


def test_bank_holding_threshold_is_strictly_below_one_percent():
    s = load_reference(DATA / "tonbo_reference.json")
    ms = {m.metric: m for m in run_metrics(s)}
    at_one_pct = str(Decimal("40097.47") / 100)            # exactly 1.00%
    tests, _, _ = evaluate(s, ms, _policy(), {"label": "T", "proposed_investment_inr_mn": at_one_pct})
    assert {t.rule: t for t in tests}["R5_BANK_HOLDING"].status == CheckStatus.FAIL


def test_cme_headroom_and_utilisation():
    res = run()
    e = {m.metric: m.result for m in res["exposure"]}
    assert e["cme_utilisation_after_investment"] == Decimal("88")         # (17500+100)/20000
    t = {x.rule: x for x in res["tests"]}
    assert "headroom Rs240.00 crore" in t["L3_CAPITAL_MARKET_EXPOSURE"].actual_value


def test_conclusion_blocked_when_policy_version_uncertain_even_if_all_pass():
    s = load_reference(DATA / "tonbo_reference.json")
    ms = {m.metric: m for m in run_metrics(s)}
    pol = _policy()
    _, _, c = evaluate(s, ms, pol, None)
    assert c["blocked"] and any("uncertain" in r for r in c["reasons"])


@_SKIP_TONBO
def test_conflict_blocks_metric_until_reviewer_selects():
    res = run()
    m = {x.metric: x for x in res["metrics"]}
    assert m["pat_margin_FY2026"].result is None
    assert m["pat_margin_FY2026"].exception_status == ExceptionStatus.UNRESOLVED_CONFLICT
    res2 = run(demo_review=True)
    m2 = {x.metric: x for x in res2["metrics"]}
    assert m2["pat_margin_FY2026"].result.quantize(Decimal("0.01")) == Decimal("14.03")
    resolved = [e for e in res2["exceptions"] if e.resolved]
    assert len(resolved) == 3 and all(e.rationale and e.resolved_by == "reviewer_b" for e in resolved)


def test_six_exception_categories_produced():
    res = run()
    assert {e.category for e in res["exceptions"]} == set(ExceptionCategory)


# ---------- Task 6: maker-checker and audit ----------
def test_maker_checker():
    log = AuditLog()
    wf = Workflow(log)
    wf.prepare("analyst_a")
    with pytest.raises(PermissionError):
        wf.approve("analyst_a", "CHECKER", "ok")
    with pytest.raises(PermissionError):
        wf.approve("reviewer_b", "MAKER", "ok")
    wf.approve("reviewer_b", "CHECKER", "Reviewed exceptions")
    assert wf.approved_by == "reviewer_b" and log.verify()


def test_correction_requires_reason_and_keeps_original():
    s = load_reference(DATA / "tonbo_reference.json")
    with pytest.raises(ValueError):
        s.apply_overlay("issue_price", "700", ValidationStatus.VERIFIED, "r", " ", 1)
    s.apply_overlay("issue_price", "701", ValidationStatus.VERIFIED, "r", "typo fix test", 1)
    assert s.original("issue_price").value == Decimal("700") and s.effective("issue_price").value == Decimal("701")


def test_audit_chain_detects_tampering():
    res = run()
    log = res["log"]
    assert log.verify()
    log.events[2] = log.events[2].model_copy(update={"reason": "edited"})
    assert not log.verify()


def test_ic_note_has_ten_sections_with_labelled_content():
    res = run(demo_review=True)
    names = [s.section_name for s in res["sections"]]
    assert len(names) == 10 and "Anchor assessment" in names and "Compliance status" in names
    fin = [s for s in res["sections"] if s.section_name == "Financial analysis"][0]
    assert all(f.startswith("[EXTRACTED]") for f in fin.verified_facts)
    assert all(f.startswith("[COMPUTED]") for f in fin.calculated_facts)
    assert all("[AI NARRATIVE]" in s.narrative or s.section_name.startswith("Recommendation")
               or (s.section_name == "Compliance status" and s.narrative.startswith("[RULES ENGINE]"))
               for s in res["sections"])
