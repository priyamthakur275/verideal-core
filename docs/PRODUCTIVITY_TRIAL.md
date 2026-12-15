# Productivity Trial Protocol — Manual vs. FolioProof

**Participants:** Priyam Thakur and Sarim Ali  
**Goal:** Measure wall-clock time and error rate for one full IPO working and IC note draft prepared manually versus with FolioProof + Maker/Checker review on the same Red Herring Prospectus (RHP).  
**Status:** Protocol ready; no human trial results have been recorded yet.

---

## 1. Setup & Rules

1. Pick one public SEBI RHP (recommended: Travelstack Tech `~/Desktop/Blind_IPO5_RHP.pdf`, 492 pages, or Atomberg Technologies `~/Desktop/Blind_IPO8_RHP.pdf`, 581 pages).
2. Do not open any `bench/gold_set_*.json`, `bench/*_validation.*`, or `out/` file before finishing the manual run.
3. Both participants time the same 20-field scope (4 issuer, 1 issue, 1 objects, 11 restated financial, 1 valuation, 2 cash flow / risk) plus basic YoY ratios, policy rule checks, and a 5-bullet IC summary.
4. Machine pipeline benchmarking is run separately via:
   ```bash
   .venv/bin/python scripts/run_productivity_trial.py
   ```
5. Human trial timing can be recorded via `scripts/record_human_trial.py` after completing both runs below.

---

## 2. Procedure

### Run A — Manual Analyst Baseline (FolioProof Closed)
1. Start a stopwatch and record `Start time`.
2. Using only the raw RHP PDF, a blank spreadsheet, and a blank document, extract the 20 fields with PDF page references, compute FY2025/FY2026 growth and PAT margins, check the 7 mandatory rules + 3 limits, and draft a 5-bullet IC summary.
3. Stop the stopwatch and record `End time` and `Elapsed (min)`.
4. After both runs finish, score the manual sheet against the RHP to count `Errors found`.

### Run B — FolioProof + Human Maker/Checker Review
1. Start the local server offline (`VERIDEAL_LLM_PROVIDER=offline_stub uvicorn verideal.app:app --port 8000`) and reset to an empty Mainboard package.
2. Start the stopwatch and record `Start time`.
3. In **Sources**, upload the RHP PDF and wait for ingestion.
4. In **Extracted data**, spot-check values using evidence panel bounding-box crops and verify/correct any missed or flagged fields.
5. Review **Calculations**, **Policy checks**, **Exceptions**, and **IC note**, complete Maker **Mark prepared**, switch to a different Checker user, **Approve**, and click **Generate all five files**.
6. Stop the stopwatch and record `End time` and `Elapsed (min)`. Count any remaining `Errors found` after review.

---

## 3. Results Table (Leave Empty Until Run Is Completed)

| Run | Method | RHP / Issuer | Reviewer | Start time | End time | Elapsed (min) | Errors found | Notes |
|---|---|---|---|---|---|---|---|---|
| 1 | Manual | | | | | | | |
| 2 | FolioProof + review | | | | | | | |
| 3 | Manual | | | | | | | |
| 4 | FolioProof + review | | | | | | | |
