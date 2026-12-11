"""Stage 1/3: page-indexed parsing of offer documents (Task 1).

Text layer via PyMuPDF, tables via pdfplumber, OCR (Tesseract, English + Hindi) for pages with no
usable text layer (scanned policy extract, newspaper price-band ads). Every page keeps both its PDF
page index and its printed page number, which often differ in prospectuses. Parses are cached by
the file's SHA-256 so a 554-page RHP is parsed once."""
from __future__ import annotations

import hashlib
import os
import io
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pdfplumber
import pymupdf  # PyMuPDF
import pytesseract
from PIL import Image

TESSERACT_CANDIDATES = [r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                        "/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract", "/usr/bin/tesseract"]


def configure_tesseract() -> str | None:
    """Find the Tesseract binary (VERIDEAL_TESSERACT, PATH, or the usual install folders) and tell pytesseract."""
    import shutil
    cmd = os.environ.get("VERIDEAL_TESSERACT") or shutil.which("tesseract") or next(
        (c for c in TESSERACT_CANDIDATES if Path(c).exists()), None)
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    return cmd


configure_tesseract()
CACHE_DIR = Path(__file__).resolve().parent.parent / "out" / "parse_cache"
MIN_TEXT_CHARS = 40
OCR_DPI = 300


@dataclass
class ParsedPage:
    pdf_page: int                     # 1-based index in the PDF file
    printed_page: str | None          # page label printed on the page, if detected
    text: str
    method: str                       # TEXT_LAYER | OCR
    ocr_confidence: float | None = None   # mean Tesseract word confidence, 0-100
    tables: list[list[list[str | None]]] = field(default_factory=list)
    ocr_words: list[dict] = field(default_factory=list)


@dataclass
class ParsedDocument:
    file_name: str
    checksum: str
    page_count: int
    pages: list[ParsedPage]

    def page(self, n: int) -> ParsedPage:
        return self.pages[n - 1]

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, s: str) -> "ParsedDocument":
        d = json.loads(s)
        return cls(d["file_name"], d["checksum"], d["page_count"], [ParsedPage(**p) for p in d["pages"]])


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_PRINTED = re.compile(r"^\s*(?:page\s*)?(\d{1,4}|[ivxlc]{1,7})\s*$", re.IGNORECASE)


def detect_printed_page(text: str) -> str | None:
    """Prospectus page numbers are usually a lone number in the last (or first) few lines."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    for ln in list(reversed(lines[-3:])) + lines[:2]:
        m = _PRINTED.match(ln)
        if m:
            return m.group(1)
    return None


def _ocr(page: pymupdf.Page, lang: str) -> tuple[str, float | None, list[dict]]:
    pix = page.get_pixmap(dpi=OCR_DPI)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
    scale = 72.0 / OCR_DPI
    confs = []
    words: list[dict] = []
    for i, w_txt in enumerate(data["text"]):
        t = (w_txt or "").strip()
        c = float(data["conf"][i])
        if not t or c < 0:
            continue
        confs.append(c)
        x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        words.append({
            "text": t,
            "conf": c,
            "bbox": [round(x * scale, 2), round(y * scale, 2), round((x + w) * scale, 2), round((y + h) * scale, 2)],
            "line_key": f"{data['block_num'][i]}.{data['par_num'][i]}.{data['line_num'][i]}",
        })
    text = pytesseract.image_to_string(img, lang=lang)
    return text, (sum(confs) / len(confs) if confs else None), words


def parse_pdf(path: str | Path, ocr_lang: str = "eng+hin", use_cache: bool = True,
              max_pages: int | None = None) -> ParsedDocument:
    path = Path(path)
    if os.environ.get("VERIDEAL_NO_PARSE_CACHE"):      # cold-run timing (scripts/eval_gold_set.py --cold)
        use_cache = False
    checksum = sha256_file(path)
    cache = CACHE_DIR / f"{checksum}.json"
    if use_cache and cache.exists():
        cached = ParsedDocument.from_json(cache.read_text())
        cached.file_name = path.name        # same bytes, possibly a different file name
        return cached
    pages: list[ParsedPage] = []
    with pymupdf.open(path) as doc, pdfplumber.open(path) as plumb:
        n = doc.page_count if max_pages is None else min(doc.page_count, max_pages)
        for i in range(n):
            pg = doc[i]
            text = pg.get_text("text") or ""
            method, conf, ocr_words = "TEXT_LAYER", None, []
            if len(text.strip()) < MIN_TEXT_CHARS:
                text, conf, ocr_words = _ocr(pg, ocr_lang)
                method = "OCR"
            tables = []
            if method == "TEXT_LAYER":
                pl = plumb.pages[i]
                try:
                    tables = pl.extract_tables() or []
                except Exception:          # malformed page: keep text, skip tables
                    tables = []
                finally:                   # release per-page objects: keeps memory flat on 500+ page RHPs
                    pl.close()
            pages.append(ParsedPage(pdf_page=i + 1, printed_page=detect_printed_page(text), text=text,
                                    method=method, ocr_confidence=conf, tables=tables, ocr_words=ocr_words))
    parsed = ParsedDocument(path.name, checksum, len(pages), pages)
    if use_cache:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache.write_text(parsed.to_json())
    return parsed


def find_ocr_rects(page: ParsedPage, quote: str, min_ratio: float = 0.80) -> list[tuple[float, float, float, float]]:
    """Locate `quote` in `page.ocr_words` and return PDF-point bounding rectangles for ProofGraph."""
    if not quote or not page.ocr_words:
        return []
    from .au_ocr import OcrPage, OcrWord, find_bbox
    words = [OcrWord(w["text"], float(w["conf"]), tuple(w["bbox"]), w["line_key"]) for w in page.ocr_words]
    op = OcrPage(pdf_page=page.pdf_page, printed_page=page.printed_page, width=0.0, height=0.0,
                 coord_space="pdf_points", text=page.text, mean_conf=page.ocr_confidence, words=words)
    hit = find_bbox(op, quote, min_ratio=min_ratio)
    return list(hit["rects"]) if hit else []


def render_page_png(path: str | Path, pdf_page: int, highlight: str | None = None, zoom: float = 1.6,
                    crop_to_highlight: bool = False,
                    rects: list[tuple[float, float, float, float]] | list[list[float]] | None = None) -> bytes:
    """Page image for the reviewer. If `highlight` text is found on the page (or OCR `rects` are supplied for
    scanned pages without a text layer) it is boxed; with crop_to_highlight the image is cropped around it."""
    with pymupdf.open(path) as doc:
        pg = doc[pdf_page - 1]
        clip = None
        hits = pg.search_for(highlight) if highlight else []
        used_ocr_rects = False
        if not hits and rects:
            hits = [pymupdf.Rect(*r) for r in rects if len(r) == 4]
            used_ocr_rects = bool(hits)
        for r in hits:
            annot = pg.add_rect_annot(r)
            annot.set_colors(stroke=(0.85, 0.1, 0.1))
            annot.set_border(width=1.5)
            annot.update()
        if hits and crop_to_highlight:
            if used_ocr_rects:
                r = pymupdf.Rect(min(h.x0 for h in hits), min(h.y0 for h in hits),
                                 max(h.x1 for h in hits), max(h.y1 for h in hits))
            else:
                r = hits[0]
            clip = pymupdf.Rect(pg.rect.x0, max(r.y0 - 60, 0), pg.rect.x1, min(r.y1 + 60, pg.rect.y1))
        pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip)
        return pix.tobytes("png")
