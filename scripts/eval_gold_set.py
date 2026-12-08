"""Score the live FolioProof pipeline against a hand-verified gold set, mapped to AU Bank's Theme 2 rubric.

    python scripts/eval_gold_set.py --gold data/gold_tonbo_starter.json [--cold] [--no-review] [--out out/eval]

Prints a Markdown scorecard and writes scorecard.md + scorecard.json. Nothing is estimated: a metric that cannot be
measured on this machine (e.g. no LibreOffice for the Excel recalculation) is reported as NOT_MEASURED."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TARGETS = {"extraction_accuracy_pct": 95.0, "numerical_accuracy_pct": 100.0, "source_traceability_pct": 100.0,
           "ic_note_completeness_pct": 90.0}
RUBRIC_WEIGHTS = {"extraction_accuracy_pct": "20%", "numerical_accuracy_pct": "20%", "source_traceability_pct": "15%",
                  "ic_note_completeness_pct": "10%", "end_to_end_runtime_s": "10% (productivity baseline)"}


def _num(v):
    try:
        return Decimal(str(v).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def _value_ok(got, expected, tol_pct) -> bool:
    a, b = _num(got), _num(expected)
    if a is None or b is None:
        return str(got).strip().lower() == str(expected).strip().lower()
    if b == 0:
        return a == 0
    return abs(a - b) <= abs(b) * Decimal(str(tol_pct)) / 100


def _page_of(rec) -> int | None:
    ref = rec.page_or_section or ""
    if ref.startswith("p."):
        try:
            return int(ref[2:].split()[0])
        except ValueError:
            return None
    return 1 if ref == "Rating Action header" else None


def score_extraction(session, gold: dict) -> dict:
    recs = list(session.store.all_effective())
    rows, scored, hits, page_hits = [], 0, 0, 0
    for g in gold["fields"]:
        doc = g["source_document_id"]
        if g.get("requires_licensed_file") and doc not in session.store.documents:
            rows.append({**_key(g), "result": "SKIPPED (licensed file absent)"})
            continue
        scored += 1
        cands = [r for r in recs if r.field_name == g["field"] and r.period == g["period"] and r.document_id == doc]
        good = [r for r in cands if _value_ok(r.value, g["expected"], g.get("tolerance_pct", 0))]
        on_page = [r for r in good if _page_of(r) == g.get("pdf_page")]
        resolved, _ = session.store.resolve(g["field"], g["period"])
        res_ok = resolved is not None and _value_ok(resolved.value, g["expected"], g.get("tolerance_pct", 0))
        if good:
            hits += 1
        if on_page:
            page_hits += 1
        result = "MATCH" if good else ("WRONG_VALUE" if cands else "MISSED")
        rows.append({**_key(g), "expected": g["expected"], "got": [str(r.value) for r in cands][:3],
                     "result": result, "cited_page_agrees": bool(on_page),
                     "pages_cited": sorted({r.page_or_section for r in good}), "resolved_value_correct": res_ok})
    return {"scored_fields": scored, "matched": hits, "extraction_accuracy_pct": _pct(hits, scored),
            "page_agreement_pct": _pct(page_hits, scored), "fields": rows}


def _key(g):
    return {"field": g["field"], "period": g["period"], "source": g["source_document_id"]}


def _pct(a, b):
    return round(100.0 * a / b, 2) if b else None


def score_traceability(session) -> dict:
    """Material facts = every record used as an input to a computed metric, plus anchor-letter records.
    A fact is traceable if its quoted evidence appears verbatim on the cited PDF page of a parsed source."""
    ids = set()
    for m in session.metrics:
        ids |= {v["record_id"] for v in m.inputs.values() if isinstance(v, dict) and "record_id" in v}
    material = [session.store.effective(i) for i in sorted(ids)]
    material += [r for r in session.store.all_effective() if r.document_id == "TONBO-ANCHOR"]
    seen, rows, ok, printed = set(), [], 0, 0
    for r in material:
        if r is None or r.record_id in seen:
            continue
        seen.add(r.record_id)
        parsed = session.parsed.get(r.document_id)
        page = _page_of(r)
        quote = r.note.split("evidence: ", 1)[1] if "evidence: " in (r.note or "") else ""
        verbatim = bool(parsed and page and quote and
                        " ".join(quote.split()) in " ".join(parsed.page(page).text.split()))
        has_printed = "(printed" in (r.page_or_section or "")
        ok += verbatim
        printed += has_printed
        rows.append({"record_id": r.record_id, "source": r.source_file, "page": r.page_or_section, "tier": int(r.source_tier),
                     "verbatim_on_cited_page": verbatim, "printed_page_recorded": has_printed})
    n = len(rows)
    return {"material_facts": n, "traceable": ok, "source_traceability_pct": _pct(ok, n),
            "printed_page_recorded_pct": _pct(printed, n),
            "note": "Printed page is recorded where the document prints page labels; the anchor letter and rating header do not.",
            "untraceable": [x for x in rows if not x["verbatim_on_cited_page"]]}


def score_numerical(session, workdir: Path) -> dict:
    from openpyxl import load_workbook

    from verideal.recalc import recalc_copy
    from verideal.xlsx_export import build
    res = session.as_dict()
    xlsx = workdir / "eval_working.xlsx"
    build(res, str(xlsx))
    rc = recalc_copy(xlsx, workdir / "recalc")
    if not rc.get("ok"):
        return {"status": "NOT_MEASURED", "reason": rc.get("reason"), "numerical_accuracy_pct": None}
    wb = load_workbook(rc["path"], data_only=True)
    checks = []
    ca = wb["Calculations"]
    checks += [ca.cell(r, 9).value for r in range(2, ca.max_row + 1)]
    if "Anchor Book" in wb.sheetnames:
        ab = wb["Anchor Book"]
        checks += [ab.cell(r, 4).value for r in range(2, ab.max_row + 1) if ab.cell(r, 4).value in ("MATCH", "MISMATCH")]
    match = sum(1 for c in checks if c == "MATCH")
    return {"status": "MEASURED", "formulas_reconciled": len(checks), "matched": match,
            "numerical_accuracy_pct": _pct(match, len(checks)), "workbook_formulas": rc["formulas"],
            "workbook_formula_errors": rc["errors"]}


def score_completeness(session, provider_note: str) -> dict:
    from verideal.llm_narrator import BLOCKED
    from verideal.pipeline import NARRATIVE_PLACEHOLDER
    rows, ok, content = [], 0, 0
    for s in session.sections:
        if s.section_name.startswith("Recommendation"):
            continue                       # human decision only: never auto-filled
        has_content = bool(s.verified_facts or s.calculated_facts)
        narrated = s.narrative not in (NARRATIVE_PLACEHOLDER, BLOCKED) or s.section_name == "Compliance status"
        filled = has_content and narrated
        ok += filled
        content += has_content
        rows.append({"section": s.section_name, "cited_content": has_content, "narrative": narrated, "filled": filled})
    n = len(rows)
    return {"sections": n, "filled": ok, "ic_note_completeness_pct": _pct(ok, n),
            "sections_with_cited_content_pct": _pct(content, n), "narrative_provider": provider_note,
            "note": "Compliance status is rule output (no narrative needed); the Recommendation section is excluded "
                    "because it is filled only by authorised humans.", "detail": rows}


def run_eval(gold_path: str, out_dir: str | None = None, cold: bool = False, review: bool = True,
             draft: bool = True) -> dict:
    gold = json.loads(Path(gold_path).read_text(encoding="utf-8"))
    if cold:
        os.environ["VERIDEAL_NO_PARSE_CACHE"] = "1"
    from verideal.llm_narrator import client_from_env
    from verideal.pipeline import Session, apply_demo_review
    t0 = time.perf_counter()
    try:
        session = Session()
    finally:
        os.environ.pop("VERIDEAL_NO_PARSE_CACHE", None)
    t_ingest = time.perf_counter() - t0
    if review:
        apply_demo_review(session)
    provider = "none"
    if draft:
        client = client_from_env()
        provider = getattr(client, "name", type(client).__name__)
        session.draft_narratives(client, author="eval")
    work = Path(tempfile.mkdtemp(prefix="verideal-eval-"))
    t1 = time.perf_counter()
    outputs = session.regenerate(work / "outputs")
    t_outputs = time.perf_counter() - t1
    total = time.perf_counter() - t0
    ex = score_extraction(session, gold)
    tr = score_traceability(session)
    nu = score_numerical(session, work)
    co = score_completeness(session, provider)
    card = {
        "gold_set_id": gold.get("gold_set_id"), "gold_status": gold.get("status"),
        "run": {"cold_parse": cold, "scripted_demo_review": review, "narrative_provider": provider,
                "documents": sorted(session.store.documents)},
        "rubric": {
            "extraction_accuracy_pct": ex["extraction_accuracy_pct"],
            "numerical_accuracy_pct": nu["numerical_accuracy_pct"],
            "source_traceability_pct": tr["source_traceability_pct"],
            "ic_note_completeness_pct": co["ic_note_completeness_pct"],
            "end_to_end_runtime_s": round(total, 2),
        },
        "targets": TARGETS, "weights": RUBRIC_WEIGHTS,
        "runtime": {"ingest_and_compute_s": round(t_ingest, 2), "outputs_s": round(t_outputs, 2), "total_s": round(total, 2),
                    "note": "Baseline for the productivity trial; compare with a timed manual draft on AU's package."},
        "extraction": ex, "numerical": nu, "traceability": tr, "completeness": co,
        "outputs": {k: Path(v).name for k, v in outputs.items()} if isinstance(outputs, dict) else {},
    }
    card["verdicts"] = {k: (None if card["rubric"][k] is None else card["rubric"][k] >= t) for k, t in TARGETS.items()}
    if out_dir:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "scorecard.json").write_text(json.dumps(card, indent=2, default=str), encoding="utf-8")
        (out / "scorecard.md").write_text(to_markdown(card), encoding="utf-8")
    return card


def to_markdown(c: dict) -> str:
    r, t = c["rubric"], c["targets"]

    def line(key, label):
        v = r[key]
        if v is None:
            return f"| {label} | {c['weights'][key]} | NOT MEASURED | {t[key]}% | - |"
        return f"| {label} | {c['weights'][key]} | {v}% | {'≥' if key != 'numerical_accuracy_pct' and key != 'source_traceability_pct' else ''}{t[key]}% | {'MET' if v >= t[key] else 'BELOW'} |"

    ex = c["extraction"]
    out = [f"# FolioProof rubric scorecard: {c['gold_set_id']}", "",
           f"Gold set status: {c['gold_status']}", "",
           f"Run: cold parse = {c['run']['cold_parse']}, scripted reviewer decisions = {c['run']['scripted_demo_review']}, "
           f"narrative provider = {c['run']['narrative_provider']}", "",
           "| AU rubric area | Weight | Measured | Target | Status |", "|---|---|---|---|---|",
           line("extraction_accuracy_pct", "Extraction accuracy"),
           line("numerical_accuracy_pct", "Numerical accuracy (engine vs recalculated Excel)"),
           line("source_traceability_pct", "Source traceability (verbatim quote on cited page)"),
           line("ic_note_completeness_pct", "IC note completeness"),
           f"| End-to-end runtime | {c['weights']['end_to_end_runtime_s']} | {r['end_to_end_runtime_s']} s | ≥60% faster than manual | baseline only |",
           "", f"Extraction: {ex['matched']}/{ex['scored_fields']} gold fields matched; cited page agrees for "
               f"{ex['page_agreement_pct']}%.",
           f"Traceability: {c['traceability']['traceable']}/{c['traceability']['material_facts']} material facts; printed page "
           f"recorded for {c['traceability']['printed_page_recorded_pct']}%.",
           f"Numerical: {c['numerical'].get('matched', '-')}/{c['numerical'].get('formulas_reconciled', '-')} formulas reconciled "
           f"({c['numerical']['status']}).",
           f"Completeness: {c['completeness']['filled']}/{c['completeness']['sections']} sections filled.", ""]
    misses = [f for f in ex["fields"] if f["result"] not in ("MATCH",) and not f["result"].startswith("SKIPPED")]
    if misses:
        out += ["## Misses", "", "| Field | Period | Source | Expected | Got | Result |", "|---|---|---|---|---|---|"]
        out += [f"| {f['field']} | {f['period']} | {f['source']} | {f['expected']} | {', '.join(f['got']) or '-'} | {f['result']} |"
                for f in misses]
    off_page = [f for f in ex["fields"] if f.get("result") == "MATCH" and not f.get("cited_page_agrees")]
    if off_page:
        out += ["", "## Matched on a different page than the gold set cites", ""]
        out += [f"- {f['field']} {f['period']}: cited {', '.join(f['pages_cited'])}" for f in off_page]
    out += ["", f"Runtime: ingest + compute {c['runtime']['ingest_and_compute_s']} s, outputs {c['runtime']['outputs_s']} s, "
                f"total {c['runtime']['total_s']} s. {c['runtime']['note']}"]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--gold", default=str(ROOT / "data" / "gold_tonbo_starter.json"))
    ap.add_argument("--out", default=str(ROOT / "out" / "eval"))
    ap.add_argument("--cold", action="store_true", help="ignore the parse cache, to time a first run")
    ap.add_argument("--no-review", action="store_true", help="skip the scripted reviewer conflict decisions")
    ap.add_argument("--no-draft", action="store_true", help="do not draft narratives")
    ap.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    a = ap.parse_args(argv)
    card = run_eval(a.gold, a.out, cold=a.cold, review=not a.no_review, draft=not a.no_draft)
    print(json.dumps(card["rubric"], indent=2) if a.json else to_markdown(card))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
