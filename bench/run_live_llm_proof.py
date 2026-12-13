"""Generate permanent, auditable JSON proof logs for FolioProof's live LLM integrations.

Writes:
  1. `bench/live_llm_extraction_result.json` — live `LLMExtractor` run on Tonbo's real RHP
     pages `[94, 139, 263, 409]` verified through `verify_candidate` / `to_records`.
  2. `bench/live_llm_narration_result.json`  — live `Session.draft_narratives()` run across all 8
     narrated Tonbo IC Note sections verified through `llm_narrator.validate` + SHA-256 audit log.

Usage:
    python bench/run_live_llm_proof.py

Loads `.env` if present (never prints or logs API keys or `.env` values, and never touches or
serializes licensed CRISIL prose).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def _load_dotenv_into_env(dotenv_path: Path) -> list[str]:
    """Load `.env` into `os.environ` (setdefault) and return sensitive values solely for leak-scanning."""
    secrets: list[str] = []
    if not dotenv_path.exists():
        return secrets
    for raw in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)
        if "KEY" in k.upper() and len(v) > 6:
            secrets.append(v)
    return secrets


def _assert_clean_json(payload: dict, secret_values: list[str], label: str) -> str:
    rendered = json.dumps(payload, indent=2, ensure_ascii=False)
    for sv in secret_values:
        if sv and sv in rendered:
            raise AssertionError(f"Secret value leaked into {label}!")
    for pat in (r"AIza[0-9A-Za-z_-]{20,}", r"sk-ant-[0-9A-Za-z_-]{20,}", r"sk-[0-9A-Za-z]{25,}"):
        if re.search(pat, rendered):
            raise AssertionError(f"API key pattern matched in {label}!")
    for forbidden in ("Key Rating Drivers", "Analytical Approach", "Liquidity:", "asset light"):
        if forbidden.lower() in rendered.lower():
            raise AssertionError(f"Licensed rating prose marker '{forbidden}' found in {label}!")
    return rendered


def run_extraction_proof(client, secret_values: list[str]) -> dict:
    from verideal.extraction import LLMExtractor, to_records
    from verideal.models import SourceTier
    from verideal.parsing import parse_pdf

    rhp_path = ROOT / "data" / "filings" / "Tonbo_RHP_2026-10-10.pdf"
    pages_tested = [94, 139, 263, 409]
    doc = parse_pdf(rhp_path)

    t0 = time.perf_counter()
    ext = LLMExtractor(client, pages_per_call=2, fallback="none")
    hist_start = len(getattr(client, "usage_history", []))
    cands = ext.extract(doc, page_numbers=pages_tested)
    recs, rejected = to_records(cands, doc, "TONBO-RHP", SourceTier.RHP, "TONBO-RHP")
    elapsed = time.perf_counter() - t0
    usage_calls = getattr(client, "usage_history", [])[hist_start:]

    if ext.used_fallback:
        raise RuntimeError("Live extraction unexpectedly fell back to offline_stub")

    verified_fields = []
    for r in recs:
        pg_num = int((r.page_or_section or "p.1").split()[0].lstrip("p."))
        quote = " ".join((r.note or "").split("evidence: ", 1)[1].split()).lower()
        page_flat = " ".join(doc.page(pg_num).text.split()).lower()
        quote_ok = bool(quote and quote in page_flat)
        if not quote_ok:
            raise AssertionError(f"Accepted record failed independent quote check: {r.record_id}")
        verified_fields.append({
            "field_name": r.field_name,
            "period": r.period,
            "value": str(r.value),
            "unit": r.unit,
            "page_or_section": r.page_or_section,
            "quote_verified": quote_ok,
        })

    result = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "provider": getattr(client, "name", type(client).__name__),
        "model": getattr(client, "model", "unknown"),
        "rhp_file": rhp_path.name,
        "rhp_sha256": doc.checksum,
        "pages_tested": pages_tested,
        "total_extracted": len(cands),
        "verbatim_verified_accepted_count": len(recs),
        "guard_rejected_count": len(rejected),
        "elapsed_seconds": round(elapsed, 2),
        "used_offline_fallback": ext.used_fallback,
        "token_usage": {
            "calls": len(usage_calls),
            "input_tokens": sum(u.get("input_tokens", 0) for u in usage_calls),
            "output_tokens": sum(u.get("output_tokens", 0) for u in usage_calls),
            "total_tokens": sum(u.get("total_tokens", 0) for u in usage_calls),
            "source": usage_calls[0].get("token_source") if usage_calls else "unknown",
        },
        "verified_fields": verified_fields,
        "rejected_candidates": [
            {"field_name": c.field_name, "period": c.period, "pdf_page": c.pdf_page, "reason": why}
            for c, why in rejected
        ],
    }

    out_path = BENCH / "live_llm_extraction_result.json"
    out_path.write_text(_assert_clean_json(result, secret_values, out_path.name) + "\n", encoding="utf-8")
    return result


def run_narration_proof(client, secret_values: list[str]) -> dict:
    from verideal import llm_narrator as N
    from verideal.pipeline import Session, apply_demo_review

    session = Session(filings=True)
    apply_demo_review(session)

    audit_start = len(session.log.events)
    hist_start = len(getattr(client, "usage_history", []))
    t0 = time.perf_counter()
    statuses = session.draft_narratives(client, author="live_proof", )
    elapsed = time.perf_counter() - t0
    usage_calls = getattr(client, "usage_history", [])[hist_start:]

    new_events = session.log.events[audit_start:]
    if any(ev.user_or_system_action == "PROVIDER_UNREACHABLE" for ev in new_events):
        raise RuntimeError("Live narration hit PROVIDER_UNREACHABLE; expected pure live run")

    sections_report = []
    for sec in session.sections:
        if sec.section_name not in statuses:
            continue
        status = statuses[sec.section_name]
        if sec.narrative.startswith("[AI NARRATIVE] (offline template)"):
            raise RuntimeError(f"Section '{sec.section_name}' used offline template instead of live model")

        raw_prose = sec.narrative.removeprefix("[AI NARRATIVE]").strip()
        ctx = N.section_context(session, sec.section_name)
        violations = N.validate(raw_prose, ctx)
        if violations:
            raise AssertionError(f"Guard violations in accepted section '{sec.section_name}': {violations}")

        sec_events = [
            ev for ev in new_events
            if ev.reason.startswith(f"{sec.section_name}:")
            and ev.user_or_system_action in ("DRAFT_NARRATIVE", "REJECT_NARRATIVE")
        ]
        attempts_used = len(sec_events) or 1
        excerpt = raw_prose[:160] + ("…" if len(raw_prose) > 160 else "")

        sections_report.append({
            "section": sec.section_name,
            "status": status,
            "attempts_used": attempts_used,
            "guard_violations_count": len(violations),
            "guard_violations": violations,
            "char_count": len(raw_prose),
            "sanitized_excerpt": excerpt,
        })

    result = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "provider": getattr(client, "name", type(client).__name__),
        "model": getattr(client, "model", "unknown"),
        "elapsed_seconds": round(elapsed, 2),
        "sections_drafted": len(sections_report),
        "all_passed_guard": all(s["guard_violations_count"] == 0 and s["status"].startswith("DRAFTED") for s in sections_report),
        "audit_chain_verified": session.log.verify(),
        "token_usage": {
            "calls": len(usage_calls),
            "input_tokens": sum(u.get("input_tokens", 0) for u in usage_calls),
            "output_tokens": sum(u.get("output_tokens", 0) for u in usage_calls),
            "total_tokens": sum(u.get("total_tokens", 0) for u in usage_calls),
            "source": usage_calls[0].get("token_source") if usage_calls else "unknown",
        },
        "sections": sections_report,
    }

    out_path = BENCH / "live_llm_narration_result.json"
    out_path.write_text(_assert_clean_json(result, secret_values, out_path.name) + "\n", encoding="utf-8")
    return result


def main() -> int:
    secrets = _load_dotenv_into_env(ROOT / ".env")
    from verideal.llm_narrator import OfflineStubClient, client_from_env

    client = client_from_env()
    if isinstance(client, OfflineStubClient):
        raise SystemExit("Configure VERIDEAL_LLM_PROVIDER (e.g. gemini) in .env before running live proof.")

    print(f"Running live FolioProof LLM proof with provider={client.name} model={client.model} ...")
    ext_res = run_extraction_proof(client, secrets)
    print(f"  [1/2] Extraction proof saved -> bench/live_llm_extraction_result.json "
          f"({ext_res['verbatim_verified_accepted_count']}/{ext_res['total_extracted']} verbatim-verified in {ext_res['elapsed_seconds']}s)")

    nar_res = run_narration_proof(client, secrets)
    print(f"  [2/2] Narration proof saved  -> bench/live_llm_narration_result.json "
          f"({nar_res['sections_drafted']} sections drafted in {nar_res['elapsed_seconds']}s, guard violations=0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
