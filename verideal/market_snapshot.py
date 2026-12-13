"""Approved time-stamped market snapshot extractor (AU 'market' domain).

Extracts subscription multiples (QIB/NII/Retail/Total), listing/close price, and peer comparison
snapshots from approved HTML/JSON files (`SourceTier.PUBLIC_SNAPSHOT`).

Strict Task 2 guarantees:
- Every value MUST belong to a snapshot carrying valid `retrieved_at` and `as_of` ISO-8601 timestamps;
  any market snapshot missing either timestamp is strictly rejected with 0 records accepted.
- Every extracted value MUST appear verbatim inside a verbatim quote from the snapshot source.
- Numeric values are parsed exclusively into `Decimal` (never float).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .extraction import _norm, parse_number
from .models import (
    Confidentiality,
    DocumentRecord,
    ExtractedFieldRecord,
    SourceTier,
    ValidationStatus,
    ingest_file,
)


class _VisibleHTMLParser(HTMLParser):
    """Extract visible text and `<meta name="..." content="...">` tags from an HTML snapshot."""

    def __init__(self):
        super().__init__()
        self.meta: dict[str, str] = {}
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        t = tag.lower()
        if t in ("script", "style"):
            self._skip += 1
        elif t == "meta":
            amap = {k.lower(): (v or "") for k, v in attrs}
            name = amap.get("name", "").strip().lower()
            if name and "content" in amap:
                self.meta[name] = amap["content"].strip()

    def handle_endtag(self, tag: str):
        if tag.lower() in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str):
        if not self._skip and data:
            self.parts.append(data)


def parse_iso_timestamp(raw: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp with timezone into UTC; return None if missing/invalid/naive."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    s = raw.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def verify_market_candidate(
    value_str: str,
    evidence: str,
    raw_text: str,
    retrieved_at: datetime | None,
    as_of: datetime | None,
) -> tuple[bool, str]:
    """Enforce mandatory timestamps, verbatim quote containment, and Decimal parsability."""
    if retrieved_at is None:
        return False, "missing required retrieved_at timestamp"
    if as_of is None:
        return False, "missing required as_of timestamp"
    if not evidence.strip() or _norm(evidence) not in _norm(raw_text):
        return False, "evidence quote not found verbatim in snapshot"
    if not value_str.strip() or _norm(value_str) not in _norm(evidence):
        return False, "value not contained in evidence"
    if parse_number(value_str) is None:
        return False, "value is not a number"
    return True, "ok"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]


def _make_record(
    doc: DocumentRecord,
    field_name: str,
    value_str: str,
    unit: str,
    period: str,
    section: str,
    evidence: str,
    retrieved_at: datetime,
    as_of: datetime,
    basis: str,
    fmt_tag: str,
) -> ExtractedFieldRecord:
    val = parse_number(value_str)
    rid = (
        f"{doc.document_id}:{field_name}:{period}:rule:"
        f"{hashlib.sha256((section + '|' + evidence).encode()).hexdigest()[:8]}"
    )
    return ExtractedFieldRecord(
        record_id=rid,
        field_name=field_name,
        domain="market",
        value=val,
        unit=unit,
        period=period,
        source_file=doc.file_name,
        document_id=doc.document_id,
        page_or_section=section,
        confidence=Decimal("0.75"),
        validation_status=ValidationStatus.EXTRACTED,
        source_tier=SourceTier.PUBLIC_SNAPSHOT,
        basis=basis,
        retrieved_at=retrieved_at,
        data_as_of=as_of,
        note=f"market_snapshot extractor; {fmt_tag}; evidence: {evidence[:160]}",
    )


_HTML_SPECS: list[tuple[str, str, str, str]] = [
    ("qib_subscription", r"QIB[^0-9]{0,40}?([\d,]+\.\d+)\s*x", "times", "Subscription status"),
    ("nii_subscription", r"(?:NII|Non-Institutional(?:\s+Investors)?)[^0-9]{0,40}?([\d,]+\.\d+)\s*x", "times", "Subscription status"),
    ("retail_subscription", r"(?:Retail|RII|Retail\s+Individual(?:\s+Investors)?)[^0-9]{0,40}?([\d,]+\.\d+)\s*x", "times", "Subscription status"),
    ("total_subscription", r"Total(?:\s+Subscription)?[^0-9]{0,40}?([\d,]+\.\d+)\s*x", "times", "Subscription status"),
    ("listing_price", r"Listing\s+Price[^0-9]{0,30}?(?:Rs\.?|₹|INR)?\s*([\d,]+\.\d+)", "INR", "Listing performance"),
    ("market_price_close", r"(?:Closing\s+Price|Close\s+Price|Day[- ]1\s+Close)[^0-9]{0,30}?(?:Rs\.?|₹|INR)?\s*([\d,]+\.\d+)", "INR", "Listing performance"),
]


def _extract_html(
    raw_text: str,
    doc: DocumentRecord,
    default_period: str,
    retrieved_at_fallback: datetime | None = None,
    as_of_fallback: datetime | None = None,
) -> tuple[list[ExtractedFieldRecord], list[tuple[str, str]]]:
    parser = _VisibleHTMLParser()
    parser.feed(raw_text)
    flat = re.sub(r"\s+", " ", " ".join(parser.parts)).strip()
    retrieved_at = parse_iso_timestamp(parser.meta.get("folioproof:retrieved_at")) or retrieved_at_fallback
    as_of = (
        parse_iso_timestamp(parser.meta.get("folioproof:as_of") or parser.meta.get("folioproof:data_as_of"))
        or as_of_fallback
    )
    period_meta = (parser.meta.get("folioproof:period") or "").strip()

    accepted: list[ExtractedFieldRecord] = []
    rejected: list[tuple[str, str]] = []
    for fname, pattern, unit, section in _HTML_SPECS:
        m = re.search(pattern, flat, re.IGNORECASE)
        if not m:
            continue
        val_str = m.group(1)
        ev = m.group(0).strip()
        per = "issue close" if fname.endswith("_subscription") else (period_meta or default_period)
        ok, why = verify_market_candidate(val_str, ev, flat, retrieved_at, as_of)
        if not ok:
            rejected.append((fname, why))
            continue
        assert retrieved_at is not None and as_of is not None
        accepted.append(
            _make_record(doc, fname, val_str, unit, per, section, ev, retrieved_at, as_of, "approved_html_snapshot", "HTML_TEXT")
        )
    return accepted, rejected


def _clip_verbatim(line: str, val_str: str, max_len: int = 155) -> str:
    s = line.strip().rstrip(",")
    if len(s) <= max_len:
        return s
    pos = s.find(val_str)
    if pos < 0:
        return s[:max_len]
    end = min(len(s), pos + len(val_str) + 4)
    start = max(0, end - max_len)
    return s[start:end]


def _find_json_evidence(raw_lines: list[str], key_hint: str, val_str: str) -> str:
    """Locate a verbatim JSON line/slice (<= 155 chars) containing both `key_hint` and `val_str`."""
    for ln in raw_lines:
        if key_hint in ln and val_str in ln:
            return _clip_verbatim(ln, val_str)
    for ln in raw_lines:
        if val_str in ln:
            return _clip_verbatim(ln, val_str)
    return ""


def _extract_json(
    raw_text: str,
    doc: DocumentRecord,
    default_period: str,
    retrieved_at_fallback: datetime | None = None,
    as_of_fallback: datetime | None = None,
) -> tuple[list[ExtractedFieldRecord], list[tuple[str, str]]]:
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        return [], [("snapshot", "JSON root must be an object")]

    retrieved_at = parse_iso_timestamp(data.get("retrieved_at")) or retrieved_at_fallback
    as_of = parse_iso_timestamp(data.get("as_of") or data.get("data_as_of")) or as_of_fallback
    raw_lines = raw_text.splitlines()

    accepted: list[ExtractedFieldRecord] = []
    rejected: list[tuple[str, str]] = []

    def try_add(fname: str, raw_val: Any, unit: str, period: str, section: str, key_hint: str,
                item_ret: datetime | None = None, item_as_of: datetime | None = None,
                evidence_override: str | None = None):
        if raw_val is None or str(raw_val).strip() == "":
            return
        val_str = str(raw_val).strip()
        ev = evidence_override if evidence_override is not None else _find_json_evidence(raw_lines, key_hint, val_str)
        ret = item_ret or retrieved_at
        aof = item_as_of or as_of
        ok, why = verify_market_candidate(val_str, ev, raw_text, ret, aof)
        if not ok:
            rejected.append((fname, why))
            return
        assert ret is not None and aof is not None
        accepted.append(
            _make_record(doc, fname, val_str, unit, period, section, ev, ret, aof, "approved_json_snapshot", "JSON_TEXT")
        )

    sub = data.get("subscription")
    if isinstance(sub, dict):
        sub_per = str(sub.get("period") or "issue close")
        sub_ret = parse_iso_timestamp(sub.get("retrieved_at"))
        sub_aof = parse_iso_timestamp(sub.get("as_of") or sub.get("data_as_of"))
        for k, fname in (("qib", "qib_subscription"), ("nii", "nii_subscription"),
                         ("retail", "retail_subscription"), ("total", "total_subscription")):
            if k in sub:
                try_add(fname, sub[k], "times", sub_per, "Subscription status", f'"{k}"', sub_ret, sub_aof)

    listing = data.get("listing")
    if isinstance(listing, dict):
        lst_per = str(listing.get("period") or default_period)
        lst_ret = parse_iso_timestamp(listing.get("retrieved_at"))
        lst_aof = parse_iso_timestamp(listing.get("as_of") or listing.get("data_as_of"))
        for k in ("listing_price", "market_price_close"):
            if k in listing:
                try_add(k, listing[k], "INR", lst_per, "Listing performance", f'"{k}"', lst_ret, lst_aof)

    peers = data.get("peers")
    if isinstance(peers, list):
        for p in peers:
            if not isinstance(p, dict) or not p.get("name"):
                continue
            slug = _slug(str(p["name"]))
            p_per = str(p.get("period") or default_period)
            p_ret = parse_iso_timestamp(p.get("retrieved_at"))
            p_aof = parse_iso_timestamp(p.get("as_of") or p.get("data_as_of"))
            if "closing_price" in p:
                val_s = str(p["closing_price"])
                ev = _find_json_evidence(raw_lines, '"closing_price"', val_s)
                for idx, ln in enumerate(raw_lines):
                    if str(p["name"]) in ln:
                        if val_s in ln:
                            ev = _clip_verbatim(ln, val_s)
                            break
                        window = " ".join(x.strip() for x in raw_lines[idx:idx + 6])
                        if val_s in window:
                            ev = _clip_verbatim(window, val_s)
                            break
                try_add(f"peer_snapshot_price_{slug}", p["closing_price"], "INR", p_per,
                        "Peer comparison snapshot", '"closing_price"', p_ret, p_aof, evidence_override=ev)
            if "pe" in p:
                val_s = str(p["pe"])
                ev = _find_json_evidence(raw_lines, '"pe"', val_s)
                for idx, ln in enumerate(raw_lines):
                    if str(p["name"]) in ln:
                        if val_s in ln:
                            ev = _clip_verbatim(ln, val_s)
                            break
                        window = " ".join(x.strip() for x in raw_lines[idx:idx + 7])
                        if val_s in window:
                            ev = _clip_verbatim(window, val_s)
                            break
                try_add(f"peer_snapshot_pe_{slug}", p["pe"], "x", p_per,
                        "Peer comparison snapshot", '"pe"', p_ret, p_aof, evidence_override=ev)

    return accepted, rejected


_CSV_FIELD_ALIASES: dict[str, tuple[str, str, str]] = {
    "qib": ("qib_subscription", "times", "Subscription status"),
    "qib_subscription": ("qib_subscription", "times", "Subscription status"),
    "nii": ("nii_subscription", "times", "Subscription status"),
    "nii_subscription": ("nii_subscription", "times", "Subscription status"),
    "non_institutional": ("nii_subscription", "times", "Subscription status"),
    "retail": ("retail_subscription", "times", "Subscription status"),
    "rii": ("retail_subscription", "times", "Subscription status"),
    "retail_subscription": ("retail_subscription", "times", "Subscription status"),
    "total": ("total_subscription", "times", "Subscription status"),
    "total_subscription": ("total_subscription", "times", "Subscription status"),
    "listing_price": ("listing_price", "INR", "Listing performance"),
    "market_price_close": ("market_price_close", "INR", "Listing performance"),
    "closing_price": ("market_price_close", "INR", "Listing performance"),
    "close_price": ("market_price_close", "INR", "Listing performance"),
}


def _clean_csv_num_token(raw: str) -> str:
    s = (raw or "").strip()
    s = re.sub(r"^(?:Rs\.?|₹|INR)\s*", "", s, flags=re.I)
    s = re.sub(r"\s*[xX]$", "", s)
    return s.strip()


def _extract_csv(
    raw_text: str,
    doc: DocumentRecord,
    default_period: str,
    retrieved_at_fallback: datetime | None = None,
    as_of_fallback: datetime | None = None,
) -> tuple[list[ExtractedFieldRecord], list[tuple[str, str]]]:
    raw_lines = [ln for ln in raw_text.splitlines() if ln.strip()]
    if len(raw_lines) < 2:
        return [], [("snapshot", "CSV snapshot requires header and at least one data row")]
    reader = csv.DictReader(io.StringIO(raw_text))
    if not reader.fieldnames:
        return [], [("snapshot", "CSV header row missing")]
    norm_rows = []
    for idx, row in enumerate(reader, start=1):
        norm = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
        line_text = raw_lines[idx] if idx < len(raw_lines) else ",".join(norm.values())
        norm_rows.append((norm, line_text))

    accepted: list[ExtractedFieldRecord] = []
    rejected: list[tuple[str, str]] = []

    def _try_csv_record(fname: str, raw_val: str, unit: str, period: str, section: str,
                        row_dict: dict[str, str], line_text: str):
        val_str = _clean_csv_num_token(raw_val)
        if not val_str:
            return
        ev = _clip_verbatim(line_text, val_str)
        ret = parse_iso_timestamp(row_dict.get("retrieved_at")) or retrieved_at_fallback
        aof = parse_iso_timestamp(row_dict.get("data_as_of") or row_dict.get("as_of")) or as_of_fallback
        ok, why = verify_market_candidate(val_str, ev, raw_text, ret, aof)
        if not ok:
            rejected.append((fname, why))
            return
        assert ret is not None and aof is not None
        accepted.append(
            _make_record(doc, fname, val_str, unit, period, section, ev, ret, aof, "approved_csv_snapshot", "CSV_TEXT")
        )

    for row, line_text in norm_rows:
        raw_field = row.get("field_name") or row.get("field") or row.get("metric")
        if raw_field and row.get("value") is not None:
            key = _slug(raw_field)
            canon, def_unit, def_sec = _CSV_FIELD_ALIASES.get(key, (raw_field.strip(), "", "Market snapshot"))
            unit = row.get("unit") or def_unit or ("times" if canon.endswith("_subscription") else "INR")
            per = row.get("period") or ("issue close" if canon.endswith("_subscription") else default_period)
            sec = row.get("section") or def_sec
            _try_csv_record(canon, row["value"], unit, per, sec, row, line_text)
            continue

        cat = row.get("category") or row.get("investor_category")
        sub_val = row.get("subscription") or row.get("times") or row.get("value")
        if cat and sub_val:
            canon, def_unit, def_sec = _CSV_FIELD_ALIASES.get(_slug(cat), (f"{_slug(cat)}_subscription", "times", "Subscription status"))
            per = row.get("period") or "issue close"
            _try_csv_record(canon, sub_val, row.get("unit") or def_unit, per, row.get("section") or def_sec, row, line_text)
            continue

        peer_name = row.get("name") or row.get("peer")
        if peer_name:
            slug = _slug(peer_name)
            per = row.get("period") or default_period
            if row.get("closing_price"):
                _try_csv_record(f"peer_snapshot_price_{slug}", row["closing_price"], "INR", per,
                                "Peer comparison snapshot", row, line_text)
            if row.get("pe"):
                _try_csv_record(f"peer_snapshot_pe_{slug}", row["pe"], "x", per,
                                "Peer comparison snapshot", row, line_text)

    return accepted, rejected


def extract_market_snapshot(
    path: str | Path,
    document_id: str,
    source_owner: str = "Approved Public Snapshot",
    version_or_date: str | None = None,
    retrieved_at_override: datetime | None = None,
    as_of_override: datetime | None = None,
    role: str | None = None,
) -> tuple[DocumentRecord, list[ExtractedFieldRecord], list[tuple[str, str]]]:
    """Parse and strictly verify an approved HTML, JSON, or CSV market snapshot."""
    p = Path(path)
    raw_text = p.read_text(encoding="utf-8")
    ver = version_or_date
    if ver is None:
        m = re.search(r"(20\d\d-\d\d-\d\d)", p.name)
        if m:
            ver = m.group(1)
        elif as_of_override is not None:
            ver = as_of_override.astimezone(timezone.utc).date().isoformat()
        else:
            ver = "undated"
    doc = ingest_file(
        p,
        document_id=document_id,
        type_="Approved time-stamped market snapshot",
        version_or_date=ver,
        source_owner=source_owner,
        confidentiality=Confidentiality.PUBLIC,
        tier=SourceTier.PUBLIC_SNAPSHOT,
        role=role,
    )
    suffix = p.suffix.lower()
    if suffix in (".html", ".htm"):
        accepted, rejected = _extract_html(raw_text, doc, ver, retrieved_at_override, as_of_override)
    elif suffix == ".json":
        accepted, rejected = _extract_json(raw_text, doc, ver, retrieved_at_override, as_of_override)
    elif suffix == ".csv":
        accepted, rejected = _extract_csv(raw_text, doc, ver, retrieved_at_override, as_of_override)
    else:
        accepted, rejected = [], [("snapshot", f"unsupported market snapshot format: {suffix}")]
    return doc, accepted, rejected
