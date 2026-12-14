"""Time saved with a human in the loop: measured pipeline runtimes plus a transparent sensitivity table.

    python scripts/time_saved_sensitivity.py

Measured inputs (wall clock, read from bench files written by real runs):
  - Tonbo: bench/rubric_scorecard.json (cold and cached end-to-end runtime)
  - second and blind IPOs: bench/second_ipo_validation.json, bench/blind_ipo_validation.json (cold runtime), if present
Assumptions (not measured; stated so a reader can change them):
  - manual analyst baseline for one IPO working + IC note draft: 90, 180 or 240 minutes
  - human maker + checker review of FolioProof's output: 20 or 30 minutes

Time saved % = 1 - (pipeline runtime + review time) / manual baseline. The slowest measured cold runtime is used.
Writes bench/time_saved_sensitivity.json and a section inside bench/rubric_scorecard.md.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench"
BASELINES_MIN = (90, 180, 240)
REVIEW_MIN = (20, 30)
TARGET_PCT = 60.0
START, END = "<!-- time-saved-sensitivity:start -->", "<!-- time-saved-sensitivity:end -->"


def measured_runs() -> list[dict]:
    runs = []
    sc = json.loads((BENCH / "rubric_scorecard.json").read_text(encoding="utf-8"))
    rt = sc.get("runtime") or {}
    cold = rt.get("cold_total_s") or sc.get("end_to_end_runtime_s")
    runs.append({"ipo": "Tonbo Imaging (reference)", "pages": "554 + 3 docs", "cold_s": cold,
                 "cached_s": rt.get("warm_total_s")})
    for fname, label in (("second_ipo_validation.json", "TMC Transformers (development)"),
                         ("encube_dev_validation.json", "Encube Ethicals (development, after parser)"),
                         ("blind_ipo4_validation.json", "Crystal Crop Protection (development; blind was 9/20)"),
                         ("blind_ipo5_validation.json", "Travelstack Tech (true blind 5th IPO)"),
                         ("carlsberg_postfix_validation.json", "Carlsberg India (development; blind was 10/20)")):
        p = BENCH / fname
        if p.exists():
            r = json.loads(p.read_text(encoding="utf-8"))
            pages = " + ".join(str(v["pages"]) for v in r["documents"].values())
            runs.append({"ipo": label, "pages": pages, "cold_s": r["runtime_s"]["total"], "cached_s": None})
    return runs


def table(runtime_s: float) -> list[dict]:
    rows = []
    for b in BASELINES_MIN:
        for rv in REVIEW_MIN:
            total_min = runtime_s / 60 + rv
            rows.append({"manual_baseline_min": b, "review_min": rv, "folioproof_total_min": round(total_min, 1),
                         "time_saved_pct": round(100 * (1 - total_min / b), 1)})
    return rows


def main() -> int:
    runs = measured_runs()
    worst = max(r["cold_s"] for r in runs if r["cold_s"])
    rows = table(worst)
    worst_case = min(r["time_saved_pct"] for r in rows)
    breakeven = {b: round(b * (1 - TARGET_PCT / 100) - worst / 60, 1) for b in BASELINES_MIN}
    out = {"measured_runs": runs, "runtime_used_s": worst, "assumptions": {"manual_baseline_min": BASELINES_MIN,
           "review_min": REVIEW_MIN}, "sensitivity": rows, "worst_case_time_saved_pct": worst_case,
           "target_pct": TARGET_PCT, "max_review_min_to_still_meet_target": breakeven}
    (BENCH / "time_saved_sensitivity.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    md = [START, "## Time saved: measured runtime and human-in-the-loop sensitivity", "",
          "Measured (wall clock, cold = no parse cache):", "", "| IPO | Pages | Cold run | Cached run |", "|---|---|---|---|"]
    for r in runs:
        md.append(f"| {r['ipo']} | {r['pages']} | {r['cold_s']:.2f} s | {(str(r['cached_s']) + ' s') if r['cached_s'] else '-'} |")
    md += ["", f"Sensitivity (assumptions, not measurements; slowest measured cold run of {worst:.2f} s used):", "",
           "| Manual baseline | Human review | FolioProof total | Time saved |", "|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['manual_baseline_min']} min | {r['review_min']} min | {r['folioproof_total_min']} min | {r['time_saved_pct']}% |")
    md += ["", f"Worst case in this grid: {worst_case}% against AU's >= {TARGET_PCT:.0f}% target. "
           "The target holds while human review stays under "
           + ", ".join(f"{v} min ({b}-min baseline)" for b, v in breakeven.items()) + ".", "",
           "Caveat: the grid assumes the draft is largely complete, as on the development IPOs and on the 5th blind IPO "
           "(19/20 matched, 1 field flagged missing for analyst entry). Earlier unseen layouts missed more fields "
           "(Encube 2/20, Crystal Crop 9/20 before generic parser updates), so review takes longer when rules do not yet cover a layout."
           if (BENCH / "blind_ipo5_validation.json").exists() else "", END]
    block = "\n".join(md) + "\n"
    p = BENCH / "rubric_scorecard.md"
    s = p.read_text(encoding="utf-8")
    if START in s:
        s = s[:s.index(START)] + block + s[s.index(END) + len(END) + 1:]
    else:
        s = s.rstrip("\n") + "\n\n" + block
    p.write_text(s, encoding="utf-8")
    print(block)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
