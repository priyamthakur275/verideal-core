"""Benchmark FolioProof ingestion on a real document: python bench/real_doc_benchmark.py <pdf> <out.json>"""
import json, resource, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from verideal.models import Confidentiality, SourceTier, ingest_file
from verideal.parsing import parse_pdf
from verideal.extraction import RuleExtractor

pdf, out = Path(sys.argv[1]), Path(sys.argv[2])
t0 = time.perf_counter(); rec = ingest_file(pdf, "TONBO-RHP-2026-10-10", "Red Herring Prospectus", "2026-10-10", "Issuer / SEBI", Confidentiality.PUBLIC, SourceTier.RHP); t_hash = time.perf_counter() - t0
t1 = time.perf_counter(); doc = parse_pdf(pdf, use_cache=False); t_parse = time.perf_counter() - t1
t2 = time.perf_counter(); cands = RuleExtractor().extract(doc); t_ext = time.perf_counter() - t2
res = {"file": pdf.name, "sha256": rec.checksum, "pages": doc.page_count,
       "text_layer_pages": sum(p.method == "TEXT_LAYER" for p in doc.pages), "ocr_pages": [p.pdf_page for p in doc.pages if p.method == "OCR"],
       "tables": sum(len(p.tables) for p in doc.pages), "pages_with_tables": sum(1 for p in doc.pages if p.tables),
       "printed_page_detected": sum(1 for p in doc.pages if p.printed_page),
       "seconds": {"sha256": round(t_hash, 3), "parse": round(t_parse, 1), "rule_extraction": round(t_ext, 2)},
       "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024 if sys.platform == "darwin" else 1024), 1), "candidates": len(cands)}
out.write_text(json.dumps(res, indent=2)); print(json.dumps(res, indent=2))
