# True blind held-out IPO test (7th IPO): Carlsberg India Limited

- **Issuer**: Carlsberg India Limited (`U15111DL2006PLC148579`)
- **Sector**: Consumer Beverages (FMCG) · offer for sale only
- **RHP date / pages**: December 12, 2026 (`2026-12-12`), 535 pages
- **Gold set**: `AU-CARLSBERG-BLIND7-20-v1` ([`bench/gold_set_blind7_v1.json`](file:///Users/priyam/.gemini/antigravity/scratch/verideal-core/bench/gold_set_blind7_v1.json))
- **Gold set SHA-256**: `35964a841a57a1a3748366baa1a66e7e06f6f4e3315ad2160c92e0b75f9a7fae`
- **Frozen code commit / MD5**: `9df5cc7` (`cat verideal/*.py | md5` = `d5f1da475453a0b5d3714c4f887987be`, unchanged before, during, and after the run)
- **Pipeline code changes for this issuer**: none (`verideal/` and `scripts/eval_second_ipo.py` unmodified; empty session, no Tonbo reference facts)

| Measure | Result |
|---|---|
| Gold fields matched (value + unit + verbatim quote on cited page) | 10/20 (50.0%) |
| Cited page agrees with gold page | 45.0% |
| Workbook formulas recalculated in LibreOffice | 68 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 26/26 (100.0%) |
| Ratios computed (rest correctly UNAVAILABLE, e.g. no offer price in an RHP) | 0/26 |
| Cited records extracted | 49 |
| Wrong values accepted (full 49-record audit) | 6 |
| Runtime (ingest, extract, compute, outputs) | 57.92 s (55.64 s ingest/compute, 2.28 s outputs) |
| Policy check statuses | CONDITIONAL 3, FAIL 1, MANUAL_REVIEW 6 |
| Automated conclusion blocked | True |

## By domain

| Domain | Matched | Scored |
|---|---|---|
| financial | 2 | 11 |
| issue | 1 | 1 |
| issuer | 4 | 4 |
| objects | 0 | 1 |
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
| fresh_issue_amount | offer | 0 |  | MISSED |
| revenue_from_operations | FY2024 | 79424.91 | -323.58, 79424.91 | WRONG_UNIT |
| revenue_from_operations | FY2025 | 89064.95 | 89388.53, 89064.95 | WRONG_UNIT |
| revenue_from_operations | FY2026 | 87087.90 | 89064.95, 87087.90 | WRONG_UNIT |
| revenue_from_operations | H1FY2027 | 54964.62 | 54964.62 | MATCH |
| restated_profit | FY2024 | 3210.25 |  | MISSED |
| restated_profit | FY2025 | 4379.43 |  | MISSED |
| restated_profit | FY2026 | 5345.07 |  | MISSED |
| restated_profit | H1FY2027 | 3063.87 |  | MISSED |
| total_income | FY2026 | 88149.60 | 598.02 | WRONG_VALUE |
| ebitda | FY2026 | 8132.46 | 8132.46 | MATCH |
| eps_diluted | FY2026 | 6.75 |  | MISSED |
| ronw_reported | FY2026 | 24.87 | 24.87 | MATCH |
| operating_cash_flow | FY2026 | 3011.53 | 3011.53 | MATCH |
| operating_cash_flow | H1FY2027 | 6215.28 | 6215.28 | MATCH |

Documents:

- BLIND7-RHP: 535 pages, 49 cited records, 0 rejected by the citation check (OCR pages: `[4, 207]`)

## Blind protocol

Gold set (`bench/gold_set_blind7_v1.json`, SHA-256 `35964a841a57a1a3748366baa1a66e7e06f6f4e3315ad2160c92e0b75f9a7fae`) frozen at `2026-12-14T17:35:06+00:00` UTC before the first run (`generated_at` `2026-12-14T17:36:11+00:00`). Code frozen at commit `9df5cc7`; `verideal/` MD5 fingerprint `d5f1da475453a0b5d3714c4f887987be` identical before, during, and after the run. No rule was changed.

**Wrong values accepted: 6** (all 49 extracted records audited against their cited pages):

1. `total_income | FY2026 = 598.02 (UNKNOWN)` on `p.355`: Note 48 Joint Venture (`NCC Crowns Private Limited`) H1FY2027 total income mis-mapped to consolidated FY2026 by legacy `SequenceExtractor`.
2. `total_income | FY2025 = 505.99 (UNKNOWN)` on `p.355`: Note 48 JV H1FY2026 total income mis-mapped to consolidated FY2025 by `SequenceExtractor`.
3. `total_income | FY2024 = 988.05 (UNKNOWN)` on `p.355`: Note 48 JV FY2026 total income mis-mapped to consolidated FY2024 by `SequenceExtractor`.
4. `revenue_from_operations | FY2026 = 89064.95 (UNKNOWN)` on `p.361`: Note 54 reclassification table FY2025 Revised amount mis-mapped to FY2026 by `SequenceExtractor` (true FY2026 is `87087.90`).
5. `revenue_from_operations | FY2025 = 89388.53 (UNKNOWN)` on `p.361`: Note 54 reclassification table FY2025 Previously reported audited amount (pre-reclassification; restated FY2025 is `89064.95`).
6. `revenue_from_operations | FY2024 = -323.58 (UNKNOWN)` on `p.361`: Note 54 reclassification table FY2025 Change in amount (`-323.58`) mis-mapped to FY2024 by `SequenceExtractor` (true FY2024 is `79424.91`).

*(Additionally, 3 fallback table records on `p.383` for `revenue_from_operations` FY2026/FY2025/FY2024 had correct values `87087.90`, `89064.95`, `79424.91` from the Risk Factor excise-duty table, but `unit = UNKNOWN` because parenthesized `(₹ million)` did not match `_UNIT_MN`.)*

## Stage B1 Valuation & Price Band Check

- **Automated conclusion blocked**: `True`
- **Valuation price basis**: `unavailable` (`No verified price band upper end or issue price resolved.` — as expected for a pre-price-band SEBI RHP where Price Band and Offer Price are `[●]`).
- **`price_band` records extracted**: `0` (`price_band_lower_inr` / `price_band_upper_inr` / `issue_price` absent from RHP).
- **`cash_and_cash_equivalents` records extracted**: `0` (see diagnosis below: `p.94` singular heading `STATEMENT OF CASH FLOW` prevented `stmt_ctx` carry-over to `p.95`).
- **Stage B1 valuation multiples**:
  - `price_to_sales_x`: `None` (`MISSING_INPUT` — `valuation_price@offer, post_issue_shares@post-issue, revenue_from_operations@FY2026`)
  - `enterprise_value_inr_mn`: `None` (`MISSING_INPUT` — `valuation_price@offer, post_issue_shares@post-issue, total_borrowings@FY2026, cash_and_cash_equivalents@FY2026 — Debt and Cash are never assumed zero; left uncomputed until verified inputs are present.`)
  - `ev_to_ebitda_x`: `None` (`MISSING_INPUT` — same verified-input guard)
  - `issue_size_at_valuation_price`: `None` (`MISSING_INPUT` — `valuation_price@offer`)
- **Computed ratios**: `0/26` (remaining ratios `UNAVAILABLE` / `UNRESOLVED_CONFLICT` due to the p.361 vs p.383 `revenue_from_operations` conflict and the missed `restated_profit` / `eps_diluted` rows).

## Diagnosis of misses and wrong values (Stage B3 action items)

1. **`SequenceExtractor` precedence & non-statement table pollution (6 wrong values + 4 gold failures)**: `SequenceExtractor` (`verideal/extraction.py:148-189`) runs before `ICDRStandardExtractor` and populates `covered = {(field, period)}`. On `p.355` (Note 48 JV `NCC Crowns`) and `p.361` (Note 54 reclassification), `SequenceExtractor` ignored `September 30` interim columns, matched `March 31` / fiscal-year tokens on annexure note tables, emitted 6 wrong records with `unit=UNKNOWN`, and blocked `ICDRStandardExtractor` from saving the true `p.93` consolidated `revenue_from_operations` and `total_income` figures.
2. **`restated_profit` (4 misses: FY2024, FY2025, FY2026, H1FY2027)**: `p.93` labels the row `Restated profit for the period/year (VII + VIII = IX)`, whereas `ICDRStandardExtractor` only allows `([IVX]+ - [IVX]+)` in trailing parenthetical formula labels.
3. **`eps_diluted` (1 miss: FY2026)**: `p.374` puts `(in ₹)` on the parent heading `Restated earnings per Equity Share (in ₹)` rather than on the subrow `- Diluted (2)`.
4. **`fresh_issue_amount` (1 miss: offer)**: `p.123` pure-OFS disclosure (`Our Company will not receive any proceeds from the Offer.`) omits `entirely`/`only` before `Offer for Sale` and places `Promoter Selling Shareholder` in the next paragraph.
5. **`cash_and_cash_equivalents` (Stage B1 observation)**: `p.94` uses singular `STATEMENT OF CASH FLOW` rather than `FLOWS`, so `stmt_ctx` was not carried to `p.95` where `Cash and cash equivalents at the end of the period/year` is printed.
