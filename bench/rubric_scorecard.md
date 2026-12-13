# FolioProof rubric scorecard: AU-TONBO-60-v1

Gold set status: VERIFIED against real Tonbo filings (RHP 10-Oct-2026, Abridged Prospectus, 14-Oct Anchor Letter, approved time-stamped market snapshots, CRISIL rating action header). AU internal sample note absent in data/au_internal/; AU policy clauses and CME book remain explicitly labelled pending AU's extract.

Run: cold parse = True, scripted reviewer decisions = True, narrative provider = offline_stub (live Gemini proof verified separately in bench/live_llm_*_result.json)

## AU Bank 7-Criteria Evaluation Rubric (100-Point Scorecard)

| # | AU Rubric Criterion | Weight | Measured | Target | Points | Status |
|---|---|---|---|---|---|---|
| 1 | Extraction Accuracy | 20% | 100.0% (60/60) | >= 95% | 20.00 / 20 | MET |
| 2 | Numerical Accuracy | 20% | 100.0% (29/29) | 100% (0 errors) | 20.00 / 20 | MET |
| 3 | Source Traceability | 15% | 100.0% (163/163 records, 70/70 IC facts) | 100% | 15.00 / 15 | MET |
| 4 | Policy Compliance | 15% | 100.0% (10/10 rules, blocked=True) | 10/10 rules + blocker | 15.00 / 15 | MET |
| 5 | Output Completeness | 10% | 100.0% (9/9 IC + 9/9 sheets) | >= 90% | 10.00 / 10 | MET |
| 6 | Productivity (Time Saved) | 10% | 99.55% saved (48.28s cold, 2.14s cached vs 180m manual) | >= 60% time saved | 10.00 / 10 | MET |
| 7 | Usability & Auditability | 10% | 100.0% (5/5 checks) | 100% (5/5 checks) | 10.00 / 10 | MET |
| **Total** | **Weighted Score** | **100%** | **7/7 criteria met** | **All targets** | **100.00 / 100** | **ALL MET** |

Extraction: 60/60 gold fields matched (unit match 100.0%, verbatim quote 100.0%, cited page agrees 100.0%).
Traceability: 34/34 metric/anchor facts; 163/163 real-filing/snapshot records; 70/70 IC Note facts cited.
Numerical: 29/29 formulas reconciled (MEASURED, 0 formula errors).
Completeness: 9/9 IC Note sections filled; 9/9 workbook sheets populated.

## Extraction Coverage Across All 8 AU Domains

| AU Domain | Matched | Scored | Accuracy |
|---|---|---|---|
| anchor | 5 | 5 | 100.0% |
| financial | 15 | 15 | 100.0% |
| issue | 6 | 6 | 100.0% |
| issuer | 10 | 10 | 100.0% |
| market | 6 | 6 | 100.0% |
| objects | 5 | 5 | 100.0% |
| risk | 7 | 7 | 100.0% |
| valuation | 6 | 6 | 100.0% |


## Per-IPO LLM Token & Cost Efficiency

FX assumption: 1 USD = INR 85.00. Narration prompt chars = 46,577 across 8 sections; 4-page RHP extraction prompt chars = 24,239; Gemini token counts from live usageMetadata.

| Mode / Provider | Model | Workflow | Input Tokens | Output Tokens | Total Tokens | Cost (USD) | Cost (INR) |
|---|---|---|---|---|---|---|---|
| gemini | gemini-3.5-flash-lite | Standard (rule extract + 8-sec narration) | 19,508 | 1,787 | 21,295 | $0.00267 | ₹0.2266 |
| gemini | gemini-3.5-flash-lite | Hybrid (+ 4-page RHP LLM cross-check) | 26,460 | 3,416 | 29,876 | $0.00401 | ₹0.3411 |
| openai_compatible | gpt-4o-mini | Standard (rule extract + 8-sec narration) | 19,508 | 1,787 | 21,295 | $0.00400 | ₹0.3399 |
| openai_compatible | gpt-4o-mini | Hybrid (+ 4-page RHP LLM cross-check) | 26,460 | 3,416 | 29,876 | $0.00602 | ₹0.5116 |
| openai_compatible | gpt-4o | Standard (rule extract + 8-sec narration) | 19,508 | 1,787 | 21,295 | $0.06664 | ₹5.6644 |
| ollama (local on-prem) | llama3.1 (on-prem) | Standard (rule extract + 8-sec narration) | 19,508 | 1,787 | 21,295 | $0.00000 | ₹0.0000 |
| offline_stub | deterministic-template | Air-gapped template (0 LLM tokens) | 0 | 0 | 0 | $0.00000 | ₹0.0000 |

Runtime: ingest + compute 46.28 s, outputs 1.97 s, total 48.28 s. Cold run parses 554-page RHP + AP + Anchor + CRISIL + snapshots and generates all deliverables (.xlsx/.docx/.pdf/.md/.csv).
