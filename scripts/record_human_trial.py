"""Interactive 1-command CLI to record a timed human stopwatch trial (Manual vs. FolioProof + review).

    python scripts/record_human_trial.py

Supports either built-in Enter-to-start/Enter-to-stop live stopwatch timing or entering stopwatch
minutes directly. Reads the measured FolioProof cold runtime from bench/blind_ipo5_validation.json
(Travelstack Tech, 40.40 s) or bench/second_ipo_validation.json (TMC Transformers), computes
measured % time saved, writes bench/human_time_trial.json and bench/human_time_trial.md, and
prints a ready-to-paste update line for Slide 13.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench"

IPO_PRESETS = {
    "travelstack": {
        "issuer": "Travelstack Tech Limited",
        "bench_file": BENCH / "blind_ipo5_validation.json",
        "default_pipeline_s": 40.40,
        "fields_count": 20,
    },
    "tmc": {
        "issuer": "TMC Transformers (India) Limited",
        "bench_file": BENCH / "second_ipo_validation.json",
        "default_pipeline_s": 115.15,
        "fields_count": 20,
    },
}


def load_pipeline_runtime_s(ipo_key: str) -> float:
    preset = IPO_PRESETS[ipo_key]
    p = preset["bench_file"]
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        rt = (data.get("runtime_s") or {}).get("total")
        if isinstance(rt, (int, float)) and rt > 0:
            return float(rt)
    return float(preset["default_pipeline_s"])


def compute_trial_metrics(
    analyst: str,
    ipo_key: str,
    manual_min: float,
    review_min: float,
    pipeline_s: float,
    manual_errors: int = 0,
    folioproof_errors: int = 0,
    notes: str = "",
) -> dict:
    if manual_min <= 0:
        raise ValueError("manual_min must be > 0")
    if review_min < 0:
        raise ValueError("review_min must be >= 0")
    if pipeline_s < 0:
        raise ValueError("pipeline_s must be >= 0")

    preset = IPO_PRESETS[ipo_key]
    pipeline_min = pipeline_s / 60.0
    folioproof_total_min = round(pipeline_min + review_min, 2)
    time_saved_min = round(manual_min - folioproof_total_min, 2)
    time_saved_pct = round(100.0 * (1.0 - (folioproof_total_min / manual_min)), 1)
    speedup = round(manual_min / folioproof_total_min, 2) if folioproof_total_min > 0 else None

    slide13_line = (
        f"Measured timed trial ({preset['issuer']}, {preset['fields_count']} fields, analyst: {analyst}): "
        f"{manual_min:.1f} min manual -> {folioproof_total_min:.1f} min FolioProof + review "
        f"({pipeline_s:.1f} s pipeline + {review_min:.1f} min review) = {time_saved_pct:.1f}% time saved"
        + (" (MEETS >= 60% AU target)." if time_saved_pct >= 60.0 else " (below 60% AU target).")
    )

    return {
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "analyst": analyst.strip(),
        "ipo_key": ipo_key,
        "issuer": preset["issuer"],
        "fields_count": preset["fields_count"],
        "manual_min": round(manual_min, 2),
        "pipeline_runtime_s": round(pipeline_s, 2),
        "pipeline_runtime_min": round(pipeline_min, 2),
        "human_review_min": round(review_min, 2),
        "folioproof_total_min": folioproof_total_min,
        "time_saved_min": time_saved_min,
        "time_saved_pct": time_saved_pct,
        "speedup_x": speedup,
        "meets_au_60pct_target": time_saved_pct >= 60.0,
        "manual_errors": int(manual_errors),
        "folioproof_post_review_errors": int(folioproof_errors),
        "notes": notes.strip(),
        "slide13_update_line": slide13_line,
    }


def to_markdown(trial: dict) -> str:
    lines = [
        f"# Measured Human Stopwatch Trial: {trial['issuer']}",
        "",
        f"Recorded at `{trial['recorded_at_utc']}` by **{trial['analyst']}** following `docs/HUMAN_TRIAL_PROTOCOL.md`.",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Scope | {trial['fields_count']} gold fields + basic ratios + IC summary |",
        f"| Phase A — Manual baseline (stopwatch) | {trial['manual_min']:.2f} min |",
        f"| Phase B1 — FolioProof cold pipeline runtime | {trial['pipeline_runtime_s']:.2f} s ({trial['pipeline_runtime_min']:.2f} min) |",
        f"| Phase B2 — Human Maker/Checker review (stopwatch) | {trial['human_review_min']:.2f} min |",
        f"| FolioProof end-to-end total (B1 + B2) | {trial['folioproof_total_min']:.2f} min |",
        f"| Net time saved | {trial['time_saved_min']:.2f} min (**{trial['time_saved_pct']:.1f}%**) |",
        f"| Speedup factor | {trial['speedup_x']}x |",
        f"| Meets AU >= 60% time-saved target | {trial['meets_au_60pct_target']} |",
        f"| Manual errors / FolioProof post-review errors | {trial['manual_errors']} / {trial['folioproof_post_review_errors']} |",
        "",
        "## Ready-to-paste Slide 13 line",
        "",
        f"> {trial['slide13_update_line']}",
        "",
    ]
    if trial.get("notes"):
        lines += ["## Reviewer notes", "", trial["notes"], ""]
    return "\n".join(lines)


def _prompt_duration_min(label: str) -> float:
    mode = input(f"\n[{label}] Enter 's' for live stopwatch, or type minutes directly (e.g. 92.5 or 18m30s): ").strip()
    if mode.lower() == "s":
        input(f"  Press ENTER to START {label} stopwatch...")
        t0 = time.perf_counter()
        input(f"  Stopwatch RUNNING... Press ENTER to STOP {label}...")
        elapsed_s = time.perf_counter() - t0
        mins = round(elapsed_s / 60.0, 2)
        print(f"  Recorded {elapsed_s:.1f} s ({mins:.2f} min)")
        return mins
    low = mode.lower()
    if "m" in low:
        parts = low.replace("s", "").split("m", 1)
        m = float(parts[0].strip() or 0)
        s = float(parts[1].strip() or 0)
        return round(m + s / 60.0, 2)
    return round(float(mode), 2)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Record a timed Manual vs. FolioProof human stopwatch trial.")
    ap.add_argument("--non-interactive", action="store_true", help="Read all values from CLI flags without prompting")
    ap.add_argument("--analyst", default="", help="Analyst name (e.g. 'Sarim Ali')")
    ap.add_argument("--ipo", default="travelstack", choices=sorted(IPO_PRESETS), help="Target IPO preset")
    ap.add_argument("--manual-min", type=float, default=None, help="Phase A manual duration in minutes")
    ap.add_argument("--review-min", type=float, default=None, help="Phase B human review duration in minutes")
    ap.add_argument("--pipeline-s", type=float, default=None, help="Override FolioProof cold runtime in seconds")
    ap.add_argument("--manual-errors", type=int, default=0)
    ap.add_argument("--folioproof-errors", type=int, default=0)
    ap.add_argument("--notes", default="")
    ap.add_argument("--out-dir", default=str(BENCH), help="Output directory (default: bench/)")
    a = ap.parse_args(argv)

    if a.non_interactive:
        if not a.analyst.strip() or a.manual_min is None or a.review_min is None:
            ap.error("--non-interactive requires --analyst, --manual-min, and --review-min")
        analyst = a.analyst
        ipo_key = a.ipo
        manual_min = a.manual_min
        review_min = a.review_min
        pipeline_s = a.pipeline_s if a.pipeline_s is not None else load_pipeline_runtime_s(ipo_key)
        manual_errors = a.manual_errors
        folioproof_errors = a.folioproof_errors
        notes = a.notes
    else:
        print("=== FolioProof Human Stopwatch Trial Recorder ===")
        print("Protocol: docs/HUMAN_TRIAL_PROTOCOL.md\n")
        analyst = a.analyst or input("Analyst name (e.g. Sarim Ali): ").strip()
        ipo_in = input("IPO [travelstack / tmc] (default: travelstack): ").strip().lower() or "travelstack"
        ipo_key = ipo_in if ipo_in in IPO_PRESETS else "travelstack"
        default_s = load_pipeline_runtime_s(ipo_key)
        manual_min = a.manual_min if a.manual_min is not None else _prompt_duration_min("Phase A Manual Baseline")
        review_min = a.review_min if a.review_min is not None else _prompt_duration_min("Phase B FolioProof Human Review")
        ps_raw = input(f"\nFolioProof cold runtime in seconds (Enter for measured {default_s:.2f} s): ").strip()
        pipeline_s = float(ps_raw) if ps_raw else default_s
        me_raw = input("Manual baseline errors spotted on check (Enter for 0): ").strip()
        manual_errors = int(me_raw) if me_raw else 0
        fe_raw = input("FolioProof post-review errors (Enter for 0): ").strip()
        folioproof_errors = int(fe_raw) if fe_raw else 0
        notes = input("Short observation notes (optional): ").strip()

    trial = compute_trial_metrics(
        analyst=analyst,
        ipo_key=ipo_key,
        manual_min=manual_min,
        review_min=review_min,
        pipeline_s=pipeline_s,
        manual_errors=manual_errors,
        folioproof_errors=folioproof_errors,
        notes=notes,
    )

    out_dir = Path(a.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "human_time_trial.json"
    md_path = out_dir / "human_time_trial.md"
    json_path.write_text(json.dumps(trial, indent=2), encoding="utf-8")
    md_path.write_text(to_markdown(trial), encoding="utf-8")

    print("\n" + "=" * 72)
    print(f"Saved: {json_path}")
    print(f"Saved: {md_path}")
    print("-" * 72)
    print("PASTE INTO SLIDE 13:")
    print(trial["slide13_update_line"])
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
