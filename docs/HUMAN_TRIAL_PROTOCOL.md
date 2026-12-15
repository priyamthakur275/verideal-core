# FolioProof Human Stopwatch Time-Trial Protocol

**Purpose:** Measure real analyst wall-clock time saved (Manual vs. FolioProof + Human Maker/Checker Review) on an unseen or non-reference RHP before the December 19/22 AU Bank evaluation.  
**Default Target IPO:** Travelstack Tech Limited (`~/Desktop/Blind_IPO5_RHP.pdf`, 492 pages) — or TMC Transformers (`~/Desktop/TMC_Transformers_RHP_2026-11-27.pdf`, 510+ pages).  
**Integrity Rule:** Do not look at `bench/gold_set_blind5_v1.json`, `bench/blind_ipo5_validation.md`, `bench/gold_set_second_ipo_v1.json`, or `bench/second_ipo_validation.md` before finishing Phase A.

---

## Before You Start
1. Open the RHP PDF in Preview / Adobe Acrobat / browser (for Phase A) and open a blank spreadsheet + blank text/Word note.
2. Have a stopwatch ready (or use the built-in interactive stopwatch inside `python scripts/record_human_trial.py`).
3. Keep `FolioProof` closed during Phase A so the manual baseline is completely unassisted.

---

## Phase A — Manual Analyst Baseline (Stopwatch Running)
Start the stopwatch at `00:00`. Using **only the raw RHP PDF**, find and record all **20 fields** in the worksheet below (with PDF page number), compute basic ratios in your spreadsheet (FY25 & FY26 revenue growth %, FY26 PAT margin %, Q1 FY27 vs FY26 comparison), and write a 5-bullet IC Note summary + open flags.

### Travelstack Tech (20-Field Blind Worksheet — No Spoiled Values)
| # | Field | Domain | Period | Expected Unit | Value (Fill) | PDF Page |
|---|---|---|---|---|---|---|
| 1 | `issuer_name` | issuer | n/a | text | | |
| 2 | `cin` | issuer | n/a | cin | | |
| 3 | `incorporation_date` | issuer | n/a | date | | |
| 4 | `promoters` | issuer | as at RHP | text | | |
| 5 | `face_value` | issue | offer | INR | | |
| 6 | `fresh_issue_amount` | objects | offer | INR_mn | | |
| 7 | `revenue_from_operations` | financial | FY2024 | INR_mn | | |
| 8 | `revenue_from_operations` | financial | FY2025 | INR_mn | | |
| 9 | `revenue_from_operations` | financial | FY2026 | INR_mn | | |
| 10 | `revenue_from_operations` | financial | Q1FY2027 | INR_mn | | |
| 11 | `restated_profit` | financial | FY2024 | INR_mn | | |
| 12 | `restated_profit` | financial | FY2025 | INR_mn | | |
| 13 | `restated_profit` | financial | FY2026 | INR_mn | | |
| 14 | `restated_profit` | financial | Q1FY2027 | INR_mn | | |
| 15 | `total_income` | financial | FY2026 | INR_mn | | |
| 16 | `ebitda` | financial | FY2026 | INR_mn | | |
| 17 | `eps_diluted` | financial | FY2026 | INR | | |
| 18 | `ronw_reported` | valuation | FY2026 | % | | |
| 19 | `operating_cash_flow` | risk | FY2026 | INR_mn | | |
| 20 | `operating_cash_flow` | risk | Q1FY2027 | INR_mn | | |

*(If running on **TMC Transformers** instead of Travelstack Tech, replace rows 15 & 17 with `net_worth (FY2026, INR_mn)` and `top10_customer_revenue_pct (FY2026, %)`.)*

Stop the stopwatch as soon as all 20 fields, basic ratios, and 5-bullet summary are complete. Record **Phase A Manual Minutes**.

---

## Phase B — FolioProof + Human Maker/Checker Review (Stopwatch Running)
1. **Automated Run:** Note the measured cold pipeline runtime (`40.40 s` on Travelstack Tech in `bench/blind_ipo5_validation.json`, or run live: `python -m verideal.run_demo --empty --ingest ~/Desktop/Blind_IPO5_RHP.pdf --id BLIND5-RHP --tier 1`).
2. **Human Review (Stopwatch Running):** Open FolioProof on the generated package and perform a full institutional review:
   - Spot-check extracted values in Extracted data using the evidence panel's Cropped BBox view.
   - Enter any field flagged as `MISSED` / `MISSING_FIELD` (e.g., `ronw_reported FY2026` on Travelstack Tech) using the RHP page reference.
   - Review the Exceptions Queue and 10 Policy Checks.
   - Inspect the generated `.xlsx` IPO Working and `.docx` / `.pdf` IC Note, then complete Maker prepare + Checker approve.
3. Stop the stopwatch and record **Phase B Human Review Minutes**.

---

## Record & Export Results in 1 Command
Run from the repo root:
```bash
.venv/bin/python scripts/record_human_trial.py
```
The CLI accepts either live Enter-to-start/stop stopwatch timing or manual entry of Phase A and Phase B durations, computes:
- `folioproof_total_min = pipeline_s / 60 + review_min`
- `time_saved_min = manual_min - folioproof_total_min`
- `time_saved_pct = 100 * (1 - folioproof_total_min / manual_min)`

It writes `bench/human_time_trial.json` and `bench/human_time_trial.md` and prints a ready-to-paste update line for **Slide 13**.

### Non-Interactive Mode (for scripting)
```bash
.venv/bin/python scripts/record_human_trial.py \
  --non-interactive \
  --analyst "Sarim Ali" \
  --ipo travelstack \
  --manual-min 94.5 \
  --review-min 18.2
```
