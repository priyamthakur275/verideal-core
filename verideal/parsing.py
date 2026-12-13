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
    source_path: str | None = None

    def page(self, n: int) -> ParsedPage:
        return self.pages[n - 1]

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, s: str) -> "ParsedDocument":
        d = json.loads(s)
        return cls(
            d["file_name"], d["checksum"], d["page_count"],
            [ParsedPage(**p) for p in d["pages"]],
            source_path=d.get("source_path"),
        )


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


def _parse_cache_dirs() -> tuple[Path, list[Path]]:
    env_dir = os.environ.get("VERIDEAL_PARSE_CACHE_DIR", "").strip()
    if env_dir:
        primary = Path(env_dir)
        return primary, [primary, CACHE_DIR]
    return CACHE_DIR, [CACHE_DIR]


def parse_pdf(path: str | Path, ocr_lang: str = "eng+hin", use_cache: bool = True,
              max_pages: int | None = None) -> ParsedDocument:
    path = Path(path)
    if os.environ.get("VERIDEAL_NO_PARSE_CACHE"):      # cold-run timing (scripts/eval_gold_set.py --cold)
        use_cache = False
    checksum = sha256_file(path)
    write_dir, read_dirs = _parse_cache_dirs()
    cache = next((d / f"{checksum}.json" for d in read_dirs if (d / f"{checksum}.json").exists()), write_dir / f"{checksum}.json")
    if use_cache and cache.exists():
        cached = ParsedDocument.from_json(cache.read_text())
        cached.file_name = path.name        # same bytes, possibly a different file name
        cached.source_path = str(path.resolve())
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
    parsed = ParsedDocument(path.name, checksum, len(pages), pages, source_path=str(path.resolve()))
    if use_cache:
        write_dir.mkdir(parents=True, exist_ok=True)
        (write_dir / f"{checksum}.json").write_text(parsed.to_json())
    return parsed


def union_rects(rects: list[tuple[float, float, float, float]] | list[list[float]]) -> list[float] | None:
    """Return [x0, y0, x1, y1] enclosing all valid 4-coordinate rectangles, or None."""
    valid = [r for r in (rects or []) if len(r) == 4 and r[0] < r[2] and r[1] < r[3]]
    if not valid:
        return None
    return [
        round(min(float(r[0]) for r in valid), 2),
        round(min(float(r[1]) for r in valid), 2),
        round(max(float(r[2]) for r in valid), 2),
        round(max(float(r[3]) for r in valid), 2),
    ]


def _norm_tok(s: str) -> str:
    t = (s or "").lower().replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = t.replace("\u2013", "-").replace("\u2014", "-")
    return t.strip(".,;:()[]{}\"'`₹ \t\n\r")


def _tok_seq(s: str) -> list[str]:
    return [tok for tok in (_norm_tok(x) for x in re.split(r"\s+", s or "")) if tok]


def _match_word_span(page_words: list[tuple], tokens: list[str], y_band: tuple[float, float] | None = None) -> list[float] | None:
    if not tokens or not page_words:
        return None
    n = len(tokens)
    for i in range(len(page_words) - n + 1):
        if y_band is not None:
            mid_y = (page_words[i][1] + page_words[i][3]) / 2
            if not (y_band[0] <= mid_y <= y_band[1]):
                continue
        if all(_norm_tok(page_words[i + j][4]) == tokens[j] for j in range(n)):
            return union_rects([page_words[i + j][:4] for j in range(n)])
    return None


def find_pdf_bbox(
    pg: pymupdf.Page,
    evidence: str,
    value: str | None = None,
    words_cache: dict[int, list] | None = None,
) -> list[float] | None:
    """Locate `evidence` (or `value`) on a PyMuPDF page in PDF-point [x0, y0, x1, y1] coordinates."""
    if words_cache is not None and pg.number in words_cache:
        raw_words = words_cache[pg.number]
    else:
        raw_words = pg.get_text("words") or []
        if words_cache is not None:
            words_cache[pg.number] = raw_words

    # Table-cell evidence: "row_label | header | value"
    if " | " in (evidence or ""):
        parts = [p.strip() for p in evidence.split(" | ") if p.strip()]
        row_box = _match_word_span(raw_words, _tok_seq(parts[0])[:8]) if parts else None
        val_toks = _tok_seq(value or parts[-1])
        val_box = None
        if row_box is not None and val_toks:
            val_box = _match_word_span(raw_words, val_toks, y_band=(row_box[1] - 8.0, row_box[3] + 8.0))
        if val_box is None and val_toks:
            val_box = _match_word_span(raw_words, val_toks)
        if row_box and val_box:
            return union_rects([row_box, val_box])
        if val_box or row_box:
            return val_box or row_box

    ev_toks = _tok_seq(evidence)
    # 1. Contiguous match of up to first 18 tokens of evidence
    for take in (min(len(ev_toks), 18), min(len(ev_toks), 10), min(len(ev_toks), 6)):
        if take >= 2:
            box = _match_word_span(raw_words, ev_toks[:take])
            if box is not None:
                return box

    # 2. 4-8 token sub-window containing value (or any 4-token window)
    val_toks = _tok_seq(value or "")
    if val_toks and len(ev_toks) >= len(val_toks):
        vlen = len(val_toks)
        for idx in range(len(ev_toks) - vlen + 1):
            if ev_toks[idx:idx + vlen] == val_toks:
                start = max(0, idx - 3)
                end = min(len(ev_toks), idx + vlen + 3)
                box = _match_word_span(raw_words, ev_toks[start:end])
                if box is not None:
                    return box

    # 3. Longest contiguous sub-window (>= 2 tokens) or value tokens alone
    for wlen in range(min(len(ev_toks), 6), 1, -1):
        for idx in range(len(ev_toks) - wlen + 1):
            box = _match_word_span(raw_words, ev_toks[idx:idx + wlen])
            if box is not None:
                return box
    if val_toks:
        box = _match_word_span(raw_words, val_toks)
        if box is not None:
            return box

    # 4. PyMuPDF search_for fallback
    for q in [evidence[:80] if evidence else "", evidence[:50] if evidence else "", value or ""]:
        q = q.strip()
        if not q:
            continue
        hits = pg.search_for(q)
        if hits:
            anchor = hits[0]
            same_band = [r for r in hits if abs(r.y0 - anchor.y0) <= 24.0]
            return union_rects([(r.x0, r.y0, r.x1, r.y1) for r in (same_band or [anchor])])
    return None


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
