# True blind held-out IPO test (5th IPO): Travelstack Tech Limited

Gold set `AU-TRAVELSTACK-BLIND5-20-v1`. Pipeline code changes for this issuer: none (verideal/ unmodified; empty session, no Tonbo reference facts).

| Measure | Result |
|---|---|
| Gold fields matched (value + unit + verbatim quote on cited page) | 19/20 (95.0%) |
| Cited page agrees with gold page | 55.0% |
| Workbook formulas recalculated in LibreOffice | 60 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 22/22 (100.0%) |
| Ratios computed (rest correctly UNAVAILABLE, e.g. no offer price in an RHP) | 10/22 |
| Cited records extracted | 65 |
| Runtime (ingest, extract, compute, outputs) | 40.4 s |
| Policy check statuses | CONDITIONAL 3, FAIL 2, MANUAL_REVIEW 5 |
| Automated conclusion blocked | True |

## By domain

| Domain | Matched | Scored |
|---|---|---|
| financial | 11 | 11 |
| issue | 1 | 1 |
| issuer | 4 | 4 |
| objects | 1 | 1 |
| risk | 2 | 2 |
| valuation | 0 | 1 |

## Field by field

| Field | Period | Expected | Got | Result |
|---|---|---|---|---|
| issuer_name | n/a | Travelstack Tech Limited | Travelstack Tech Limited | MATCH |
| cin | n/a | U74140DL2014PLC267404 | U74140DL2014PLC267404 | MATCH |
| incorporation_date | n/a | April 2, 2014 | April 2, 2014 | MATCH |
| promoters | as at RHP | VAIBHAV AGGARWAL AND ADARSSH MNPURIA | VAIBHAV AGGARWAL AND ADARSSH MNPURIA | MATCH |
| face_value | offer | 1 | 1, 1 | MATCH |
| fresh_issue_amount | offer | 2000.00 | 2000.00 | MATCH |
| revenue_from_operations | FY2024 | 5477.69 | 5477.69, 5477.69, 5477.69 | MATCH |
| revenue_from_operations | FY2025 | 7163.48 | 7163.48, 7163.48, 7163.48 | MATCH |
| revenue_from_operations | FY2026 | 9681.22 | 9681.22, 9681.22, 9681.22 | MATCH |
| revenue_from_operations | Q1FY2027 | 2333.48 | 2333.48 | MATCH |
| restated_profit | FY2024 | -1140.74 | -1140.74 | MATCH |
| restated_profit | FY2025 | -62.71 | -62.71 | MATCH |
| restated_profit | FY2026 | 431.58 | 431.58 | MATCH |
| restated_profit | Q1FY2027 | 29.70 | 29.70 | MATCH |
| total_income | FY2026 | 9750.70 | 9750.70 | MATCH |
| ebitda | FY2026 | 176.40 | 176.40 | MATCH |
| eps_diluted | FY2026 | 2.86 | 2.86 | MATCH |
| ronw_reported | FY2026 | 26.63 |  | MISSED |
| operating_cash_flow | FY2026 | -358.78 | -358.78 | MATCH |
| operating_cash_flow | Q1FY2027 | -51.58 | -51.58 | MATCH |

Documents:

- BLIND5-RHP: 492 pages, 65 cited records, 0 rejected by the citation check

## Blind protocol

Gold set (`bench/gold_set_blind5_v1.json`, SHA-256 `bd5ff0faf69d43fe3edb27a8333ab5627c5273fe2818ce409cd4d3c9cf0397b1`) frozen at `2026-12-14T10:09:02+00:00` UTC before the first run (`generated_at` `2026-12-14T10:09:51+00:00`). Code frozen at commit `0d2eaae`; `verideal/` MD5 fingerprint `f68c03f07195f235985d0ffeafd473c5` identical before and after the run. No rule was changed.

Wrong values accepted: 0 (all 65 extracted records audited against their cited pages). Every miss surfaced as a missing field.

## Diagnosis of misses

- RoNW (1): `Return on Net Worth (in %) 1.52% 26.63% NA* NA*` uses `NA*` rather than `-` for unavailable historical cells (negative net worth in FY25/FY24), so the numeric/dash cell pattern rejected the row rather than guessing.
