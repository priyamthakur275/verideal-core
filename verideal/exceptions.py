"""Exception engine (Task 3): six categories, source hierarchy, and reviewer resolution that never
silently picks a value. Exception IDs are deterministic (category + subject), so a reviewer's
resolution survives every recalculation."""
from __future__ import annotations

import hashlib
from datetime import timedelta
from decimal import Decimal

from .models import (CalculatedMetricRecord, CheckStatus, ComplianceTestRecord, ExceptionCategory as C,
                     ExceptionRecord, ExceptionStatus, SourceTier, ValidationStatus, now_utc)
from .store import FactStore

LOW_CONFIDENCE = Decimal("0.80")
CONFLICT_TOLERANCE_PCT = Decimal("0.5")
MAX_SNAPSHOT_AGE = timedelta(hours=24)


def _cite(r) -> str:
    return f"{r.record_id}={r.value} [{r.source_file}, {r.page_or_section}, tier {int(r.source_tier)}]"


def exc_id(category: C, subject: str) -> str:
    return "EX-" + hashlib.sha256(f"{category.value}|{subject}".encode()).hexdigest()[:8].upper()


def detect(store: FactStore, mandatory: list[dict], metrics: list[CalculatedMetricRecord],
           tests: list[ComplianceTestRecord], resolutions: dict | None = None) -> list[ExceptionRecord]:
    resolutions = resolutions or {}
    out: list[ExceptionRecord] = []

    def add(cat, sev, subject, msg, evidence, action):
        eid = exc_id(cat, subject)
        e = ExceptionRecord(exception_id=eid, category=cat, severity=sev, subject=subject, message=msg,
                            evidence=evidence, required_action=action)
        if eid in resolutions:
            e = e.model_copy(update=resolutions[eid])
        out.append(e)

    recs = [r for r in store.all_effective() if r.source_tier != SourceTier.PREVIOUS_NOTE]

    # 1. Missing mandatory fields
    present = {r.field_name for r in recs if r.value is not None}
    for f in mandatory:
        if not any(p == f["field_name"] or p.startswith(f["field_name"] + "_") for p in present):
            add(C.MISSING_FIELD, f["criticality"], f["field_name"],
                f"Mandatory {f['domain']} field '{f['field_name']}' not found in any ingested source ({f['criticality']}).",
                [], "Locate in RHP / data package or mark NOT_APPLICABLE with reason. Never estimate.")

    # 2. Conflicting values (same field + period + unit differ beyond tolerance)
    groups: dict[tuple, list] = {}
    for r in recs:
        if isinstance(r.value, Decimal):
            groups.setdefault((r.field_name, r.period, r.unit), []).append(r)
    for (fname, period, _u), rs in groups.items():
        vals = sorted({r.value for r in rs})
        if len(vals) < 2:
            continue
        lo, hi = vals[0], vals[-1]
        spread = (hi - lo) / abs(lo) * 100 if lo else Decimal("Infinity")
        explicit_conflict = any(r.validation_status == ValidationStatus.CONFLICT for r in rs)
        if spread <= CONFLICT_TOLERANCE_PCT and not explicit_conflict:
            continue
        ranked = sorted(rs, key=lambda r: r.source_tier)
        top = ranked[0]
        add(C.CONFLICTING_VALUE, "HIGH", f"{fname} {period}",
            f"Sources disagree ({', '.join(str(v) for v in vals)}; spread {spread:.2f}%). Highest-tier source is "
            f"tier {int(top.source_tier)} ({top.source_file}). No value is used in calculations until a reviewer selects one.",
            [_cite(r) for r in ranked],
            "Reviewer selects value with rationale. Check for DRHP->RHP revisions and definition differences.")

    # 3. Stale market data
    for r in recs:
        if r.domain == "market" and r.source_tier == SourceTier.PUBLIC_SNAPSHOT:
            doc = store.documents.get(r.document_id) if r.document_id else None
            base_ref = (
                max(store.as_of, doc.ingestion_timestamp)
                if (doc is not None and doc.role == "UPLOADED_PUBLIC_SNAPSHOT")
                else store.as_of
            )
            as_of_ref = max(base_ref, r.retrieved_at) if r.retrieved_at is not None else base_ref
            when = r.data_as_of or r.retrieved_at
            stale_as_of = r.data_as_of is None or (as_of_ref - r.data_as_of) > MAX_SNAPSHOT_AGE
            stale_ret = r.retrieved_at is None or (base_ref - r.retrieved_at) > MAX_SNAPSHOT_AGE
            if when is None or stale_as_of or stale_ret:
                oldest = min((t for t in (r.data_as_of, r.retrieved_at) if t is not None), default=when)
                add(C.STALE_MARKET_DATA, "MEDIUM", r.record_id,
                    f"Market value describes {oldest.isoformat() if oldest else 'unknown time'}; older than "
                    f"{int(MAX_SNAPSHOT_AGE.total_seconds() // 3600)}h at as-of {as_of_ref.isoformat()}.",
                    [_cite(r)], "Refresh from an approved, time-stamped NSE/BSE snapshot.")

    # 4. Unsupported calculations
    for m in metrics:
        if m.exception_status != ExceptionStatus.OK:
            ev = [f"{k}: {v if isinstance(v, str) else v.get('value')}" for k, v in m.inputs.items()]
            add(C.UNSUPPORTED_CALCULATION, "MEDIUM", m.metric, f"{m.exception_status.value}: {m.note}".rstrip(": "),
                ev, "Provide comparable inputs, resolve the conflict, or exclude the metric from the note.")

    # 5. Low-confidence items, plus unverified public-snapshot inputs
    for r in recs:
        if r.confidence < LOW_CONFIDENCE or (r.source_tier == SourceTier.PUBLIC_SNAPSHOT
                                             and r.validation_status != ValidationStatus.VERIFIED):
            add(C.LOW_CONFIDENCE, "LOW" if r.confidence >= LOW_CONFIDENCE else "MEDIUM", r.record_id,
                f"Confidence {r.confidence}; tier {int(r.source_tier)} source. Show page image / excerpt to reviewer.",
                [_cite(r)], "Confirm against RHP or official exchange filing.")

    # 6. Policy breaches and policy uncertainty
    for t in tests:
        if t.status == CheckStatus.FAIL:
            add(C.POLICY_BREACH, "HIGH", t.rule, f"{t.rule} FAILED: {t.actual_value} vs {t.threshold}. {t.system_note}",
                [t.policy_clause], "Escalate; any exception requires documented approval authority.")
        elif t.status == CheckStatus.MANUAL_REVIEW:
            add(C.POLICY_BREACH, "MEDIUM", t.rule, f"{t.rule} cannot be decided automatically: {t.system_note}",
                [t.policy_clause], "Reviewer to supply missing input or decide manually.")
    return out


def resolve(exc: ExceptionRecord, selected_value: str, rationale: str, source: str, reviewer: str, log) -> ExceptionRecord:
    """Record the reviewer's decision on an exception (Task 3)."""
    if not rationale.strip() or not source.strip():
        raise ValueError("resolution needs a rationale and a source")
    resolved = exc.model_copy(update={"selected_value": selected_value, "rationale": rationale,
                                      "selected_source": source, "resolved_by": reviewer, "resolved_at": now_utc()})
    log.record("RESOLVE_EXCEPTION", reviewer, "CHECKER", rationale, before=f"{exc.exception_id} open",
               after=f"{exc.exception_id} -> {selected_value}", source_file=source)
    return resolved
