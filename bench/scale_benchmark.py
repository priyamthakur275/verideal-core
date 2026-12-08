"""554-page SYNTHETIC stress benchmark: builds a prospectus-sized PDF (text + a financial table on every page,
printed page numbers) and measures FolioProof ingestion: SHA-256, page indexing, table extraction, rule
extraction. Usage: python bench/scale_benchmark.py [pages]  -> prints JSON and writes bench/scale_result.json"""
import json
try:
    import resource
except ImportError:  # Windows
    resource = None
import sys
import time
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))


def peak_rss_mb() -> float:
    if resource is None:
        return 0.0
    divisor = 1024 * 1024 if sys.platform == "darwin" else 1024
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / divisor, 1)


def build(path: Path, pages: int) -> Path:
    c = canvas.Canvas(str(path), pagesize=A4)
    W, H = A4
    for n in range(1, pages + 1):
        c.setFont("Helvetica-Bold", 11)
        c.drawString(50, H - 60, f"SYNTHETIC STRESS PROSPECTUS - SECTION {n // 40 + 1} (NOT A REAL COMPANY)")
        c.setFont("Helvetica", 9)
        y = H - 80
        for k in range(18):
            c.drawString(50, y, f"Paragraph {k + 1} on page {n}: disclosure text about operations, risks, "
                                f"capital structure and objects of the offer for stress testing only.")
            y -= 13
        c.drawString(50, y - 6, "(Rs in million)")
        rows = [["Particulars", "Fiscal 2026", "Fiscal 2025", "Fiscal 2024"]] + \
               [[f"Line item {r} (p{n})", f"{1000 + n + r}.25", f"{900 + n + r}.50", f"{800 + n + r}.75"] for r in range(1, 9)]
        x0, y0 = 50, y - 20
        for r, row in enumerate(rows):
            x = x0
            for col, cell in enumerate(row):
                w = 200 if col == 0 else 100
                c.rect(x, y0 - (r + 1) * 18, w, 18)
                c.drawString(x + 4, y0 - (r + 1) * 18 + 5, cell)
                x += w
        c.drawCentredString(W / 2, 30, str(n))
        c.showPage()
    c.save()
    return path


def main(pages: int = 554, write: bool = True, workdir: Path | None = None):
    from verideal.extraction import RuleExtractor
    from verideal.parsing import parse_pdf, sha256_file
    pdf = (workdir or ROOT) / f"stress_{pages}p.pdf"
    t0 = time.perf_counter()
    build(pdf, pages)
    t_build = time.perf_counter() - t0
    t1 = time.perf_counter()
    digest = sha256_file(pdf)
    t_hash = time.perf_counter() - t1
    t2 = time.perf_counter()
    doc = parse_pdf(pdf, use_cache=False)
    t_parse = time.perf_counter() - t2
    t3 = time.perf_counter()
    cands = RuleExtractor().extract(doc)
    t_extract = time.perf_counter() - t3
    printed_ok = sum(1 for p in doc.pages if p.printed_page == str(p.pdf_page))
    tables = sum(len(p.tables) for p in doc.pages)
    parse_pdf(pdf)                                          # writes the checksum-keyed cache
    t4 = time.perf_counter()
    parse_pdf(pdf)                                          # cache hit: what a re-run costs
    t_cached = time.perf_counter() - t4
    res = {
        "label": f"{pages}-page synthetic stress benchmark",
        "pages_indexed": doc.page_count, "file_mb": round(pdf.stat().st_size / 1e6, 2), "sha256": digest[:16],
        "tables_extracted": tables, "printed_page_numbers_matched": printed_ok,
        "seconds": {"hash": round(t_hash, 3), "parse_text_and_tables": round(t_parse, 1),
                    "rule_extraction": round(t_extract, 2), "reparse_from_cache": round(t_cached, 2)},
        "pages_per_second": round(doc.page_count / t_parse, 1),
        "peak_rss_mb": peak_rss_mb(),
        "ocr_pages": sum(1 for p in doc.pages if p.method == "OCR"),
        "note": "Text-layer pages; scanned pages add OCR time (~1-2 s per page at 300 dpi on this machine).",
    }
    if write:
        (ROOT / "scale_result.json").write_text(json.dumps(res, indent=2))
    pdf.unlink()
    print(json.dumps(res, indent=2))
    return res


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 554)
