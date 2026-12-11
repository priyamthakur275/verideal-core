"""Multi-page English + Hindi OCR for AU's scanned package (13-page Investment Policy extract, 12-Oct-2026
Financial Express / Jansatta price-band ads), with page-level word bounding boxes for the ProofGraph
Cropped Box View and a cross-language price-band check.

Rules:
- Every page keeps its 1-based PDF page index and any printed page number.
- Word boxes are stored in PDF points (72/inch, origin top-left, same space as PyMuPDF), so the existing
  page renderer can draw them; image inputs use pixel space and say so.
- OCR confidence is capped at 0.85 and every OCR value is EXTRACTED (never VERIFIED) until a Checker reviews it.
- When Hindi and English copies disagree on a figure, the records are marked CONFLICT.
- Numbers are parsed into Decimal; no model is involved.
"""
from __future__ import annotations

import difflib
import hashlib
import io
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pymupdf
import pytesseract
from PIL import Image

from .models import ExtractedFieldRecord, SourceTier, ValidationStatus
from .parsing import configure_tesseract, detect_printed_page

OCR_CONFIDENCE_CAP = Decimal("0.85")
DEFAULT_LANG = "eng+hin"
DEFAULT_DPI = 300
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
OCR_CACHE_VERSION = 1

configure_tesseract()


@dataclass
class OcrWord:
    text: str
    conf: float                                   # Tesseract 0-100
    bbox: tuple[float, float, float, float]       # x0, y0, x1, y1 in the page coordinate space
    line_key: str                                 # block.par.line


@dataclass
class OcrLine:
    text: str
    conf: float
    bbox: tuple[float, float, float, float]
    word_start: int
    word_end: int                                 # exclusive


@dataclass
class OcrPage:
    pdf_page: int
    printed_page: str | None
    width: float
    height: float
    coord_space: str                              # "pdf_points" | "pixels"
    text: str
    mean_conf: float | None
    words: list[OcrWord] = field(default_factory=list)
    lines: list[OcrLine] = field(default_factory=list)

    @property
    def capped_confidence(self) -> Decimal:
        return cap_confidence(self.mean_conf)


