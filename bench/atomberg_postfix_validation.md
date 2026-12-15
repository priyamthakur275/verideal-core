# Atomberg Technologies Limited — Post-Fix Validation (8th IPO)

- **Issuer**: Atomberg Technologies Limited (`U72900MH2012PLC229788`)
- **Sector**: Consumer Appliances · fresh issue + OFS
- **Gold set**: `AU-ATOMBERG-BLIND8-20-v1` (SHA-256 `b9005eb8527fab4a80672c407712c793bd040b8959211e84da03b6644af8c7d5`)
- **Post-fix `verideal/*.py` MD5**: `d8b91864de36ff7468756460d06cbdf5`
- **Historical true blind record (preserved untouched)**: `18/20` (90.0%, 0 wrong values) on frozen commit `2bc4461` ([`bench/blind_ipo8_validation.md`](file:///Users/priyam/.gemini/antigravity/scratch/verideal-core/bench/blind_ipo8_validation.md))

| Measure | Result |
|---|---|
| Gold fields matched (value + unit + verbatim quote on cited page) | 20/20 (100.0%) |
| Cited page agrees with gold page | 55.0% |
| Workbook formulas recalculated in LibreOffice | 68 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 26/26 (100.0%) |
| Ratios computed (rest correctly UNAVAILABLE, e.g. no offer price in an RHP) | 9/26 |
| Cited records extracted (full 66-record audit) | 66 (0 rejected by citation check) |
| Wrong values accepted | 0 |
| Runtime (ingest, extract, compute, outputs) | 4.29 s |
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
| valuation | 1 | 1 |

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
| eps_diluted | FY2026 | -3.09 | -3.09 | MATCH |
| ronw_reported | FY2026 | -67.05 | -67.05 | MATCH |
| operating_cash_flow | FY2026 | -2483.60 | -2483.60 | MATCH |
| operating_cash_flow | H1FY2027 | -165.44 | -165.44 | MATCH |

## Generic Fixes Applied (Zero Issuer Names)

1. General bracketed-negative parsing in `verideal/extraction.py` and `verideal/icdr_extractor.py`: handles `(x)`, `(x%)`, `(x)%`, `( x )`, `₹(x)`, `(₹x)`, and en/em/minus dashes, while rejecting footnote markers, list numbering, and bracketed years.
2. Ind AS 33 consolidated EPS label variants (`Diluted profit/(loss) per equity share attributable to owners of the Holding Company / Parent` with `[In ₹]` or `(in ₹)`).
