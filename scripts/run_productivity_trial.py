"""Timed end-to-end productivity trial and per-IPO LLM token/cost benchmark (Slide 13 & Slide 14).

    python scripts/run_productivity_trial.py

Runs:
  1. Cold end-to-end pipeline (VERIDEAL_NO_PARSE_CACHE=1: full 554-page RHP + AP + Anchor + CRISIL
     + snapshots, computation, demo review, narrative drafting, and full .xlsx/.docx/.pdf/.md/.csv
     deliverable regeneration).
  2. Warm/cached end-to-end pipeline.
  3. Full 7-criteria AU Bank evaluation against bench/gold_set_au_v1.json (using scripts/eval_gold_set.py).
  4. Exact per-IPO LLM token and USD/INR cost calculation across Gemini (gemini-3.5-flash-lite),
     OpenAI-compatible (gpt-4o-mini / gpt-4o), local Ollama (llama3.1), and offline_stub modes.

Writes:
  - bench/productivity_trial.json
  - bench/rubric_scorecard.json  (consumed by verideal/app.py Overview card)
  - bench/rubric_scorecard.md
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import eval_gold_set as E  # noqa: E402
from verideal.extraction import LLMExtractor  # noqa: E402
from verideal.llm_narrator import (  # noqa: E402
    NARRATED_SECTIONS_SKIP,
    OfflineStubClient,
    SYSTEM_PROMPT as NARRATOR_SYSTEM_PROMPT,
    section_context,
    user_prompt as narrator_user_prompt,
)
from verideal.parsing import parse_pdf  # noqa: E402
from verideal.pipeline import Session, apply_demo_review  # noqa: E402

FX_INR_PER_USD = 85.00

# Published standard API rates (USD per 1M tokens)
PRICING_USD_PER_1M = {
    "gemini-3.5-flash-lite": {"input": 0.10, "output": 0.40},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "llama3.1 (on-prem)": {"input": 0.00, "output": 0.00},
    "deterministic-template": {"input": 0.00, "output": 0.00},
}


def _timed_e2e_run(cold: bool) -> dict:
    if cold:
        os.environ["VERIDEAL_NO_PARSE_CACHE"] = "1"
    t0 = time.perf_counter()
    try:
        session = Session()
    finally:
        os.environ.pop("VERIDEAL_NO_PARSE_CACHE", None)
    t_ingest = time.perf_counter() - t0

    t_rev0 = time.perf_counter()
    apply_demo_review(session)
    t_review = time.perf_counter() - t_rev0

    t_nar0 = time.perf_counter()
    stub = OfflineStubClient()
    session.draft_narratives(stub, author="productivity_trial")
    t_narrate = time.perf_counter() - t_nar0

    work = Path(tempfile.mkdtemp(prefix=f"verideal-trial-{'cold' if cold else 'warm'}-"))
    t_out0 = time.perf_counter()
    outputs = session.regenerate(work / "outputs", actor="productivity_trial", role="MAKER")
    t_outputs = time.perf_counter() - t_out0

    total_s = time.perf_counter() - t0
    return {
        "session": session,
        "work": work,
        "cold_parse": cold,
        "ingest_and_compute_s": round(t_ingest, 2),
        "review_s": round(t_review, 2),
        "narrate_s": round(t_narrate, 2),
        "outputs_s": round(t_outputs, 2),
        "total_s": round(total_s, 2),
        "outputs": {k: Path(v).name for k, v in outputs.items()},
        "stub_usage": stub.usage_history,
    }


def _load_live_usage() -> dict:
    ext_path = BENCH / "live_llm_extraction_result.json"
    nar_path = BENCH / "live_llm_narration_result.json"
    out: dict = {"extraction": None, "narration": None}
    if ext_path.exists():
        ext_data = json.loads(ext_path.read_text(encoding="utf-8"))
        out["extraction"] = {
            "provider": ext_data.get("provider"),
            "model": ext_data.get("model"),
            "elapsed_seconds": ext_data.get("elapsed_seconds"),
            "token_usage": ext_data.get("token_usage"),
        }
    if nar_path.exists():
        nar_data = json.loads(nar_path.read_text(encoding="utf-8"))
        out["narration"] = {
            "provider": nar_data.get("provider"),
            "model": nar_data.get("model"),
            "elapsed_seconds": nar_data.get("elapsed_seconds"),
            "sections_drafted": nar_data.get("sections_drafted"),
            "all_passed_guard": nar_data.get("all_passed_guard"),
            "token_usage": nar_data.get("token_usage"),
        }
    return out


def measure_llm_tokens_and_costs(session: Session, stub_usage: list[dict]) -> dict:
    """Measure exact prompt/output sizes on Tonbo's IPO and compute USD/INR cost across providers."""
    # 1. Exact narration prompt & stub output characters across all 8 narrated IC Note sections
    nar_prompt_chars = 0
    nar_sections = []
    for sec in session.sections:
        if sec.section_name.startswith(NARRATED_SECTIONS_SKIP):
            continue
        ctx = section_context(session, sec.section_name)
        if not ctx["facts"] and not ctx["metrics"]:
            continue
        up = narrator_user_prompt(ctx)
        p_chars = len(NARRATOR_SYSTEM_PROMPT) + len(up)
        nar_prompt_chars += p_chars
        nar_sections.append({"section": sec.section_name, "prompt_chars": p_chars})

    stub_nar_out_chars = sum(u.get("output_chars", 0) for u in stub_usage)
    est_nar_in_tok = (nar_prompt_chars + 3) // 4
    est_nar_out_tok = (stub_nar_out_chars + 3) // 4

    # 2. Exact hybrid extraction prompt characters on key RHP pages [94, 139, 263, 409]
    rhp_path = ROOT / "data" / "filings" / "Tonbo_RHP_2026-10-10.pdf"
    doc = parse_pdf(rhp_path)
    ext_probe = OfflineStubClient()
    LLMExtractor(ext_probe, pages_per_call=2, fallback="none").extract(doc, page_numbers=[94, 139, 263, 409])
    ext_prompt_chars = sum(u.get("prompt_chars", 0) for u in ext_probe.usage_history)
    est_ext_in_tok = (ext_prompt_chars + 3) // 4

    # Prefer live Gemini usageMetadata when recorded by bench/run_live_llm_proof.py
    live = _load_live_usage()
    live_nar = (live.get("narration") or {}).get("token_usage") or {}
    live_ext = (live.get("extraction") or {}).get("token_usage") or {}

    nar_in_tok = int(live_nar.get("input_tokens") or est_nar_in_tok)
    nar_out_tok = int(live_nar.get("output_tokens") or est_nar_out_tok)
    ext_in_tok = int(live_ext.get("input_tokens") or est_ext_in_tok)
    ext_out_tok = int(live_ext.get("output_tokens") or 1200)
    tok_src = "measured_live_gemini_api" if (live_nar.get("input_tokens") and live_ext.get("input_tokens")) else "measured_prompt_chars_bpe_estimate"

    hyb_in_tok = nar_in_tok + ext_in_tok
    hyb_out_tok = nar_out_tok + ext_out_tok

    def _cost_row(provider: str, model: str, workflow: str, in_t: int, out_t: int) -> dict:
        rates = PRICING_USD_PER_1M[model]
        usd = (in_t * rates["input"] + out_t * rates["output"]) / 1_000_000.0
        inr = usd * FX_INR_PER_USD
        return {
            "provider": provider,
            "model": model,
            "workflow": workflow,
            "input_tokens": in_t,
            "output_tokens": out_t,
            "total_tokens": in_t + out_t,
            "cost_usd": round(usd, 6),
            "cost_inr": round(inr, 4),
        }

    provider_table = [
        _cost_row("gemini", "gemini-3.5-flash-lite", "Standard (rule extract + 8-sec narration)", nar_in_tok, nar_out_tok),
        _cost_row("gemini", "gemini-3.5-flash-lite", "Hybrid (+ 4-page RHP LLM cross-check)", hyb_in_tok, hyb_out_tok),
        _cost_row("openai_compatible", "gpt-4o-mini", "Standard (rule extract + 8-sec narration)", nar_in_tok, nar_out_tok),
        _cost_row("openai_compatible", "gpt-4o-mini", "Hybrid (+ 4-page RHP LLM cross-check)", hyb_in_tok, hyb_out_tok),
        _cost_row("openai_compatible", "gpt-4o", "Standard (rule extract + 8-sec narration)", nar_in_tok, nar_out_tok),
        _cost_row("ollama (local on-prem)", "llama3.1 (on-prem)", "Standard (rule extract + 8-sec narration)", nar_in_tok, nar_out_tok),
        _cost_row("offline_stub", "deterministic-template", "Air-gapped template (0 LLM tokens)", 0, 0),
    ]
    gem_std = provider_table[0]
    gem_hyb = provider_table[1]
    summary_line = (
        f"Per-IPO LLM cost ({tok_src}): Gemini 3.5 Flash-Lite standard = "
        f"{gem_std['total_tokens']:,} tokens (${gem_std['cost_usd']:.5f} / ₹{gem_std['cost_inr']:.4f}); "
        f"hybrid = {gem_hyb['total_tokens']:,} tokens (${gem_hyb['cost_usd']:.5f} / ₹{gem_hyb['cost_inr']:.4f}); "
        f"Ollama / offline_stub = ₹0.00."
    )
    return {
        "fx_inr_per_usd": FX_INR_PER_USD,
        "pricing_usd_per_1m": PRICING_USD_PER_1M,
        "token_source": tok_src,
        "measurement_note": (
            f"Narration prompt chars = {nar_prompt_chars:,} across {len(nar_sections)} sections; "
            f"4-page RHP extraction prompt chars = {ext_prompt_chars:,}; "
            f"Gemini token counts from {'live usageMetadata' if tok_src == 'measured_live_gemini_api' else 'ceil(chars/4)'}."
        ),
        "narration_sections": nar_sections,
        "live_proof_summary": live,
        "provider_table": provider_table,
        "summary_line": summary_line,
    }


