# SME IPO smoke validation: Apar Advertisers Limited (BSE SME)

Real publicly filed Indian SME IPO RHP (`SME_Smoke_RHP.pdf`, 338 pages, SHA-256 `9692552834d64ab6...`) run against the frozen `0d2eaae` pipeline (`verideal/*.py` MD5 `79d26e2da7f00493ca471663bea50c99`, unmodified) in `template="sme"` mode.

| Measure | Result |
|---|---|
| Template mode | `SME` — SME IPO (NSE Emerge / BSE SME) |
| RHP pages / OCR pages | 338 pages / 6 OCR pages |
| Cited records extracted | 30 (30/30 verbatim verified on cited page; 0 rejected) |
| Wrong values accepted (audited) | 0 |
| Workbook formulas recalculated (LibreOffice) | 68 formulas, 0 errors |
| Python Decimal vs Excel reconciliation | 26/26 (100.0%) |
| Deliverables generated | 5/5 verified (.xlsx, .docx, .pdf, .md, .csv) |
| Market-making IC Note section + critical field check | Section present: True · `market_maker` flagged: True (CRITICAL) |
| SME eligibility policy rule | `PENDING` (`conclusion_blocked=True`) — SME eligibility under AU's Investment Policy is not stated in the Theme 2 brief: PENDING confirmation from the policy extract. |
| Audit hash chain valid | True |
| Total runtime (ingest, extract, Excel/DOCX/PDF build) | 2.33 s |

## Deliverables verified

| Deliverable | File | Size (bytes) | Signature | Status |
|---|---|---|---|---|
| ipo_working | `FolioProof_IPO_Working_v1.xlsx` | 26793 | `504b0304` | OK |
| ic_note | `FolioProof_IC_Note_Draft_v1.docx` | 41042 | `504b0304` | OK |
| ic_note_pdf | `FolioProof_IC_Note_Draft_v1.pdf` | 243205 | `%PDF-` | OK |
| exception_report | `FolioProof_Exception_Report_v1.md` | 16454 | `# FolioProof Exception Report` | OK |
| audit_trail | `FolioProof_Audit_Trail_v1.csv` | 1230 | `version,timestamp,user_or_system_action,actor,role,source_fi` | OK |

## Audited extracted records (all verified verbatim on cited RHP page)

| Field | Period | Value | Unit | Page |
|---|---|---|---|---|
| revenue_from_operations | Q1FY2027 | 1720.07 | UNKNOWN | p.100 |
| revenue_from_operations | FY2026 | 6125.06 | UNKNOWN | p.100 |
| revenue_from_operations | FY2025 | 5239.17 | UNKNOWN | p.100 |
| revenue_from_operations | FY2024 | 4253.72 | UNKNOWN | p.100 |
| net_worth | Q1FY2027 | 1868.75 | UNKNOWN | p.100 |
| net_worth | FY2026 | 1636.55 | UNKNOWN | p.100 |
| net_worth | FY2025 | 932.28 | UNKNOWN | p.100 |
| net_worth | FY2024 | 564.97 | UNKNOWN | p.100 |
| revenue_from_operations | Q1FY2027 | 1720.07 | UNKNOWN | p.125 |
| revenue_from_operations | FY2026 | 6125.06 | UNKNOWN | p.125 |
| revenue_from_operations | FY2025 | 5239.17 | UNKNOWN | p.125 |
| revenue_from_operations | FY2024 | 4253.72 | UNKNOWN | p.125 |
| total_income | Q1FY2027 | 1729.05 | UNKNOWN | p.125 |
| total_income | FY2026 | 6155.89 | UNKNOWN | p.125 |
| total_income | FY2025 | 5265.62 | UNKNOWN | p.125 |
| total_income | FY2024 | 4265.69 | UNKNOWN | p.125 |
| net_worth | Q1FY2027 | 1868.75 | UNKNOWN | p.227 |
| net_worth | FY2026 | 1636.55 | UNKNOWN | p.227 |
| net_worth | FY2025 | 932.28 | UNKNOWN | p.227 |
| net_worth | FY2024 | 564.97 | UNKNOWN | p.227 |
| net_worth | FY2026 | 1642.29 | UNKNOWN | p.248 |
| net_worth | FY2025 | 932.28 | UNKNOWN | p.248 |
| net_worth | FY2024 | 564.97 | UNKNOWN | p.248 |
| incorporation_date | n/a | April 10, 2026 | date | p.243 — CORPORATE PROFILE |
| price_band_lower_inr | offer | 71.00 | INR | p.1 — PRICE BAND |
| price_band_upper_inr | offer | 75.00 | INR | p.1 — PRICE BAND |
| promoters | as at RHP | MR. VINOD BASANT PANDEY, MR. AMIT CHANDRAKANT SHETH AND MR. TEJEN BHARAT BOTADRA | text | p.2 — COVER PAGE |
| issuer_name | n/a | Apar Advertisers Limited | text | p.2 — CORPORATE PROFILE |
| cin | n/a | U74300MH2020PLC339725 | cin | p.243 — COVER PAGE |
| lot_size | offer | 1600 | shares | p.9 |
