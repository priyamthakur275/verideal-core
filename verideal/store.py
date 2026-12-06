"""Fact store: loads ExtractedFieldRecords, applies the source hierarchy, and holds reviewer
overlays separately so original source records are never mutated (Task 6)."""
from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import (Confidentiality, DocumentRecord, ExtractedFieldRecord, SourceTier, ValidationStatus,
                     now_utc)


def _dec_or_str(v):
    if v is None:
        return None
    try:
        return Decimal(str(v))
    except InvalidOperation:
        return str(v)


class FactStore:
    def __init__(self, documents: list[DocumentRecord], records: list[ExtractedFieldRecord], as_of: datetime):
        self.documents = {d.document_id: d for d in documents}
        self.as_of = as_of
        self._records: dict[str, ExtractedFieldRecord] = {}
        for r in records:
            if r.record_id in self._records:
                raise ValueError(f"duplicate record_id {r.record_id}")
            if r.source_tier == SourceTier.PUBLIC_SNAPSHOT and r.retrieved_at is None:
                raise ValueError(f"{r.record_id}: public snapshot values must carry retrieved_at")
            self._records[r.record_id] = r
        self.overlays: dict[str, dict] = {}   # record_id -> {value, status, reviewer, rationale, version}
        self.selections: dict[tuple[str, str], str] = {}   # (field, period) -> record_id chosen by a reviewer

    # ---- add ingested records ------------------------------------------------------------------
    def add(self, documents: list[DocumentRecord], records: list[ExtractedFieldRecord]) -> None:
        for d in documents:
            self.documents[d.document_id] = d
        for r in records:
            if r.record_id in self._records:
                raise ValueError(f"duplicate record_id {r.record_id}")
            if r.source_tier == SourceTier.PUBLIC_SNAPSHOT and r.retrieved_at is None:
                raise ValueError(f"{r.record_id}: public snapshot values must carry retrieved_at")
            self._records[r.record_id] = r

    # ---- resolution under the source hierarchy -------------------------------------------------
    def candidates(self, field_name: str, period: str) -> list[ExtractedFieldRecord]:
        return [r for r in self.all_effective() if r.field_name == field_name and r.period == period
                and r.value is not None and r.source_tier != SourceTier.PREVIOUS_NOTE]

    def select(self, field_name: str, period: str, record_id: str) -> None:
        r = self.effective(record_id)
        if r is None or r.field_name != field_name or r.period != period:
            raise ValueError("selected record does not match field and period")
        self.selections[(field_name, period)] = record_id

    def resolve(self, field_name: str, period: str, tolerance_pct: Decimal = Decimal("0.5")):
        """Returns (record | None, status). Status: SELECTED (reviewer chose), OK (all sources agree),
        MISSING, or CONFLICT (sources disagree and nobody has chosen: never auto-picked)."""
        key = (field_name, period)
        if key in self.selections:
            return self.effective(self.selections[key]), "SELECTED"
        cands = self.candidates(field_name, period)
        if not cands:
            return None, "MISSING"
        vals = [c.value for c in cands]
        if all(isinstance(v, Decimal) for v in vals):
            lo, hi = min(vals), max(vals)
            agree = lo == hi or (lo != 0 and abs(hi - lo) / abs(lo) * 100 <= tolerance_pct)
        else:
            agree = len({str(v) for v in vals}) == 1
        if not agree:
            return None, "CONFLICT"
        top = min(int(r.source_tier) for r in cands)
        same_tier = [r for r in cands if int(r.source_tier) == top]

        def newest(r):     # within a tier, the latest filing wins (RHP-stage documents over the earlier draft)
            d = self.documents.get(r.document_id)
            return (str(d.version_or_date) if d is not None else "", r.confidence)
        return max(same_tier, key=newest), "OK"

    # ---- read API ---------------------------------------------------------------------------
    def original(self, record_id: str) -> ExtractedFieldRecord | None:
        return self._records.get(record_id)

    def effective(self, record_id: str) -> ExtractedFieldRecord | None:
        """Original record with any reviewer overlay applied (as a new object)."""
        r = self._records.get(record_id)
        if r is None:
            return None
        ov = self.overlays.get(record_id)
        if not ov:
            return r
        return r.model_copy(update={"value": ov["value"], "validation_status": ov["status"]})

    def all_effective(self) -> list[ExtractedFieldRecord]:
        return [self.effective(k) for k in self._records]

    def by_field(self, field_name: str, period: str | None = None) -> list[ExtractedFieldRecord]:
        return [r for r in self.all_effective()
                if r.field_name == field_name and (period is None or r.period == period)]

    def admissible(self, record_id: str) -> ExtractedFieldRecord | None:
        """Previous notes/workings (tier 6) are format/logic references only, never factual evidence."""
        r = self.effective(record_id)
        if r is None or r.source_tier == SourceTier.PREVIOUS_NOTE:
            return None
        return r

    # ---- reviewer overlay (no mutation of source) -------------------------------------------
    def apply_overlay(self, record_id: str, value, status: ValidationStatus, reviewer: str, rationale: str,
                      version: int) -> tuple[ExtractedFieldRecord, ExtractedFieldRecord]:
        if not rationale.strip():
            raise ValueError("a correction or verification needs a captured reason")
        before = self.effective(record_id)
        if before is None:
            raise KeyError(record_id)
        self.overlays[record_id] = {"value": _dec_or_str(value), "status": status, "reviewer": reviewer,
                                    "rationale": rationale, "version": version}
        return before, self.effective(record_id)


def load_reference(path: str | Path) -> FactStore:
    d = json.loads(Path(path).read_text())
    docs = []
    for x in d["documents"]:
        docs.append(DocumentRecord(document_id=x["document_id"], file_name=x["file_name"], type=x["type"],
                                   version_or_date=x["version_or_date"], source_owner=x["source_owner"],
                                   confidentiality=Confidentiality(x["confidentiality"]),
                                   checksum="NOT_COMPUTED: original file not held in this environment",
                                   ingestion_timestamp=now_utc(), source_tier=SourceTier(x["source_tier"])))
    dmap = {x.document_id: x for x in docs}
    recs = []
    for f in d["fields"]:
        doc = dmap[f["document_id"]]
        recs.append(ExtractedFieldRecord(
            record_id=f["record_id"], field_name=f["field_name"], domain=f["domain"], value=_dec_or_str(f["value"]),
            unit=f["unit"], period=f["period"], source_file=doc.file_name, document_id=doc.document_id,
            page_or_section=f.get("page_or_section"), confidence=Decimal(f["confidence"]),
            validation_status=ValidationStatus(f.get("validation_status", "EXTRACTED")),
            source_tier=SourceTier(f["source_tier"]), basis=f.get("basis", ""),
            retrieved_at=f.get("retrieved_at"), data_as_of=f.get("data_as_of"), note=f.get("note", "")))
    return FactStore(docs, recs, datetime.fromisoformat(d["as_of"]))
