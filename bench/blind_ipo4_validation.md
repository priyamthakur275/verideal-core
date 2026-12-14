# True blind held-out IPO test (4th IPO): Crystal Crop Protection Limited

Gold set `AU-CRYSTAL-BLIND-20-v1`. Pipeline code changes for this issuer: none (verideal/ unmodified; empty session, no Tonbo reference facts).

| Measure | Result |
|---|---|
| Gold fields matched (value + unit + verbatim quote on cited page) | 9/20 (45.0%) |
| Cited page agrees with gold page | 45.0% |
| Workbook formulas recalculated in LibreOffice | 60 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 22/22 (100.0%) |
| Ratios computed (rest correctly UNAVAILABLE, e.g. no offer price in an RHP) | 2/22 |
| Cited records extracted | 25 |
| Runtime (ingest, extract, compute, outputs) | 115.15 s |
| Policy check statuses | CONDITIONAL 3, FAIL 1, MANUAL_REVIEW 6 |
| Automated conclusion blocked | True |

## By domain

| Domain | Matched | Scored |
|---|---|---|
| financial | 5 | 11 |
| issue | 1 | 1 |
| issuer | 3 | 4 |
| objects | 0 | 1 |
| risk | 0 | 2 |
| valuation | 0 | 1 |

## Field by field

| Field | Period | Expected | Got | Result |
|---|---|---|---|---|
| issuer_name | n/a | Crystal Crop Protection Limited | Crystal Crop Protection Limited | MATCH |
| cin | n/a | U72100GJ1994PLC097033 | U72100GJ1994PLC097033 | MATCH |
| incorporation_date | n/a | July 13, 1994 | July 13, 1994 | MATCH |
| promoters | as at RHP | NAND KISHORE AGGARWAL, ANKUR AGGARWAL, KOMAL AGGARWAL AND ANKUR AGGARWAL KNK FAMILY TRUST |  | MISSED |
| face_value | offer | 10 | 10, 10, 10 | MATCH |
| fresh_issue_amount | offer | 3550.03 |  | MISSED |
| revenue_from_operations | FY2024 | 22299.27 | 22299.27 | MATCH |
| revenue_from_operations | FY2025 | 26905.10 | 26905.10 | MATCH |
| revenue_from_operations | FY2026 | 31519.68 | 31519.68 | MATCH |
| revenue_from_operations | Q1FY2027 | 11971.49 | 11971.49 | MATCH |
| restated_profit | FY2024 | 872.37 |  | MISSED |
| restated_profit | FY2025 | 1183.92 |  | MISSED |
| restated_profit | FY2026 | 1449.14 |  | MISSED |
| restated_profit | Q1FY2027 | 1357.83 |  | MISSED |
| total_income | FY2026 | 31809.79 | 31809.79 | MATCH |
| ebitda | FY2026 | 4562.29 |  | MISSED |
| eps_diluted | FY2026 | 11.06 |  | MISSED |
| ronw_reported | FY2026 | 7.14 |  | MISSED |
| operating_cash_flow | FY2026 | 2564.15 |  | MISSED |
| operating_cash_flow | Q1FY2027 | 434.68 |  | MISSED |

Documents:

- CRYSTAL-RHP: 729 pages, 25 cited records, 0 rejected by the citation check

## Blind protocol

Gold set (`bench/gold_set_crystal_blind_v1.json`) frozen at 2026-12-14T09:26:15+00:00 UTC before the first run. Code frozen at commit c0dfa28; `verideal/` fingerprint e9c02e37 identical before and after the run. No rule was changed.

Wrong values accepted: 0. Every miss surfaced as a missing field.

## Diagnosis of misses

- Promoters (1): heading 'PROMOTERS OF OUR COMPANY: ...' is not one of the two promoter forms the rules read.
- Fresh issue (1): 'FRESH ISSUE OF [●] EQUITY SHARES ... BY OUR COMPANY AGGREGATING UP TO Rs 3,550.03 MILLION'; the rule expects 'of up to' and no 'by our Company'.
- Restated profit (4): row label 'Profit for the period/ year' has no '(loss)'; the label patterns require it or 'Restated'.
- EBITDA, RoNW, diluted EPS (3): footnote markers such as '(5)' and '^(2)' sit between the label and the values; RoNW label reads '(RoNW) (in %)'.
- Operating cash flow (2): the cash-flow statement continues onto a page without a 'restated' or 'cash flows' title, so the restated-pages-only safety rule rejected it.
