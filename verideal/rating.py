"""Credit Rating Rationale ingestion (licensed source: AU's brief says 'use subject to licensing').

Only the rating-action header is kept: agency, rating symbol, outlook, date and rated-facility scope. The
rationale's analytical prose and financial tables are discarded at parse time and never stored, reproduced or
rendered. Each kept value must appear verbatim in its quoted evidence, like every other FolioProof record."""
from __future__ import annotations

import hashlib
import re
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

from .models import ExtractedFieldRecord, SourceTier, ValidationStatus
from .parsing import ParsedDocument, ParsedPage


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def parse_rationale(path: str | Path) -> ParsedDocument:
    """Return a one-'page' document holding only the rating-action header (licensing: nothing else is kept)."""
    path = Path(path)
    raw = path.read_bytes()
    p = _Text()
    p.feed(raw.decode("utf-8", errors="replace"))
    flat = re.sub(r"\s+", " ", " ".join(p.parts)).strip()
    start = flat.find("Rating Rationale")
    end = flat.find("Note: None of the Directors")
    header = flat[start:end].strip() if start >= 0 and end > start else ""
    return ParsedDocument(path.name, hashlib.sha256(raw).hexdigest(), 1,
                          [ParsedPage(1, None, header, "HTML_TEXT")])


SCALE_RE = r"(AAA|AA[+-]?|A[+-]?|BBB[+-]?|BB[+-]?|B[+-]?|C|D)"


def extract(doc: ParsedDocument, document_id: str, tier: SourceTier) -> list[ExtractedFieldRecord]:
    text = doc.page(1).text
    found = []
    lt = re.search(r"Long Term Rating (Crisil|CARE|ICRA|India Ratings|Acuite|Brickwork|Infomerics) " + SCALE_RE +
                   r"/(Stable|Positive|Negative|Developing)", text)
    date = re.search(r"((?:January|February|March|April|May|June|July|August|September|October|November|December) "
                     r"\d{1,2}, 20\d\d) \|", text)
    scope = re.search(r"Total Bank Loan Facilities Rated Rs\.?\s*([\d,.]+) Crore", text)
    period = "current"
    if lt:
        found += [("credit_rating", lt.group(2), "rating", lt.group(0)), ("rating_outlook", lt.group(3), "outlook", lt.group(0)),
                  ("rating_agency", lt.group(1), "agency", lt.group(0))]
    if date:
        found.append(("rating_date", date.group(1), "date", date.group(0)))
    if scope:
        found.append(("rated_bank_facilities", Decimal(scope.group(1).replace(",", "")) * 10, "INR_mn", scope.group(0)))
    recs = []
    for field, value, unit, ev in found:
        shown = str(value) if not isinstance(value, Decimal) else scope.group(1)
        if ev not in text or shown not in ev:          # same rule as every record: value inside verbatim evidence
            continue
        rid = f"{document_id}:{field}:{period}:rule:p1:{hashlib.sha256(ev.encode()).hexdigest()[:6]}"
        recs.append(ExtractedFieldRecord(
            record_id=rid, field_name=field, domain="issuer", value=value, unit=unit, period=period,
            source_file=doc.file_name, document_id=document_id, page_or_section="Rating Action header",
            confidence=Decimal("0.90"), validation_status=ValidationStatus.EXTRACTED, source_tier=tier,
            basis="bank_facilities_rating",
            note=f"rule extractor; HTML_TEXT; evidence: {ev[:160]}"))
    return recs
