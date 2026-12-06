"""Deterministic cross-version prospectus diff engine (DRHP / DAP -> RHP).

Compares extracted records across two filing versions for the same `(field_name, period)`,
surfacing offer-size revisions (`CHANGED`), newly added interim/annual reporting periods (`NEW_PERIOD`),
and unchanged restated historical figures (`UNCHANGED`).
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .models import Confidentiality, DocumentRecord, ExtractedFieldRecord, SourceTier
from .store import FactStore

_REPORTING_PERIOD = re.compile(r"^(?:Q[1-4]|H[1-2]|[369]M)?FY\d{4}$", re.IGNORECASE)
_STATUS_ORDER = {"CHANGED": 0, "NEW_PERIOD": 1, "UNCHANGED": 2}


def _page_sort_key(rec: ExtractedFieldRecord) -> tuple[int, float, int]:
    known_unit = 0 if rec.unit != "UNKNOWN" else 1
    m = re.match(r"p\.(\d+)", rec.page_or_section or "")
    pg = int(m.group(1)) if m else 9999
    return (known_unit, -float(rec.confidence), pg)


def _records_by_key(store: FactStore, document_id: str) -> dict[tuple[str, str], ExtractedFieldRecord]:
    grouped: dict[tuple[str, str], list[ExtractedFieldRecord]] = {}
    for r in store.all_effective():
        if r.document_id == document_id and r.value is not None:
            grouped.setdefault((r.field_name, r.period), []).append(r)
    return {k: min(v, key=_page_sort_key) for k, v in grouped.items()}


def _fmt_val(val: Any, unit: str) -> str:
    if isinstance(val, Decimal):
        if unit == "shares" and val == val.to_integral():
            return f"{int(val):,} {unit}"
        if val == val.to_integral() and "." not in str(val):
            return f"{int(val):,} {unit}".strip()
        return f"{val:,.2f} {unit}".strip() if abs(val) >= 1000 else f"{val} {unit}".strip()
    return str(val)


def pick_filing_pair(
    store: FactStore,
    earlier_doc_id: str | None = None,
    later_doc_id: str | None = None,
) -> tuple[DocumentRecord | None, DocumentRecord | None]:
    """Select the earlier draft filing (e.g. Aug 2026 DRHP/DAP) and latest primary RHP filing."""
    if earlier_doc_id and later_doc_id:
        return store.documents.get(earlier_doc_id), store.documents.get(later_doc_id)

    filings = [
        d for d in store.documents.values()
        if d.source_tier in (SourceTier.RHP, SourceTier.OFFICIAL_FILING)
        and d.confidentiality == Confidentiality.PUBLIC
    ]
    if len(filings) < 2:
        return None, None

    by_date_asc = sorted(filings, key=lambda d: (str(d.version_or_date), int(d.source_tier)))
    earlier = store.documents.get(earlier_doc_id) if earlier_doc_id else by_date_asc[0]

    if later_doc_id:
        later = store.documents.get(later_doc_id)
    else:
        # Prefer Tier-1 RHP among the newest filings; otherwise newest official filing
        rhps = [d for d in filings if d.source_tier == SourceTier.RHP and d.document_id != earlier.document_id]
        if rhps:
            later = max(rhps, key=lambda d: str(d.version_or_date))
        else:
            candidates = [d for d in by_date_asc if d.document_id != earlier.document_id]
            later = candidates[-1] if candidates else None

    return earlier, later


def compute_version_diff(
    store: FactStore,
    earlier_doc_id: str | None = None,
    later_doc_id: str | None = None,
) -> dict[str, Any]:
    """Compare extracted records between `earlier_doc_id` and `later_doc_id`."""
    earlier_doc, later_doc = pick_filing_pair(store, earlier_doc_id, later_doc_id)
    if earlier_doc is None or later_doc is None:
        return {
            "available": False,
            "earlier_document": None,
            "later_document": None,
            "counts": {"CHANGED": 0, "NEW_PERIOD": 0, "UNCHANGED": 0, "total": 0},
            "rows": [],
        }

    early_map = _records_by_key(store, earlier_doc.document_id)
    late_map = _records_by_key(store, later_doc.document_id)
    early_periods = {period for _, period in early_map}

    rows: list[dict[str, Any]] = []

    # 1. Shared (field_name, period) pairs -> CHANGED or UNCHANGED
    for key in sorted(early_map.keys() & late_map.keys()):
        field_name, period = key
        er, lr = early_map[key], late_map[key]
        delta_abs: str | None = None
        delta_pct: float | None = None

        if isinstance(er.value, Decimal) and isinstance(lr.value, Decimal):
            diff_val = lr.value - er.value
            same = diff_val == 0
            if not same:
                status = "CHANGED"
                sign = "+" if diff_val > 0 else ""
                if lr.unit == "shares" and diff_val == diff_val.to_integral():
                    delta_abs = f"{sign}{int(diff_val):,}"
                else:
                    delta_abs = f"{sign}{diff_val}"
                if er.value != 0:
                    pct = (diff_val / abs(er.value) * Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    delta_pct = float(pct)
                    delta_display = f"{delta_abs} {lr.unit} ({sign}{pct}%)"
                else:
                    delta_display = f"{delta_abs} {lr.unit}"
            else:
                status = "UNCHANGED"
                delta_abs = "0"
                delta_pct = 0.0
                delta_display = "0 (0.00%)"
        else:
            same = str(er.value).strip() == str(lr.value).strip()
            status = "UNCHANGED" if same else "CHANGED"
            delta_display = "unchanged" if same else "text updated"

        rows.append({
            "field_name": field_name,
            "domain": lr.domain,
            "period": period,
            "unit": lr.unit,
            "earlier_value": str(er.value),
            "earlier_display": _fmt_val(er.value, er.unit),
            "earlier_page": er.page_or_section or "-",
            "earlier_record_id": er.record_id,
            "later_value": str(lr.value),
            "later_display": _fmt_val(lr.value, lr.unit),
            "later_page": lr.page_or_section or "-",
            "later_record_id": lr.record_id,
            "delta_abs": delta_abs,
            "delta_pct": delta_pct,
            "delta": delta_display,
            "status": status,
        })

    # 2. Newly added reporting periods in the later RHP (e.g., Q1FY2027 interim restated figures)
    for key in sorted(late_map.keys() - early_map.keys()):
        field_name, period = key
        if not (_REPORTING_PERIOD.match(period) and period not in early_periods):
            continue
        lr = late_map[key]
        is_loss = isinstance(lr.value, Decimal) and lr.value < 0
        rows.append({
            "field_name": field_name,
            "domain": lr.domain,
            "period": period,
            "unit": lr.unit,
            "earlier_value": None,
            "earlier_display": "Not in earlier filing",
            "earlier_page": "-",
            "earlier_record_id": None,
            "later_value": str(lr.value),
            "later_display": _fmt_val(lr.value, lr.unit),
            "later_page": lr.page_or_section or "-",
            "later_record_id": lr.record_id,
            "delta_abs": str(lr.value),
            "delta_pct": None,
            "delta": f"New {period} disclosure (loss)" if is_loss else f"New {period} disclosure",
            "status": "NEW_PERIOD",
        })

    rows.sort(key=lambda r: (_STATUS_ORDER[r["status"]], r["field_name"], r["period"]))

    counts = {
        "CHANGED": sum(1 for r in rows if r["status"] == "CHANGED"),
        "NEW_PERIOD": sum(1 for r in rows if r["status"] == "NEW_PERIOD"),
        "UNCHANGED": sum(1 for r in rows if r["status"] == "UNCHANGED"),
        "total": len(rows),
    }

    return {
        "available": True,
        "earlier_document": {
            "document_id": earlier_doc.document_id,
            "file_name": earlier_doc.file_name,
            "type": earlier_doc.type,
            "version_or_date": earlier_doc.version_or_date,
            "tier": int(earlier_doc.source_tier),
        },
        "later_document": {
            "document_id": later_doc.document_id,
            "file_name": later_doc.file_name,
            "type": later_doc.type,
            "version_or_date": later_doc.version_or_date,
            "tier": int(later_doc.source_tier),
        },
        "counts": counts,
        "rows": rows,
    }
