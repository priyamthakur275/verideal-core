# Crystal Crop Protection after the generic SEBI parser upgrade (development set, not blind): Crystal Crop Protection Limited

Gold set `AU-CRYSTAL-BLIND-20-v1`. Pipeline code changes for this issuer: none (verideal/ unmodified after Step 1 generic upgrade; empty session, no Tonbo reference facts).

| Measure | Result |
|---|---|
| Gold fields matched (value + unit + verbatim quote on cited page) | 20/20 (100.0%) |
| Cited page agrees with gold page | 95.0% |
| Workbook formulas recalculated in LibreOffice | 60 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 22/22 (100.0%) |
| Ratios computed (rest correctly UNAVAILABLE, e.g. no offer price in an RHP) | 8/22 |
| Cited records extracted | 48 |
| Runtime (ingest, extract, compute, outputs) | 3.77 s |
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
| issuer_name | n/a | Crystal Crop Protection Limited | Crystal Crop Protection Limited | MATCH |
| cin | n/a | U72100GJ1994PLC097033 | U72100GJ1994PLC097033 | MATCH |
| incorporation_date | n/a | July 13, 1994 | July 13, 1994 | MATCH |
| promoters | as at RHP | NAND KISHORE AGGARWAL, ANKUR AGGARWAL, KOMAL AGGARWAL AND ANKUR AGGARWAL KNK FAMILY TRUST | NAND KISHORE AGGARWAL, ANKUR AGGARWAL, KOMAL AGGARWAL AND ANKUR AGGARWAL KNK FAMILY TRUST | MATCH |
| face_value | offer | 10 | 10, 10, 10 | MATCH |
| fresh_issue_amount | offer | 3550.03 | 3550.03 | MATCH |
| revenue_from_operations | FY2024 | 22299.27 | 22299.27 | MATCH |
| revenue_from_operations | FY2025 | 26905.10 | 26905.10 | MATCH |
| revenue_from_operations | FY2026 | 31519.68 | 31519.68 | MATCH |
| revenue_from_operations | Q1FY2027 | 11971.49 | 11971.49 | MATCH |
| restated_profit | FY2024 | 872.37 | 872.37 | MATCH |
| restated_profit | FY2025 | 1183.92 | 1183.92 | MATCH |
| restated_profit | FY2026 | 1449.14 | 1449.14 | MATCH |
| restated_profit | Q1FY2027 | 1357.83 | 1357.83 | MATCH |
| total_income | FY2026 | 31809.79 | 31809.79 | MATCH |
| ebitda | FY2026 | 4562.29 | 4562.29 | MATCH |
| eps_diluted | FY2026 | 11.06 | 11.06 | MATCH |
| ronw_reported | FY2026 | 7.14 | 7.14 | MATCH |
| operating_cash_flow | FY2026 | 2564.15 | 2564.15 | MATCH |
| operating_cash_flow | Q1FY2027 | 434.68 | 434.68 | MATCH |

Documents:

- CRYSTAL-RHP: 729 pages, 48 cited records, 0 rejected by the citation check

The blind result on this RHP, before any rule was written for it, stays recorded in `bench/blind_ipo4_validation.md` (9/20, 0 wrong values). This run reflects the generic SEBI ICDR fixes derived from those misses, so it is a development score.