@dataclass
class OcrDocument:
    file_name: str
    checksum: str
    lang: str
    dpi: int
    page_count: int
    pages: list[OcrPage]

    def page(self, n: int) -> OcrPage:
        return self.pages[n - 1]

    @property
    def mean_conf(self) -> float | None:
        c = [p.mean_conf for p in self.pages if p.mean_conf is not None]
        return sum(c) / len(c) if c else None

    def to_json(self) -> str:
        return json.dumps({"v": OCR_CACHE_VERSION, **asdict(self)}, ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "OcrDocument":
        d = json.loads(s)
        d.pop("v", None)
        pages = []
        for p in d.pop("pages"):
            words = [OcrWord(w["text"], w["conf"], tuple(w["bbox"]), w["line_key"]) for w in p.pop("words")]
            lines = [OcrLine(ln["text"], ln["conf"], tuple(ln["bbox"]), ln["word_start"], ln["word_end"])
                     for ln in p.pop("lines")]
            pages.append(OcrPage(**p, words=words, lines=lines))
        return cls(**d, pages=pages)


def cap_confidence(mean_conf_0_100: float | None) -> Decimal:
    """Tesseract mean word confidence (0-100) -> Decimal 0..0.85. Unknown confidence -> 0."""
    if mean_conf_0_100 is None:
        return Decimal("0")
    c = (Decimal(str(mean_conf_0_100)) / 100).quantize(Decimal("0.01"))
    return max(Decimal("0"), min(c, OCR_CONFIDENCE_CAP))


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _ocr_image(img: Image.Image, lang: str, scale: float, pdf_page: int, page_w: float, page_h: float,
               coord_space: str) -> OcrPage:
    """scale converts image pixels to the page coordinate space (72/dpi for PDF pages, 1 for images)."""
    d = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
    words: list[OcrWord] = []
    for i, t in enumerate(d["text"]):
        t = (t or "").strip()
        c = float(d["conf"][i])
        if not t or c < 0:
            continue
        x, y, w, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
        words.append(OcrWord(t, c, (round(x * scale, 2), round(y * scale, 2), round((x + w) * scale, 2),
                                    round((y + h) * scale, 2)),
                             f"{d['block_num'][i]}.{d['par_num'][i]}.{d['line_num'][i]}"))
    lines: list[OcrLine] = []
    i = 0
    while i < len(words):
        j = i
        while j < len(words) and words[j].line_key == words[i].line_key:
            j += 1
        seg = words[i:j]
        lines.append(OcrLine(" ".join(w.text for w in seg), sum(w.conf for w in seg) / len(seg),
                             (min(w.bbox[0] for w in seg), min(w.bbox[1] for w in seg),
                              max(w.bbox[2] for w in seg), max(w.bbox[3] for w in seg)), i, j))
        i = j
    text = "\n".join(ln.text for ln in lines)
    confs = [w.conf for w in words]
    return OcrPage(pdf_page=pdf_page, printed_page=detect_printed_page(text), width=round(page_w, 2),
                   height=round(page_h, 2), coord_space=coord_space, text=text,
                   mean_conf=(sum(confs) / len(confs)) if confs else None, words=words, lines=lines)


def ocr_document(path: str | Path, lang: str = DEFAULT_LANG, dpi: int = DEFAULT_DPI,
                 cache_dir: str | Path | None = None, max_pages: int | None = None) -> OcrDocument:
    """OCR every page of a scanned PDF (or every frame of a PNG/JPG/TIFF). Cached by SHA-256 + lang + dpi."""
    path = Path(path)
    checksum = _sha(path)
    cache = Path(cache_dir) / f"ocr_{checksum}_{lang.replace('+', '-')}_{dpi}.json" if cache_dir else None
    if cache is not None and cache.exists() and max_pages is None:
        doc = OcrDocument.from_json(cache.read_text(encoding="utf-8"))
        doc.file_name = path.name
        return doc
    pages: list[OcrPage] = []
    if path.suffix.lower() in IMAGE_EXT:
        im = Image.open(path)
        n = getattr(im, "n_frames", 1)
        for k in range(n if max_pages is None else min(n, max_pages)):
            im.seek(k)
            frame = im.convert("RGB")
            pages.append(_ocr_image(frame, lang, 1.0, k + 1, frame.width, frame.height, "pixels"))
    else:
        with pymupdf.open(path) as pdf:
            n = pdf.page_count if max_pages is None else min(pdf.page_count, max_pages)
            for k in range(n):
                pg = pdf[k]
                pix = pg.get_pixmap(dpi=dpi)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                pages.append(_ocr_image(img, lang, 72.0 / dpi, k + 1, pg.rect.width, pg.rect.height, "pdf_points"))
    doc = OcrDocument(path.name, checksum, lang, dpi, len(pages), pages)
    if cache is not None and max_pages is None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(doc.to_json(), encoding="utf-8")
    return doc


# ---------------- text normalisation & ProofGraph boxes ----------------
_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_PUNCT_MAP = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
                            "\u2212": "-", "\u00a0": " "})


