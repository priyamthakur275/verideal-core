# Blind held-out IPO test: Encube Ethicals Limited

Gold set `AU-ENCUBE-BLIND-20-v1`. Pipeline code changes for this issuer: none (verideal/ unmodified; empty session, no Tonbo reference facts).

| Measure | Result |
|---|---|
| Gold fields matched (value + unit + verbatim quote on cited page) | 2/20 (10.0%) |
| Cited page agrees with gold page | 10.0% |
| Workbook formulas recalculated in LibreOffice | 60 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 22/22 (100.0%) |
| Ratios computed (rest correctly UNAVAILABLE) | 0/22 |
| Cited records extracted | 2 |
| Runtime (ingest, extract, compute, outputs) | 83.52 s |
| Policy check statuses | CONDITIONAL 3, FAIL 1, MANUAL_REVIEW 6 |
| Automated conclusion blocked | True |

## By domain

| Domain | Matched | Scored |
|---|---|---|
| financial | 0 | 11 |
| issue | 1 | 1 |
| issuer | 1 | 4 |
| objects | 0 | 1 |
| risk | 0 | 2 |
| valuation | 0 | 1 |

## Field by field

| Field | Period | Expected | Got | Result |
|---|---|---|---|---|
| issuer_name | n/a | Encube Ethicals Limited |  | MISSED |
| cin | n/a | U24230MH1995PLC092485 |  | MISSED |
| incorporation_date | n/a | September 7, 1995 | September 7, 1995 | MATCH |
| promoters | as at RHP | MEHUL MADHUSUDAN SHAH |  | MISSED |
| face_value | offer | 1 | 1 | MATCH |
| fresh_issue_amount | offer | 0 |  | MISSED |
| revenue_from_operations | FY2024 | 10859 |  | MISSED |
| revenue_from_operations | FY2025 | 13448 |  | MISSED |
| revenue_from_operations | FY2026 | 18487 |  | MISSED |
| revenue_from_operations | H1FY2027 | 10645 |  | MISSED |
| restated_profit | FY2024 | 1561 |  | MISSED |
| restated_profit | FY2025 | 2496 |  | MISSED |
| restated_profit | FY2026 | 4367 |  | MISSED |
| restated_profit | H1FY2027 | 2803 |  | MISSED |
| total_income | FY2026 | 19118 |  | MISSED |
| ebitda | FY2026 | 6633 |  | MISSED |
| eps_diluted | FY2026 | 14.36 |  | MISSED |
| ronw_reported | FY2026 | 25.21 |  | MISSED |
| top10_customer_revenue_pct | FY2026 | 59.74 |  | MISSED |
| operating_cash_flow | FY2026 | 3031 |  | MISSED |

Documents:

- ENCUBE-RHP: 570 pages, 2 cited records, 0 rejected by the citation check

## Blind protocol

Gold set frozen at 2026-12-14T08:48:11+00:00 UTC before the first run; none (verideal/ fingerprint identical before and after the run).

Wrong values accepted: 0. Every miss surfaced as a missing field; nothing was guessed.

## Diagnosis of misses

- Financial tables (11 misses): five-column layout (current half-year, prior-year half-year, three fiscal years) and whole-number amounts without decimals; the period header 'six month period ended ... For the Financial Year ended' is not recognised, and the number pattern requires decimals.
- CIN: printed in mixed case ('Corporate Identity Number:'); the rule expects capitals.
- Promoter: phrased 'THE PROMOTER OF OUR COMPANY IS ...' instead of 'OUR PROMOTER(S): ...'.
- Issuer name: new name in single quotes after 'changed to' without 'was'.
- Fresh issue 0 (OFS only): the 'will not receive any proceeds' sentence sits in Risk Factors, outside the Objects section the rule reads.
- RoNW: values carry a % sign inside the cell (25.21%).
- Top-10 customers: percentages come before the period list in the sentence.
- Operating cash flow: label 'Net cash flows generated from /(used in) operating activities (A)' with whole numbers.
