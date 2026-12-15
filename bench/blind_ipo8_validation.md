# True blind held-out IPO test (8th IPO): Atomberg Technologies Limited

- **Issuer**: Atomberg Technologies Limited (`U72900MH2012PLC229788`)
- **Sector**: Consumer Appliances · fresh issue + OFS
- **RHP date / pages**: December 6, 2026 / filed with ROC December 7, 2026 (`2026-12-07`), 581 pages
- **RHP SHA-256**: `44cac0e37ba89e0c748e8bb20d9a768542d670cb401a8301a891b630a5c6117f`
- **Gold set**: `AU-ATOMBERG-BLIND8-20-v1` ([`bench/gold_set_blind8_v1.json`](file:///Users/priyam/.gemini/antigravity/scratch/verideal-core/bench/gold_set_blind8_v1.json))
- **Gold set SHA-256**: `b9005eb8527fab4a80672c407712c793bd040b8959211e84da03b6644af8c7d5`
- **Frozen code commit / MD5**: `2bc4461` (`cat verideal/*.py | md5` = `5d9a7b2da9c832574325d04d3adb702a`, unchanged before, during, and after the run)
- **Pipeline code changes for this issuer**: none (`verideal/` and `scripts/eval_second_ipo.py` unmodified; empty session, no Tonbo reference facts)

| Measure | Result |
|---|---|
| Gold fields matched (value + unit + verbatim quote on cited page) | 18/20 (90.0%) |
| Cited page agrees with gold page | 45.0% |
| Workbook formulas recalculated in LibreOffice | 68 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 26/26 (100.0%) |
| Ratios computed (rest correctly UNAVAILABLE, e.g. no offer price in an RHP) | 9/26 |
| Cited records extracted | 56 |
| Wrong values accepted (full 56-record audit) | 0 |
| Runtime (ingest, extract, compute, outputs) | 73.73 s (70.97 s ingest/compute, 2.76 s outputs) |
| Policy check statuses | CONDITIONAL 3, FAIL 2, MANUAL_REVIEW 5 |
| Automated conclusion blocked | True |

## By domain

| Domain | Matched | Scored |
|---|---|---|
| financial | 10 | 11 |
| issue | 1 | 1 |
| issuer | 4 | 4 |
| objects | 1 | 1 |
| risk | 2 | 2 |
| valuation | 0 | 1 |

## Field by field

| Field | Period | Expected | Got | Result |
|---|---|---|---|---|
| issuer_name | n/a | Atomberg Technologies Limited | Atomberg Technologies Limited | MATCH |
| cin | n/a | U72900MH2012PLC229788 | U72900MH2012PLC229788 | MATCH |
| incorporation_date | n/a | April 17, 2012 | April 17, 2012 | MATCH |
| promoters | as at RHP | MANOJ KUMAR MEENA AND SIBABRATA DAS | MANOJ KUMAR MEENA AND SIBABRATA DAS | MATCH |
| face_value | offer | 10 | 10, 10, 10 | MATCH |
| fresh_issue_amount | offer | 4250.00 | 4250.00 | MATCH |
| revenue_from_operations | FY2024 | 7969.76 | 7969.76 | MATCH |
| revenue_from_operations | FY2025 | 9595.12 | 9595.12 | MATCH |
| revenue_from_operations | FY2026 | 12937.67 | 12937.67 | MATCH |
| revenue_from_operations | H1FY2027 | 9636.10 | 9636.10 | MATCH |
| restated_profit | FY2024 | -1990.80 | -1990.80 | MATCH |
| restated_profit | FY2025 | -1174.05 | -1174.05 | MATCH |
| restated_profit | FY2026 | -1488.81 | -1488.81 | MATCH |
| restated_profit | H1FY2027 | 158.96 | 158.96 | MATCH |
| total_income | FY2026 | 13240.34 | 13240.34 | MATCH |
| ebitda | FY2026 | -330.04 | -330.04 | MATCH |
| eps_diluted | FY2026 | -3.09 |  | MISSED |
| ronw_reported | FY2026 | -67.05 |  | MISSED |
| operating_cash_flow | FY2026 | -2483.60 | -2483.60 | MATCH |
| operating_cash_flow | H1FY2027 | -165.44 | -165.44 | MATCH |

Documents:

- BLIND8-RHP: 581 pages, 56 cited records, 0 rejected by the citation check (OCR pages: `[4, 279, 346]`)

## Blind protocol

Gold set (`bench/gold_set_blind8_v1.json`, SHA-256 `b9005eb8527fab4a80672c407712c793bd040b8959211e84da03b6644af8c7d5`) frozen at `2026-12-15T09:43:02+00:00` UTC before the first run (`generated_at` `2026-12-15T09:44:58+00:00`). Code frozen at commit `2bc4461`; `verideal/*.py` MD5 fingerprint `5d9a7b2da9c832574325d04d3adb702a` identical before, during, and after the run. No rule was changed.

**Wrong values accepted: 0** across all 56 extracted records audited against `~/Desktop/Blind_IPO8_RHP.pdf`.

## Diagnosis of misses (no rules modified)

1. **`eps_diluted` (1 miss: FY2026)**: `p.438` prints `Diluted profit/(loss) per equity share attributable to owners of the Holding Company [In ₹] (2)` (using `profit/(loss) per equity share` and bracketed `[In ₹]`) and `p.95` uses `ii) Diluted profit/(loss) per equity share attributable to owners of the Holding Company [In INR]`, neither matching `ICDRStandardExtractor`'s EPS label patterns.
2. **`ronw_reported` (1 miss: FY2026)**: `p.438` prints negative RoNW values with `%` inside the closing parenthesis (`(67.05%)`), whereas `ICDRStandardExtractor`'s numeric cell regex expects `%` after the closing parenthesis (`\)?%?`).
