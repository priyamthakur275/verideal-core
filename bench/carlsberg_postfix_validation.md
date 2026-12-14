# Carlsberg India Limited — Stage B3 Post-Fix Validation (7th IPO)

- **Issuer**: Carlsberg India Limited (`U15111DL2006PLC148579`)
- **Sector**: Consumer Beverages (FMCG) · offer for sale only
- **Gold set**: `AU-CARLSBERG-BLIND7-20-v1` (SHA-256 `35964a841a57a1a3748366baa1a66e7e06f6f4e3315ad2160c92e0b75f9a7fae`)
- **Post-fix `verideal/*.py` MD5**: `bd339efa30e2555f9cc03a4a0b53dc85`
- **Historical true blind record (preserved untouched)**: `10/20` (50.0%, 6 wrong values) on frozen commit `9df5cc7` ([`bench/blind_ipo7_validation.md`](bench/blind_ipo7_validation.md))

| Measure | Result |
|---|---|
| Gold fields matched (value + unit + verbatim quote on cited page) | 20/20 (100.0%) |
| Cited page agrees with gold page | 95.0% |
| Workbook formulas recalculated in LibreOffice | 68 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 26/26 (100.0%) |
| Ratios computed (rest correctly UNAVAILABLE, e.g. no offer price in an RHP) | 9/26 |
| Cited records extracted (full 66-record audit) | 66 (0 rejected by citation check) |
| Wrong values accepted | 0 |
| Runtime (cold ingest, extract, compute, outputs) | 56.94 s (54.98 s ingest/compute, 1.96 s outputs) |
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
| issuer_name | n/a | Carlsberg India Limited | Carlsberg India Limited | MATCH |
| cin | n/a | U15111DL2006PLC148579 | U15111DL2006PLC148579 | MATCH |
| incorporation_date | n/a | May 3, 2006 | May 3, 2006 | MATCH |
| promoters | as at RHP | CARLSBERG A/S AND SOUTH ASIAN BREWERIES PTE. LTD | CARLSBERG A/S AND SOUTH ASIAN BREWERIES PTE. LTD | MATCH |
| face_value | offer | 1 | 1, 1, 1 | MATCH |
| fresh_issue_amount | offer | 0 | 0 | MATCH |
| revenue_from_operations | FY2024 | 79424.91 | 79424.91, 79424.91 | MATCH |
| revenue_from_operations | FY2025 | 89064.95 | 89064.95, 89064.95 | MATCH |
| revenue_from_operations | FY2026 | 87087.90 | 87087.90, 87087.90 | MATCH |
| revenue_from_operations | H1FY2027 | 54964.62 | 54964.62 | MATCH |
| restated_profit | FY2024 | 3210.25 | 3210.25 | MATCH |
| restated_profit | FY2025 | 4379.43 | 4379.43 | MATCH |
| restated_profit | FY2026 | 5345.07 | 5345.07 | MATCH |
| restated_profit | H1FY2027 | 3063.87 | 3063.87 | MATCH |
| total_income | FY2026 | 88149.60 | 88149.60 | MATCH |
| ebitda | FY2026 | 8132.46 | 8132.46 | MATCH |
| eps_diluted | FY2026 | 6.75 | 6.75 | MATCH |
| ronw_reported | FY2026 | 24.87 | 24.87 | MATCH |
| operating_cash_flow | FY2026 | 3011.53 | 3011.53 | MATCH |
| operating_cash_flow | H1FY2027 | 6215.28 | 6215.28 | MATCH |

## Stage B1 Valuation & Cash Flow Verification

- **Cash and cash equivalents extracted (p.95, singular `STATEMENT OF CASH FLOW`)**: H1FY2027=103.89 INR_mn, H1FY2026=102.31 INR_mn, FY2026=1011.16 INR_mn, FY2025=706.32 INR_mn, FY2024=1523.63 INR_mn
- **Valuation price basis**: `unavailable` (`No verified price band upper end or issue price resolved.`)
- **Enterprise Value / EV/EBITDA**: cleanly `MISSING_INPUT` (never assumes Debt=0; requires `valuation_price@offer, post_issue_shares@post-issue, total_borrowings@FY2026`).

## 4 Generic SEBI / Ind-AS Fixes Applied (Zero Issuer Names)

1. Legacy `SequenceExtractor` Note/JV/Reclassification guard + generalized interim-stub detection (`September 30` / `H1` / `6M` / `9M`) + `ICDRStandardExtractor` precedence over `unit=UNKNOWN`.
2. Ind-AS profit formula variants with `+` and `=` (e.g. `(VII + VIII = IX)`) and parent-header `(in ₹)` above `- Diluted` EPS rows.
3. Singular `STATEMENT OF CASH FLOW` `stmt_ctx` carry-over across split pages (`p.94 -> p.95`).
4. Pure-OFS disclosure detection without requiring `entirely`/`only` and supporting `Promoter Selling Shareholder` across paragraph breaks.