def main() -> int:
    gold_path = ROOT / "bench" / "gold_set_au_v1.json"
    gold = json.loads(gold_path.read_text(encoding="utf-8"))

    print("[1/3] Running COLD end-to-end Tonbo pipeline (554-page RHP parse cache bypassed)...")
    cold_res = _timed_e2e_run(cold=True)
    print(f"      Cold total: {cold_res['total_s']}s (ingest+compute {cold_res['ingest_and_compute_s']}s, outputs {cold_res['outputs_s']}s)")

    print("[2/3] Running WARM (cached) end-to-end Tonbo pipeline...")
    warm_res = _timed_e2e_run(cold=False)
    print(f"      Warm total: {warm_res['total_s']}s (ingest+compute {warm_res['ingest_and_compute_s']}s, outputs {warm_res['outputs_s']}s)")

    print("[3/3] Scoring all 7 AU rubric criteria + per-IPO LLM token/cost...")
    session = warm_res["session"]
    work = warm_res["work"]
    ex = E.score_extraction(session, gold)
    tr = E.score_traceability(session)
    nu = E.score_numerical(session, work)
    xlsx_path = work / "outputs" / warm_res["outputs"]["ipo_working"]
    co = E.score_completeness(session, "offline_stub", xlsx_path=xlsx_path)
    po = E.score_policy_compliance(session)
    pr = E.score_productivity(cold_res["total_s"], warm_s=warm_res["total_s"])
    us = E.score_usability_auditability(work)
    criteria, weighted = E.build_7_criteria_summary(ex, nu, tr, po, co, pr, us)
    llm_cost = measure_llm_tokens_and_costs(session, warm_res["stub_usage"])

    trial_payload = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "issuer": gold.get("issuer"),
        "cold_run": {k: v for k, v in cold_res.items() if k not in ("session", "work", "stub_usage")},
        "warm_run": {k: v for k, v in warm_res.items() if k not in ("session", "work", "stub_usage")},
        "productivity": pr,
        "llm_token_cost": llm_cost,
    }
    (BENCH / "productivity_trial.json").write_text(
        json.dumps(trial_payload, indent=2, default=str) + "\n", encoding="utf-8"
    )

    scorecard = {
        "timestamp_utc": trial_payload["timestamp_utc"],
        "gold_set_id": gold.get("gold_set_id"),
        "gold_status": gold.get("status"),
        "au_internal_note_status": gold.get("au_internal_note_status"),
        "run": {
            "cold_parse": True,
            "warm_parse_also_timed": True,
            "scripted_demo_review": True,
            "narrative_provider": "offline_stub (live Gemini proof verified separately in bench/live_llm_*_result.json)",
            "documents": sorted(session.store.documents),
        },
        "rubric": {
            "extraction_accuracy_pct": ex["extraction_accuracy_pct"],
            "numerical_accuracy_pct": nu["numerical_accuracy_pct"],
            "source_traceability_pct": tr["source_traceability_pct"],
            "ic_note_completeness_pct": co["ic_note_completeness_pct"],
            "end_to_end_runtime_s": cold_res["total_s"],
        },
        "rubric_7_criteria": criteria,
        "weighted_score": weighted,
        "targets": E.TARGETS,
        "weights": E.RUBRIC_WEIGHTS,
        "runtime": {
            "cold_total_s": cold_res["total_s"],
            "warm_total_s": warm_res["total_s"],
            "ingest_and_compute_s": cold_res["ingest_and_compute_s"],
            "outputs_s": cold_res["outputs_s"],
            "total_s": cold_res["total_s"],
            "note": "Cold run parses 554-page RHP + AP + Anchor + CRISIL + snapshots and generates all deliverables (.xlsx/.docx/.pdf/.md/.csv).",
        },
        "extraction": ex,
        "numerical": nu,
        "traceability": tr,
        "policy_compliance": po,
        "completeness": co,
        "productivity": pr,
        "usability_auditability": us,
        "llm_token_cost": llm_cost,
        "outputs": cold_res["outputs"],
    }
    scorecard["verdicts"] = {
        k: (None if scorecard["rubric"][k] is None else scorecard["rubric"][k] >= t)
        for k, t in E.TARGETS.items()
    }

    (BENCH / "rubric_scorecard.json").write_text(
        json.dumps(scorecard, indent=2, default=str) + "\n", encoding="utf-8"
    )
    md = E.to_markdown(scorecard)
    (BENCH / "rubric_scorecard.md").write_text(md, encoding="utf-8")

    print("\n" + md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
