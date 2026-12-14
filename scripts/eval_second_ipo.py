"""Run the unmodified FolioProof pipeline on a second, non-Tonbo IPO and score it against a hand-verified gold set.

    python scripts/eval_second_ipo.py --gold bench/gold_set_second_ipo_v1.json \
        --rhp data/second_ipo/TMC_Transformers_RHP_2026-11-27.pdf \
        [--ap data/second_ipo/TMC_Transformers_Abridged_Prospectus_2026-11.pdf] [--out out/second_ipo]

Nothing in verideal/ is changed or special-cased for this issuer. The session starts empty (no Tonbo reference facts,
no Tonbo filings) and ingests only the second issuer's public documents. Writes bench/second_ipo_validation.json and
bench/second_ipo_validation.md.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_gold_set import score_extraction, score_numerical  # noqa: E402
from verideal.models import SourceTier  # noqa: E402
from verideal.pipeline import Session  # noqa: E402


def run(gold_path: str, rhp: str, ap: str | None, out_dir: str) -> dict:
    gold = json.loads(Path(gold_path).read_text(encoding="utf-8"))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    s = Session(template="mainboard", scenario_on=True, reference=False, filings=False)
    ingest = {}
    rid = gold["documents"]["rhp"]["document_id"]
    ingest[rid] = s.ingest_pdf(rhp, rid, "Red Herring Prospectus", SourceTier.RHP,
                               gold["documents"]["rhp"]["version_or_date"], recompute=False)
    if ap and "ap" in gold["documents"]:
        aid = gold["documents"]["ap"]["document_id"]
        ingest[aid] = s.ingest_pdf(ap, aid, "Abridged Prospectus (with RHP)", SourceTier.OFFICIAL_FILING,
                                   gold["documents"]["ap"]["version_or_date"], recompute=False)
    s.recompute()
    ingest_s = time.perf_counter() - t0

    t1 = time.perf_counter()
    outputs = s.regenerate(out / "deliverables", actor="system")
    outputs_s = time.perf_counter() - t1

    ext = score_extraction(s, gold)
    num = score_numerical(s, out)
    statuses: dict[str, int] = {}
    for t in s.tests:
        st = getattr(t.status, "value", str(t.status))
        statuses[st] = statuses.get(st, 0) + 1
    recs = list(s.store.all_effective())
    per_domain_records: dict[str, int] = {}
    for f in recs:
        per_domain_records[f.domain or "other"] = per_domain_records.get(f.domain or "other", 0) + 1
    concl = s.conclusion
    blocked = concl.get("blocked") if isinstance(concl, dict) else getattr(concl, "blocked", None)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "gold_set_id": gold["gold_set_id"],
        "issuer": gold["issuer"],
        "role": gold.get("role", ""),
        "sector_line": gold.get("sector_line", ""),
        "pipeline_code_changes_for_issuer": "none (verideal/ unmodified; empty session, no Tonbo reference facts)",
        "documents": {k: {"pages": v["pages"], "accepted_records": v["accepted"],
                          "rejected_by_citation_check": len(v["rejected"]), "ocr_pages": v["ocr_pages"]}
                      for k, v in ingest.items()},
        "runtime_s": {"ingest_extract_compute": round(ingest_s, 2), "outputs": round(outputs_s, 2),
                      "total": round(ingest_s + outputs_s, 2)},
        "extraction": {k: ext[k] for k in ("scored_fields", "matched", "extraction_accuracy_pct", "unit_match_pct",
                                          "verbatim_quote_pct", "page_agreement_pct", "by_domain")},
        "gold_rows": ext["fields"],
        "numerical": num,
        "records_total": len(recs),
        "metrics_computed": sum(1 for m in s.metrics if m.result is not None),
        "metrics_total": len(s.metrics),
        "records_by_domain": dict(sorted(per_domain_records.items())),
        "policy_check_statuses": statuses,
        "conclusion_blocked": blocked,
        "outputs": sorted(Path(p).name for p in (outputs or {}).values() if isinstance(p, (str, Path))),
    }
    return report


def to_markdown(r: dict) -> str:
    e, n = r["extraction"], r["numerical"]
    lines = [
        f"# Second-IPO generalisation check: {r['issuer']}",
        "",
        f"Gold set `{r['gold_set_id']}`. Pipeline code changes for this issuer: {r['pipeline_code_changes_for_issuer']}.",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Gold fields matched (value + unit + verbatim quote on cited page) | {e['matched']}/{e['scored_fields']} ({e['extraction_accuracy_pct']}%) |",
        f"| Cited page agrees with gold page | {e['page_agreement_pct']}% |",
        f"| Workbook formulas recalculated in LibreOffice | {n.get('workbook_formulas')} formulas, {n.get('workbook_formula_errors')} errors |",
        f"| Python Decimal vs Excel reconciliation | {n.get('matched')}/{n.get('formulas_reconciled')} ({n.get('numerical_accuracy_pct')}%) |",
        f"| Ratios computed (rest correctly UNAVAILABLE, e.g. no offer price in an RHP) | {r.get('metrics_computed')}/{r.get('metrics_total')} |",
        f"| Cited records extracted | {r['records_total']} |",
        f"| Runtime (ingest, extract, compute, outputs) | {r['runtime_s']['total']} s |",
        f"| Policy check statuses | {', '.join(f'{k} {v}' for k, v in sorted(r['policy_check_statuses'].items()))} |",
        f"| Automated conclusion blocked | {r['conclusion_blocked']} |",
        "",
        "## By domain",
        "",
        "| Domain | Matched | Scored |",
        "|---|---|---|",
    ]
    for d, v in e["by_domain"].items():
        lines.append(f"| {d} | {v['matched']} | {v['scored']} |")
    lines += ["", "## Field by field", "", "| Field | Period | Expected | Got | Result |", "|---|---|---|---|---|"]
    for row in r["gold_rows"]:
        lines.append(f"| {row['field']} | {row['period']} | {row.get('expected', '')} | {', '.join(row.get('got', []))} | {row['result']} |")
    lines += ["", "Documents:", ""]
    for k, v in r["documents"].items():
        lines.append(f"- {k}: {v['pages']} pages, {v['accepted_records']} cited records, "
                     f"{v['rejected_by_citation_check']} rejected by the citation check")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", default=str(ROOT / "bench" / "gold_set_second_ipo_v1.json"))
    ap.add_argument("--rhp", required=True)
    ap.add_argument("--ap", default=None)
    ap.add_argument("--out", default=str(ROOT / "out" / "second_ipo"))
    ap.add_argument("--write-bench", action="store_true", help="write bench/<bench-name>.{json,md}")
    ap.add_argument("--bench-name", default="second_ipo_validation")
    a = ap.parse_args(argv)
    r = run(a.gold, a.rhp, a.ap, a.out)
    print(to_markdown(r))
    if a.write_bench:
        (ROOT / "bench" / f"{a.bench_name}.json").write_text(json.dumps(r, indent=2, default=str), encoding="utf-8")
        (ROOT / "bench" / f"{a.bench_name}.md").write_text(to_markdown(r), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
