# Encube Ethicals after the table-parser upgrade (development set, not blind): Encube Ethicals Limited

Gold set `AU-ENCUBE-BLIND-20-v1`. Pipeline code changes for this issuer: none (verideal/ unmodified; empty session, no Tonbo reference facts).

| Measure | Result |
|---|---|
| Gold fields matched (value + unit + verbatim quote on cited page) | 20/20 (100.0%) |
| Cited page agrees with gold page | 90.0% |
| Workbook formulas recalculated in LibreOffice | 60 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 22/22 (100.0%) |
| Ratios computed (rest correctly UNAVAILABLE, e.g. no offer price in an RHP) | 7/22 |
| Cited records extracted | 46 |
| Runtime (ingest, extract, compute, outputs) | 81.53 s |
| Policy check statuses | CONDITIONAL 4, FAIL 1, MANUAL_REVIEW 5 |
| Automated conclusion blocked | True |

## By domain

| Domain | Matched | Scored |
|---|---|---|
| financial | 11 | 11 |
| issue | 1 | 1 |
| issuer | 4 | 4 |
| objects | 1 | 1 |
| risk | 2 | 2 |
| valuation | 1 | 1 |

## Field by field

| Field | Period | Expected | Got | Result |
|---|---|---|---|---|
| issuer_name | n/a | Encube Ethicals Limited | Encube Ethicals Limited | MATCH |
| cin | n/a | U24230MH1995PLC092485 | U24230MH1995PLC092485 | MATCH |
| incorporation_date | n/a | September 7, 1995 | September 7, 1995 | MATCH |
| promoters | as at RHP | MEHUL MADHUSUDAN SHAH | MEHUL MADHUSUDAN SHAH | MATCH |
| face_value | offer | 1 | 1 | MATCH |
| fresh_issue_amount | offer | 0 | 0 | MATCH |
| revenue_from_operations | FY2024 | 10859 | 10859 | MATCH |
| revenue_from_operations | FY2025 | 13448 | 13448 | MATCH |
| revenue_from_operations | FY2026 | 18487 | 18487 | MATCH |
| revenue_from_operations | H1FY2027 | 10645 | 10645 | MATCH |
| restated_profit | FY2024 | 1561 | 1561 | MATCH |
| restated_profit | FY2025 | 2496 | 2496 | MATCH |
| restated_profit | FY2026 | 4367 | 4367 | MATCH |
| restated_profit | H1FY2027 | 2803 | 2803 | MATCH |
| total_income | FY2026 | 19118 | 19118 | MATCH |
| ebitda | FY2026 | 6633 | 6633 | MATCH |
| eps_diluted | FY2026 | 14.36 | 14.36 | MATCH |
| ronw_reported | FY2026 | 25.21 | 25.21 | MATCH |
| top10_customer_revenue_pct | FY2026 | 59.74 | 59.74 | MATCH |
| operating_cash_flow | FY2026 | 3031 | 3031 | MATCH |

Documents:

- ENCUBE-RHP: 570 pages, 46 cited records, 0 rejected by the citation check

The blind result on this RHP, before any rule was written for it, stays recorded in `bench/blind_ipo_validation.md` (2/20). This run used Encube's misses to build the multi-column parser, so it is a development score.
