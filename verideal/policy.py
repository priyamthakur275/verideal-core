"""Policy-as-code (Task 4): the seven mandatory checks from the Theme 2 problem statement, plus
issuer / annual / capital-market-exposure limits with utilisation and headroom, and a conclusion
blocker. Thresholds live in data/policy_theme2.json, not in code or prompts."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from . import au_package as pkg
from .au_package import PENDING_PREFIX, Provenance
from .calc import fmt


def rs(x, places=2):
    return ("-" if x < 0 else "") + "Rs" + fmt(abs(x), places)
from .models import (CalculatedMetricRecord, CheckStatus, ComplianceTestRecord, ExceptionStatus,
                     ExtractedFieldRecord, SourceTier, ValidationStatus)
from .store import FactStore

RATING_SCALE = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-", "B+", "B", "B-",
                "C", "D"]


def _all_verified(recs: list[ExtractedFieldRecord]) -> bool:
    return all(r.validation_status == ValidationStatus.VERIFIED and r.source_tier <= SourceTier.ANCHOR_FILING
               for r in recs)


def _status(met: bool | None, recs_or_flags_ok: bool) -> CheckStatus:
    if met is None:
        return CheckStatus.MANUAL_REVIEW
    if not met:
        return CheckStatus.FAIL
    return CheckStatus.PASS if recs_or_flags_ok else CheckStatus.CONDITIONAL


def _ctr(rule_cfg, actual, status, note, *, is_synthetic: bool = False,
         clause_pending: bool = False, data_provenance: str = "") -> ComplianceTestRecord:
    return ComplianceTestRecord(
        rule=rule_cfg["rule"], policy_clause=rule_cfg["policy_clause"],
        threshold=rule_cfg["threshold"], actual_value=actual, status=status,
        system_note=note, is_synthetic=is_synthetic, clause_pending=clause_pending,
        data_provenance=data_provenance,
    )


def evaluate(store: FactStore, metrics: dict[str, CalculatedMetricRecord], policy: dict,
             scenario: dict | None) -> tuple[list[ComplianceTestRecord], list[CalculatedMetricRecord], dict]:
    R = {r["rule"]: r for r in policy["rules"]}
    tests: list[ComplianceTestRecord] = []
    exposure_metrics: list[CalculatedMetricRecord] = []
    ps = pkg.policy_stamp(policy)
    es = pkg.exposure_stamp(scenario)
    clauses_verified = ps.real and bool(policy.get("clause_references_verified"))
    syn = es is not None and es.level == Provenance.SYNTHETIC
    if scenario is None:
        syn_tag = ""
    elif syn and "SYNTHETIC" not in str(scenario.get("label", "")).upper():
        syn_tag = f" [SYNTHETIC inputs from {scenario['label']}]"
    else:
        syn_tag = f" [inputs from {scenario['label']}]"

    def _pend(cfg) -> bool:
        c = str(cfg.get("policy_clause") or "")
        return (not clauses_verified) or c.upper().startswith(PENDING_PREFIX)

    # R1 credit rating: a cited rating record wins over any scenario input
    cfg = R["R1_CREDIT_RATING"]
    g_rec, _ = store.resolve("credit_rating", "current")
    o_rec, _ = store.resolve("rating_outlook", "current")
    rating = (scenario or {}).get("credit_rating")
    if g_rec is not None and o_rec is not None:
        grade, outlook = str(g_rec.value), str(o_rec.value)
        met = (grade in RATING_SCALE and RATING_SCALE.index(grade) <= RATING_SCALE.index(cfg["min_rating"])
               and outlook == cfg["required_outlook"])
        d_rec, _ = store.resolve("rating_date", "current")
        a_rec, _ = store.resolve("rating_agency", "current")
        scope = " bank-loan facilities" if g_rec.basis == "bank_facilities_rating" else ""
        tests.append(_ctr(cfg, f"{a_rec.value + ' ' if a_rec else ''}{grade} ({outlook})", _status(met, _all_verified([g_rec, o_rec])),
                          f"From {g_rec.source_file} ({d_rec.value if d_rec else 'date n/a'}), a rating of{scope}. "
                          "Reviewer must confirm against AU's policy clause that this rating type satisfies the check.",
                          is_synthetic=False, clause_pending=_pend(cfg), data_provenance=ps.level.value))
    elif not rating:
        tests.append(_ctr(cfg, None, CheckStatus.MANUAL_REVIEW, "Credit rating not extracted (Rating Rationale not yet ingested).",
                          is_synthetic=False, clause_pending=_pend(cfg), data_provenance=ps.level.value))
    else:
        grade, outlook = rating.get("grade"), rating.get("outlook")
        met = (grade in RATING_SCALE and RATING_SCALE.index(grade) <= RATING_SCALE.index(cfg["min_rating"])
               and outlook == cfg["required_outlook"])
        tests.append(_ctr(cfg, f"{grade} ({outlook})", _status(met, not syn), "Rating input" + syn_tag,
                          is_synthetic=syn, clause_pending=_pend(cfg),
                          data_provenance=es.level.value if es else ps.level.value))

    # R2 post-issue market cap
    cfg = R["R2_POST_ISSUE_MCAP"]
    mc = metrics.get("post_issue_market_cap")
    if mc is None or mc.result is None:
        tests.append(_ctr(cfg, None, CheckStatus.MANUAL_REVIEW, "Market cap not computable.",
                          is_synthetic=False, clause_pending=_pend(cfg), data_provenance=ps.level.value))
    else:
        recs = [store.effective(v["record_id"]) for v in mc.inputs.values() if isinstance(v, dict)]
        met = mc.result >= Decimal(cfg["min_inr_mn"])
        srcs = "; ".join(f"{r.field_name}: {r.source_file} {r.page_or_section} (tier {int(r.source_tier)})" for r in recs if r)
        tests.append(_ctr(cfg, f"{rs(mc.result / 10)} crore", _status(met, _all_verified(recs)),
                          f"Issue price x post-issue shares. Sources: {srcs}. PASS needs reviewer verification.",
                          is_synthetic=False, clause_pending=_pend(cfg), data_provenance=ps.level.value))

    # R3 profitability, preceding three years
    cfg = R["R3_PROFITABILITY_3Y"]
    resolved = {p: store.resolve("restated_profit", p) for p in cfg["periods"]}
    gaps = [f"{p}: {st}" for p, (r, st) in resolved.items() if r is None]
    if gaps:
        tests.append(_ctr(cfg, None, CheckStatus.MANUAL_REVIEW,
                          "PAT not determinable for " + ", ".join(gaps) + " (missing or unresolved source conflict).",
                          is_synthetic=False, clause_pending=_pend(cfg), data_provenance=ps.level.value))
    else:
        chosen = [r for r, _ in resolved.values()]
        met = all(isinstance(r.value, Decimal) and r.value > 0 for r in chosen)
        actual = "; ".join(f"{r.period}: {rs(r.value)} mn" for r in chosen)
        primary = all(r.source_tier <= SourceTier.OFFICIAL_FILING for r in chosen)
        note = "PASS requires reviewer-verified primary-filing PAT for each year."
        q1, _ = store.resolve("restated_profit", "Q1FY2027")
        if q1 is not None and isinstance(q1.value, Decimal) and q1.value < 0:
            note += (f" Interim flag: three months to 30 Jun 2026 show a restated loss of {rs(-q1.value)} mn "
                     f"({q1.source_file}, {q1.page_or_section}); not annualised, revenue is H2-weighted per the RHP. "
                     "Reviewer judgement required.")
        tests.append(_ctr(cfg, actual, _status(met, _all_verified(chosen) and primary), note,
                          is_synthetic=False, clause_pending=_pend(cfg), data_provenance=ps.level.value))

    # R4 free float
    cfg = R["R4_FREE_FLOAT"]
    ff = (scenario or {}).get("free_float_post_issue_pct")
    lb = metrics.get("offer_shares_pct_of_post_issue")
    if ff is not None:
        tests.append(_ctr(cfg, f"{ff}%", _status(Decimal(str(ff)) >= Decimal(cfg["min_pct"]), not syn), "Stated free float" + syn_tag,
                          is_synthetic=syn, clause_pending=_pend(cfg),
                          data_provenance=es.level.value if es else ps.level.value))
    elif lb is not None and lb.result is not None:
        met = lb.result >= Decimal(cfg["min_pct"])
        tests.append(_ctr(cfg, f">= {fmt(lb.result)}% (lower bound)", CheckStatus.CONDITIONAL if met else CheckStatus.MANUAL_REVIEW,
                          "Post-issue public shareholding not yet extracted; lower bound = offer shares / post-issue shares. Confirm against the RHP shareholding pattern.",
                          is_synthetic=False, clause_pending=_pend(cfg), data_provenance=ps.level.value))
    else:
        tests.append(_ctr(cfg, None, CheckStatus.MANUAL_REVIEW, "Free float not computable.",
                          is_synthetic=False, clause_pending=_pend(cfg), data_provenance=ps.level.value))

    # R5 bank holding below 1%
    cfg = R["R5_BANK_HOLDING"]
    prop = (scenario or {}).get("proposed_investment_inr_mn")
    if prop in (None, "") or mc is None or mc.result is None:
        tests.append(_ctr(cfg, None, CheckStatus.MANUAL_REVIEW, "Proposed investment amount not provided.",
                          is_synthetic=syn, clause_pending=_pend(cfg),
                          data_provenance=es.level.value if es else "NONE"))
    else:
        pct = Decimal(str(prop)) / mc.result * 100
        exposure_metrics.append(CalculatedMetricRecord(metric="proposed_holding_pct_of_post_issue_equity", result=pct,
                                formula="Proposed investment / Post-issue market cap x 100",
                                inputs={"proposed_investment_inr_mn": str(prop) + syn_tag, "post_issue_market_cap": str(mc.result)},
                                period="post-issue", unit="%", exception_status=ExceptionStatus.OK))
        tests.append(_ctr(cfg, f"{fmt(pct, 4)}%", _status(pct < Decimal(cfg["max_pct_exclusive"]), False),
                          "Holding at issue price" + syn_tag,
                          is_synthetic=syn, clause_pending=_pend(cfg),
                          data_provenance=es.level.value if es else "NONE"))

    # R6 industry/group concentration
    cfg = R["R6_CONCENTRATION"]
    ex = (scenario or {}).get("exposures", {})
    ind_existing = ex.get("industry_group_existing_inr_mn")
    if prop in (None, "") or ind_existing in (None, ""):
        tests.append(_ctr(cfg, None, CheckStatus.MANUAL_REVIEW, "Industry/group exposure (CME summary) not provided.",
                          is_synthetic=syn, clause_pending=_pend(cfg),
                          data_provenance=es.level.value if es else "NONE"))
    else:
        tot = Decimal(str(ind_existing)) + Decimal(str(prop))
        cap = Decimal(cfg["max_inr_mn"])
        exposure_metrics.append(CalculatedMetricRecord(metric="industry_group_allotment_after_investment", result=tot,
                                formula="Existing industry/group exposure + Proposed investment",
                                inputs={"existing_inr_mn": str(ind_existing) + syn_tag, "proposed_inr_mn": str(prop)},
                                period=scenario["cme_summary_as_on"], unit="INR_mn", exception_status=ExceptionStatus.OK))
        tests.append(_ctr(cfg, f"{rs(tot / 10)} crore (headroom {rs((cap - tot) / 10)} crore)",
                          _status(tot <= cap, False),
                          (f"ILLUSTRATIVE: runs on labelled synthetic exposure inputs to demonstrate breach detection; "
                           f"not AU Bank's book and not an issuer policy failure. {scenario['industry_group']}{syn_tag}")
                          if syn else f"Existing exposure from {scenario['label']}. {scenario['industry_group']}",
                          is_synthetic=syn, clause_pending=_pend(cfg),
                          data_provenance=es.level.value if es else "NONE"))

    # R7 stop-loss 5% from acquisition price
    cfg = R["R7_STOP_LOSS"]
    acq = (scenario or {}).get("acquisition_price_inr")
    prices = [r for r in store.all_effective() if r.field_name == "market_price_close" and r.value is not None]
    px = max(prices, key=lambda r: (r.data_as_of or r.retrieved_at)) if prices else None
    if acq in (None, ""):
        tests.append(_ctr(cfg, None, CheckStatus.MANUAL_REVIEW, "No acquisition price: stop-loss not yet applicable.",
                          is_synthetic=False, clause_pending=_pend(cfg), data_provenance=ps.level.value))
    else:
        trigger = Decimal(str(acq)) * (1 - Decimal(cfg["stop_loss_pct"]) / 100)
        when = (px.data_as_of or px.retrieved_at) if px else None
        stale = when is None or (store.as_of - when) > timedelta(hours=cfg["max_snapshot_age_hours"])
        if px is None or stale:
            tests.append(_ctr(cfg, f"Trigger {rs(trigger)}; latest price stale", CheckStatus.MANUAL_REVIEW,
                              "Market price snapshot older than the allowed age: refresh before monitoring.",
                              is_synthetic=syn, clause_pending=_pend(cfg),
                              data_provenance=es.level.value if es else ps.level.value))
        else:
            tests.append(_ctr(cfg, f"Price {rs(px.value)} vs trigger {rs(trigger)}",
                              CheckStatus.FAIL if px.value <= trigger else CheckStatus.CONDITIONAL, "Stop-loss monitor",
                              is_synthetic=syn, clause_pending=_pend(cfg),
                              data_provenance=es.level.value if es else ps.level.value))

    # Limits: utilisation and headroom
    for lim in policy["limits"]:
        key = lim["exposure_key"]
        e = ex.get(key)
        tcfg = {"rule": lim["rule"], "policy_clause": lim["policy_clause"], "threshold": "Utilisation <= limit"}
        if prop in (None, "") or not e or e.get("limit_inr_mn") in (None, "") or e.get("utilised_inr_mn") in (None, ""):
            tests.append(_ctr(tcfg, None, CheckStatus.MANUAL_REVIEW, "Limit or utilisation not provided (CME summary pending).",
                              is_synthetic=syn, clause_pending=_pend(tcfg),
                              data_provenance=es.level.value if es else "NONE"))
            continue
        limit, used = Decimal(str(e["limit_inr_mn"])), Decimal(str(e["utilised_inr_mn"]))
        after = used + Decimal(str(prop))
        util = after / limit * 100 if limit > 0 else None
        exposure_metrics.append(CalculatedMetricRecord(metric=f"{key}_utilisation_after_investment", result=util,
                                formula="(Utilised + Proposed) / Limit x 100",
                                inputs={"limit_inr_mn": str(limit) + syn_tag, "utilised_inr_mn": str(used), "proposed_inr_mn": str(prop)},
                                period=scenario["cme_summary_as_on"], unit="%",
                                exception_status=ExceptionStatus.OK if limit > 0 else ExceptionStatus.DIVISION_BY_ZERO))
        tcfg["threshold"] = f"Utilisation <= {rs(limit / 10)} crore limit"
        tests.append(_ctr(tcfg, f"{fmt(util)}% used, headroom {rs((limit - after) / 10)} crore",
                          _status(after <= limit, False), syn_tag.strip(),
                          is_synthetic=syn, clause_pending=_pend(tcfg),
                          data_provenance=es.level.value if es else "NONE"))

    # Conclusion blocker
    reasons = []
    if not clauses_verified:
        reasons.append(f"Policy version {policy['policy_version']} uncertain: clause references pending")
    if es is not None and not es.real:
        reasons.append(f"Exposure provenance {es.level.value}: {es.reason}")
    for t in tests:
        if t.status != CheckStatus.PASS:
            reasons.append(f"{t.rule}: {t.status.value}")
    conclusion = {
        "blocked": bool(reasons),
        "text": ("AUTOMATED CONCLUSION BLOCKED - human review required" if reasons
                 else "All checks pass - package ready for human Investment Committee decision"),
        "reasons": reasons,
        "note": "FolioProof never recommends or executes an investment decision.",
    }
    return tests, exposure_metrics, conclusion