def normalise(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").translate(_DEV_DIGITS).translate(_PUNCT_MAP).casefold()
    return re.sub(r"\s+", " ", s).strip()


def _tok(s: str) -> list[str]:
    return [t for t in re.split(r"\s+", normalise(s)) if t]


def find_bbox(page: OcrPage, quote: str, min_ratio: float = 0.85) -> dict | None:
    """Locate `quote` among the page's OCR words. Exact token run first, then the best fuzzy window
    (ratio >= min_ratio). Returns one rectangle per OCR line touched, for the Cropped Box View."""
    q = _tok(quote)
    if not q or not page.words:
        return None
    w = [normalise(x.text) for x in page.words]
    n, best = len(q), (0.0, -1)
    for i in range(len(w) - n + 1):
        if w[i:i + n] == q:
            best = (1.0, i)
            break
    if best[1] < 0:
        target = " ".join(q)
        for i in range(len(w)):
            for m in (n - 1, n, n + 1):
                if m <= 0 or i + m > len(w):
                    continue
                r = difflib.SequenceMatcher(None, " ".join(w[i:i + m]), target).ratio()
                if r > best[0]:
                    best = (r, i, m)
        if best[0] < min_ratio:
            return None
        n = best[2]
    start = best[1]
    seg = page.words[start:start + n]
    rects: dict[str, list[float]] = {}
    for x in seg:
        r = rects.setdefault(x.line_key, [x.bbox[0], x.bbox[1], x.bbox[2], x.bbox[3]])
        r[0], r[1], r[2], r[3] = min(r[0], x.bbox[0]), min(r[1], x.bbox[1]), max(r[2], x.bbox[2]), max(r[3], x.bbox[3])
    return {"pdf_page": page.pdf_page, "coord_space": page.coord_space, "rects": [tuple(v) for v in rects.values()],
            "score": round(best[0], 4), "matched_text": " ".join(x.text for x in seg),
            "confidence": str(cap_confidence(sum(x.conf for x in seg) / len(seg)))}


def quote_on_page(page: OcrPage, quote: str, min_ratio: float = 0.90) -> tuple[bool, float, str]:
    """Is `quote` on this OCR page? exact normalised substring, else best fuzzy window over the page text."""
    text, q = normalise(page.text), normalise(quote)
    if not q:
        return False, 0.0, "EMPTY"
    if q in text:
        return True, 1.0, "EXACT"
    hit = find_bbox(page, quote, min_ratio=min_ratio)
    if hit is not None:
        return True, hit["score"], "FUZZY"
    return False, 0.0, "NOT_FOUND"


# ---------------- bilingual price-band extraction & cross-check ----------------
_NUM = r"([0-9][0-9,]*(?:\.[0-9]+)?)"
_CUR_EN = r"(?:rs\.?|₹|inr|र|\?|%)?\s*"
_CUR_HI = r"(?:₹|रु\.?|रुपये|र|\?|%)?\s*"
EN_BAND = re.compile(r"price\s*band\s*[:\-]?[^0-9₹]{0,25}?" + _CUR_EN + _NUM + r"\s*(?:/-)?\s*(?:to|-)\s*" + _CUR_EN + _NUM,
                     re.I)
HI_BAND = re.compile(r"(?:मूल्य\s*दायरा|प्राइस\s*बैंड|मूल्य\s*सीमा|मूल्य\s*पट्टी)\s*[:\-]?[^0-9₹]{0,25}?" + _CUR_HI + _NUM
                     + r"\s*(?:/-)?\s*(?:से|-|to)\s*" + _CUR_HI + _NUM)
EN_LOT = re.compile(r"(?:bid\s*lot|minimum\s*bid(?:\s*lot)?|lot\s*size)\s*(?:of)?\s*[:\-]?\s*" + _NUM + r"\s*equity\s*shares?", re.I)
HI_LOT = re.compile(r"(?:न्यूनतम\s*बोली|बोली\s*लॉट|लॉट\s*आकार)\s*[:\-]?\s*" + _NUM)


def _dec(s: str) -> Decimal | None:
    try:
        return Decimal(s.replace(",", ""))
    except (InvalidOperation, AttributeError):
        return None


@dataclass
class BandFinding:
    field_name: str          # price_band_lower | price_band_upper | lot_size
    value: Decimal
    lang: str                # en | hi
    file_name: str
    document_id: str
    pdf_page: int
    printed_page: str | None
    evidence: str
    bbox: tuple | None
    confidence: Decimal


def _scan_lines(doc: OcrDocument, document_id: str, langs: set[str]) -> list[BandFinding]:
    out: list[BandFinding] = []
    seen_keys: set[tuple[str, Decimal, str, int]] = set()
    pats = []
    if "en" in langs:
        pats += [("en", EN_BAND, ("price_band_lower", "price_band_upper")), ("en", EN_LOT, ("lot_size",))]
    if "hi" in langs:
        pats += [("hi", HI_BAND, ("price_band_lower", "price_band_upper")), ("hi", HI_LOT, ("lot_size",))]

    def _add_match(pg: OcrPage, text: str, bbox: tuple, conf: float, lang: str, rx, fields: tuple[str, ...]):
        t = unicodedata.normalize("NFKC", text).translate(_DEV_DIGITS)
        m = rx.search(t)
        if not m:
            return
        for k, fname in enumerate(fields, 1):
            v = _dec(m.group(k))
            if v is None:
                continue
            key = (fname, v, lang, pg.pdf_page)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            out.append(BandFinding(fname, v, lang, doc.file_name, document_id, pg.pdf_page, pg.printed_page,
                                   text, bbox, cap_confidence(conf)))

    for pg in doc.pages:
        for ln in pg.lines:
            for lang, rx, fields in pats:
                _add_match(pg, ln.text, ln.bbox, ln.conf, lang, rx, fields)
        # Check consecutive 2-line windows for multi-line newspaper layouts
        for idx in range(len(pg.lines) - 1):
            a, b = pg.lines[idx], pg.lines[idx + 1]
            merged_txt = f"{a.text} {b.text}"
            merged_box = (min(a.bbox[0], b.bbox[0]), min(a.bbox[1], b.bbox[1]),
                          max(a.bbox[2], b.bbox[2]), max(a.bbox[3], b.bbox[3]))
            merged_conf = (a.conf + b.conf) / 2
            for lang, rx, fields in pats:
                _add_match(pg, merged_txt, merged_box, merged_conf, lang, rx, fields)
    return out


@dataclass
class PriceBandCheck:
    status: str                                    # AGREE | CONFLICT | SINGLE_LANGUAGE | NOT_FOUND
    fields: dict[str, dict]                        # field -> {"en": [values], "hi": [values], "status": ...}
    findings: list[BandFinding]
    conflicts: list[dict]
    records: list[ExtractedFieldRecord]


UNITS = {"price_band_lower": "INR", "price_band_upper": "INR", "lot_size": "shares"}


def cross_check_price_band(sources: list[tuple[OcrDocument, str, str]]) -> PriceBandCheck:
    """sources: (ocr_doc, document_id, lang) with lang in {"en", "hi", "bi"} ("bi" = bilingual page).
    Hindi and English figures for each field must agree exactly (Decimal); any mismatch -> CONFLICT records."""
    findings: list[BandFinding] = []
    for doc, did, lang in sources:
        findings += _scan_lines(doc, did, {"en", "hi"} if lang == "bi" else {lang})
    fields: dict[str, dict] = {}
    conflicts = []
    for f in UNITS:
        en = sorted({x.value for x in findings if x.field_name == f and x.lang == "en"})
        hi = sorted({x.value for x in findings if x.field_name == f and x.lang == "hi"})
        if not en and not hi:
            st = "NOT_FOUND"
        elif not en or not hi:
            st = "SINGLE_LANGUAGE" if len(set(en) | set(hi)) == 1 else "CONFLICT"
        else:
            st = "AGREE" if en == hi and len(en) == 1 else "CONFLICT"
        fields[f] = {"en": [str(v) for v in en], "hi": [str(v) for v in hi], "status": st}
        if st == "CONFLICT":
            conflicts.append({"field": f, "en": [str(v) for v in en], "hi": [str(v) for v in hi],
                              "evidence": [f"{x.file_name} p.{x.pdf_page} [{x.lang}] {x.evidence}"
                                           for x in findings if x.field_name == f]})
    sts = [v["status"] for v in fields.values()]
    overall = ("CONFLICT" if "CONFLICT" in sts else "NOT_FOUND" if all(s == "NOT_FOUND" for s in sts)
               else "SINGLE_LANGUAGE" if "SINGLE_LANGUAGE" in sts or "NOT_FOUND" in sts else "AGREE")
    records = []
    seen = set()
    for x in findings:
        st = fields[x.field_name]["status"]
        rid = (f"{x.document_id}:{x.field_name}:ocr-{x.lang}:p{x.pdf_page}:"
               f"{hashlib.sha256(x.evidence.encode()).hexdigest()[:6]}")
        if rid in seen:
            continue
        seen.add(rid)
        page_ref = f"p.{x.pdf_page}" + (f" (printed {x.printed_page})" if x.printed_page else "")
        bbox = ",".join(f"{c:.1f}" for c in x.bbox) if x.bbox else "n/a"
        records.append(ExtractedFieldRecord(
            record_id=rid, field_name=x.field_name, domain="issue", value=x.value, unit=UNITS[x.field_name],
            period="offer", source_file=x.file_name, document_id=x.document_id, page_or_section=page_ref,
            confidence=min(x.confidence, OCR_CONFIDENCE_CAP),
            validation_status=ValidationStatus.CONFLICT if st == "CONFLICT" else ValidationStatus.EXTRACTED,
            source_tier=SourceTier.OFFICIAL_FILING, basis="price_band_ad",
            bbox=list(x.bbox) if x.bbox else None,
            note=(f"ocr extractor; OCR eng+hin; lang={x.lang}; cross-language check {st}; bbox=[{bbox}]; "
                  f"unverified until Checker review; evidence: {x.evidence[:160]}")))
    return PriceBandCheck(overall, fields, findings, conflicts, records)
