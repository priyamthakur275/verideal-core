# True blind held-out IPO test (9th IPO): Anjali LabTech Limited

- **Issuer**: Anjali LabTech Limited (`U32112GJ2021PLC122609`)
- **Sector**: Lab-Grown Diamonds & Jewellery · fresh issue + OFS
- **Selection rule**: Most recent Mainboard `RHP` on SEBI's *Red Herring Documents filed with ROC* list not in `{Tonbo, TMC, Encube, Crystal, Travelstack, Apar, Carlsberg, Atomberg}` (selected `Dec 15, 2026`, `0` skipped)
- **RHP date / pages**: December 14, 2026 (`2026-12-14`), 574 pages
- **RHP SHA-256**: `ee68244d3cdd5cfe108c904c1ad2211e312da9c1148de00a4ff35f28697a58ac`
- **Gold set**: `AU-ANJALI-BLIND9-20-v1` ([`bench/gold_set_blind9_v1.json`](file:///Users/priyam/.gemini/antigravity/scratch/verideal-core/bench/gold_set_blind9_v1.json))
- **Gold set SHA-256**: `8a4389ec4a64e8e980229a6c5a6528202b61bbad85c560863b3102f803bda03b`
- **Frozen code commit / MD5**: `baebd83` (`cat verideal/*.py | md5` = `579212f0d719da8f87f277e09e9fcca0`, unchanged before, during, and after the run)
- **Pipeline code changes for this issuer**: none (`verideal/` and `scripts/eval_second_ipo.py` unmodified; empty session, no Tonbo reference facts)

| Measure | Result |
|---|---|
| Gold fields matched (value + unit + verbatim quote on cited page) | 20/20 (100.0%) |
| Cited page agrees with gold page | 55.0% |
| Workbook formulas recalculated in LibreOffice | 68 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 26/26 (100.0%) |
| Ratios computed (rest correctly UNAVAILABLE, e.g. no offer price in an RHP) | 12/26 |
| Cited records extracted | 69 |
| Wrong values accepted (full 69-record audit) | 0 |
| Runtime (ingest, extract, compute, outputs) | 51.17 s (49.83 s ingest/compute, 1.34 s outputs) |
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
| issuer_name | n/a | Anjali LabTech Limited | Anjali LabTech Limited | MATCH |
| cin | n/a | U32112GJ2021PLC122609 | U32112GJ2021PLC122609 | MATCH |
| incorporation_date | n/a | May 15, 2021 | May 15, 2021 | MATCH |
| promoters | as at RHP | RAJNIKANT M RADADIYA AND SANDIPKUMAR MADHUBHAI RADADIYA | RAJNIKANT M RADADIYA AND SANDIPKUMAR MADHUBHAI RADADIYA | MATCH |
| face_value | offer | 5 | 5 | MATCH |
| fresh_issue_amount | offer | 9250.00 | 9250.00 | MATCH |
| revenue_from_operations | FY2024 | 2231.87 | 2231.87, 2231.87, 2231.87 | MATCH |
| revenue_from_operations | FY2025 | 4725.00 | 4725.00, 4725.00, 4725.00 | MATCH |
| revenue_from_operations | FY2026 | 6155.13 | 6155.13, 6155.13, 6155.13 | MATCH |
| revenue_from_operations | Q1FY2027 | 2390.60 | 2390.60 | MATCH |
| restated_profit | FY2024 | 900.61 | 900.61 | MATCH |
| restated_profit | FY2025 | 1467.88 | 1467.88 | MATCH |
| restated_profit | FY2026 | 2009.23 | 2009.23 | MATCH |
| restated_profit | Q1FY2027 | 775.84 | 775.84 | MATCH |
| total_income | FY2026 | 6243.88 | 6243.88 | MATCH |
| ebitda | FY2026 | 2642.15 | 2642.15 | MATCH |
| eps_diluted | FY2026 | 13.40 | 13.40 | MATCH |
| ronw_reported | FY2026 | 48.01 | 48.01 | MATCH |
| operating_cash_flow | FY2026 | 3069.53 | 3069.53 | MATCH |
| operating_cash_flow | Q1FY2027 | 597.97 | 597.97 | MATCH |

Documents:

- BLIND9-RHP: 574 pages, 69 cited records, 0 rejected by the citation check

## Blind protocol

Gold set (`bench/gold_set_blind9_v1.json`, SHA-256 `8a4389ec4a64e8e980229a6c5a6528202b61bbad85c560863b3102f803bda03b`) frozen at `2026-12-15T12:17:45+00:00` UTC (`12:17:55 UTC` file mtime) before the first run (`generated_at` `2026-12-15T12:18:54+00:00`). Code frozen at commit `baebd83`; `verideal/` MD5 fingerprint `579212f0d719da8f87f277e09e9fcca0` identical before, during, and after the run. No rule was changed. See [`bench/blind_ipo9_protocol_note.md`](blind_ipo9_protocol_note.md) for the correction to `selection_rule.checked_at_utc`.

**Wrong values accepted: 0** across all 69 extracted records audited against `~/Desktop/Blind_IPO9_RHP.pdf`.
