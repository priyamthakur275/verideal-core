"""Command line.

  python -m verideal.run_demo                       Tonbo reference run, scripted reviewer decisions, outputs to out/demo
  python -m verideal.run_demo --no-review           same, before any reviewer decisions (shows blocked metrics)
  python -m verideal.run_demo --ingest RHP.pdf --id TONBO-RHP --tier 1 [--empty] [--template sme]
                                                    parse + extract a real PDF into the package, then generate outputs
"""
import argparse
from pathlib import Path

from .calc import fmt
from .llm_narrator import OfflineStubClient
from .models import SourceTier
from .pipeline import Session, apply_demo_review

OUT = Path(__file__).resolve().parent.parent / "out" / "demo"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-review", action="store_true")
    ap.add_argument("--ingest")
    ap.add_argument("--id", default="DOC-1")
    ap.add_argument("--tier", type=int, default=1)
    ap.add_argument("--type", default="RHP")
    ap.add_argument("--version", default="")
    ap.add_argument("--empty", action="store_true", help="start without the Tonbo reference data")
    ap.add_argument("--template", default="mainboard", choices=["mainboard", "sme"])
    a = ap.parse_args()
    s = Session(template=a.template, reference=not a.empty, scenario_on=not a.empty)
    if a.ingest:
        rep = s.ingest_pdf(a.ingest, a.id, a.type, SourceTier(a.tier), a.version)
        print(f"ingested {a.ingest}: {rep['pages']} pages, {rep['accepted']} cited fields, "
              f"{len(rep['rejected'])} rejected, OCR pages {rep['ocr_pages']}")
        for field, why in rep["rejected"]:
            print(f"  REJECTED {field}: {why}")
    if not a.no_review and not a.empty:
        apply_demo_review(s)
    if not s.narratives and s.store.all_effective():
        s.draft_narratives(OfflineStubClient(), author="system")
    s.prepare("analyst_a")
    paths = s.regenerate(OUT)
    print(s.conclusion["text"])
    for m in s.metrics:
        print(f"  {m.metric:36s} {fmt(m.result):>14s} {m.unit:9s} {m.exception_status.value}")
    print(f"  exceptions: {len(s.exceptions)} ({sum(e.resolved for e in s.exceptions)} resolved)  "
          f"audit chain valid: {s.log.verify()}")
    for k, p in paths.items():
        print(f"  {k}: {p}")


if __name__ == "__main__":
    main()
