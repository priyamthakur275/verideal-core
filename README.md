# FolioProof by Team AuditCraft

**AU Bank DCM — IPO Note & Investment Working Automation (AUreka 2026, Theme 2)**  
Team **AuditCraft**: Priyam Thakur (`priyamthakur275@gmail.com`) and Sarim Ali (`sarimali.cs23@bmsce.ac.in`).  
*Decision support only — FolioProof never makes or executes an investment decision.*

> **Live Demo URL:** https://folioproof-7ums.onrender.com *(deployed on Render Free Tier — allow ~30–60s cold wake-up if idle)*  
> **Key Guides:** [AWS Deployment & Cost Blueprint](docs/AWS_DEPLOYMENT.md) · [Phase 4 Demo & Presentation Script](docs/PHASE4_DEMO_SCRIPT.md) · [Rubric Scorecard](bench/rubric_scorecard.md) · [Install & Demo Runbook](DEMO_RUNBOOK.md)

The Python package `verideal/`, `VERIDEAL_*` environment variables, and repository directory `verideal-core` retain their original internal names for backwards compatibility — all imports, CLI entrypoints, and all **151 tests** run cleanly out of the box.

---

## Quickstart (3 Commands, 100% Wi-Fi-Off Capable)

```bash
python3 -m venv .venv && source .venv/bin/activate && python -m pip install -r requirements.txt
python -m verideal.run_demo            # Generates all 5 deliverables in out/demo/
uvicorn verideal.app:app --port 8000   # Opens reviewer workspace at http://localhost:8000
```

**Docker One-Liner** (includes Tesseract `eng+hin`, LibreOffice Calc/Writer, pre-warmed parse cache, SQLite WAL, and `/health` probe):

```bash
docker compose up --build
```

System prerequisites for bare-metal runs: **Tesseract OCR** (`eng` + `hin` language packs) and **LibreOffice** (`soffice` for Excel formula recalculation and `.docx` → `.pdf` IC Note export). Run `python scripts/verify_setup.py` to check laptop readiness.

---


## Generalisation: seven real Indian IPOs

| IPO | Sector & Offer | Role | Gold / Verbatim | Wrong values accepted | Excel formula errors |
|---|---|---|---|---|---|
| **Tonbo Imaging** | Defence electronics · OFS | Reference case | **60/60 (100%)** | **0** | **0** (170 formulas) |
| **TMC Transformers** | Power equipment · fresh issue | Development (first contact 2/20) | **20/20 (100%)** | **0** | **0** |
| **Encube Ethicals** | Pharma · OFS | Development (blind `2/20` preserved) | **20/20 (100%)** | **0** | **0** |
| **Crystal Crop Protection** | Agrochemicals · fresh + OFS | Development (blind `9/20` preserved) | **20/20 (100%)** | **0** | **0** |
| **Travelstack Tech** | Travel tech · fresh + OFS | **True blind 5th IPO** (`0d2eaae`) | **19/20 (95%)** | **0** | **0** |
| **Apar Advertisers** | BSE SME · market-making | SME smoke test (`template="sme"`) | **28/28 verbatim** | **0** | **0** (60 formulas) |
| **Carlsberg India** | Consumer beverages (FMCG) · OFS | Development (`10/20` true blind on `9df5cc7` preserved → post-fix) | **20/20 (100%)** | **0** (blind had 6) | **0** (68 formulas) |

- **Preserved blind history & Stage B3 fixes:** All historical blind validation logs (`bench/blind_ipo_validation.*`, `bench/blind_ipo4_validation.*`, `bench/blind_ipo5_validation.*`, `bench/blind_ipo7_validation.*`) are preserved untouched. On Carlsberg India's true blind run (`9df5cc7`, `bench/blind_ipo7_validation.md`), legacy `SequenceExtractor` accepted 6 wrong values from Note 48 (JV) and Note 54 (reclassification) and scored `10/20`. Applying **4 generic SEBI / Ind-AS fixes** (zero issuer names!) — Note/JV/reclassification guard + generalized interim stubs (`September 30` / `H1` / `6M` / `9M`) + `ICDRStandardExtractor` priority over `unit=UNKNOWN`; Ind-AS `+` profit formulas `(VII + VIII = IX)` + parent-header `(in ₹)` Diluted EPS; singular `STATEMENT OF CASH FLOW` carry-over; and pure-OFS wording without `entirely`/`only` — lifted Carlsberg India (`bench/carlsberg_postfix_validation.md`) to **20/20 (100%)**, **0 wrong values** across all 66 extracted records, **68 Excel formulas / 0 errors**, and **26/26 Decimal reconciliation**.
- **Blind protocol integrity:** Travelstack Tech's gold set (`bench/gold_set_blind5_v1.json`, SHA-256 `bd5ff0fa...`) was frozen at `2026-12-14T10:09:02+00:00` UTC on frozen commit `0d2eaae` (`19/20`, 0 wrong values across 65 records); Carlsberg India's gold set (`bench/gold_set_blind7_v1.json`, SHA-256 `35964a84...`) was frozen at `2026-12-14T17:35:06+00:00` UTC on frozen commit `9df5cc7` (`10/20` true blind preserved).
- **Issuer-agnostic SEBI ICDR parser:** `verideal/icdr_extractor.py` and `verideal/extraction.py` contain zero issuer-specific terms for non-reference issuers (enforced by automated tests) and read 3–5 column statements, interim stubs, footnote markers, split statements, and SEBI price bands structurally.
- **Pre-pricing & missing-input discipline:** Most valuation multiples require the verified Offer Price or Upper Price Band (`valuation_price@offer`). On RHP-only filings (`[●]` price band), valuation ratios stay cleanly `UNAVAILABLE`, and missing `total_borrowings` or `cash_and_cash_equivalents` never default to zero (`MISSING_INPUT`).

```bash
python scripts/eval_second_ipo.py --gold bench/gold_set_blind5_v1.json --rhp ~/Desktop/Blind_IPO5_RHP.pdf
python scripts/eval_second_ipo.py --gold bench/gold_set_blind7_v1.json --rhp ~/Desktop/Blind_IPO7_RHP.pdf
python scripts/time_saved_sensitivity.py   # measured runtimes + HITL time-saved sensitivity (bench/rubric_scorecard.md)
```

## Core Architecture

```text
  [PDFs + Time-Stamped Public Snapshots + Policy / CME Book]
                              │
                              ▼
  1. LLM / Rule Extractor ──► Verbatim-Quote + PDF-Page Citation Guard + ProofGraph BBoxes
                              │
                              ▼
  2. Python Decimal Engine ─► Unrounded Arithmetic (6-Tier Hierarchy, Conflicts Block Metrics)
                              │
                              ▼
  3. JSON Policy Engine ────► 10 Rules (R1–R7 Mandatory + L1–L3 Limits) + Conclusion Blocker
                              │
                              ▼
  4. Maker != Checker UI ───► Non-Destructive Overlays + Free-Text Comments + Conflict Queue
                              │
                              ▼
  5. SHA-256 Audit Chain ───► Hash-Chained Log + 5 Reconciled Deliverables (.xlsx/.docx/.pdf/.md/.csv)
```

### Non-Negotiable Engineering Invariants
- **Zero LLM Math:** Every financial ratio, exposure utilisation, headroom, and anchor-book cross-check is computed in unrounded Python `Decimal` and reconciled against live Excel formulas.
- **Verbatim Citation & Anti-Hallucination Guards:** Every extracted candidate's quote must appear verbatim on its cited PDF page (`extraction.py`), and every AI-narrated IC Note section is checked post-generation against section-scoped cited facts (`llm_narrator.py` Number + Recommendation Guard).
- **ProofGraph Page Inspector:** Click any extracted field in the web workspace to inspect the exact PDF page vs. printed page mapping with a red bounding-box crop (`Cropped Box View` / `Full Page View`).
- **Non-Destructive Governance:** Reviewer corrections are stored as immutable overlays (`source_record` never mutated), Maker and Checker must be distinct identities (`HTTP 403` on self-approval), and any post-approval edit automatically invalidates prior sign-off.
- **Air-Gapped / Wi-Fi-Off Operation:** `VERIDEAL_LLM_PROVIDER=offline_stub` (the default) executes 100% deterministically with zero external network calls or API keys; switching to live Gemini, ChatGPT / OpenAI-compatible gateways, Anthropic, or on-prem Ollama requires only environment variables.

---

## Tasks 1–6 & Canonical Output Objects Code Map

### AU Theme 2 Tasks 1–6 Implementation
| Task | Scope | Verified Modules & Config |
|---|---|---|
| **Task 1: Document Ingestion** | 8 metadata fields, SHA-256 checksums, page-indexed PDF text (PyMuPDF), table extraction (pdfplumber), Hindi+English OCR (Tesseract), time-stamped HTML/JSON/CSV public snapshots, AU package onboarding | [`verideal/models.py`](verideal/models.py) (`DocumentRecord`, `ingest_file`), [`verideal/parsing.py`](verideal/parsing.py), [`verideal/au_ocr.py`](verideal/au_ocr.py), [`verideal/au_package.py`](verideal/au_package.py), [`verideal/market_snapshot.py`](verideal/market_snapshot.py), [`scripts/day1_onboard.py`](scripts/day1_onboard.py) |
| **Task 2: Multi-Domain Extraction & Diff** | All 8 AU domains (`issuer`, `issue`, `financial`, `valuation`, `market`, `risk`, `objects`, `anchor`), ProofGraph `bbox` coordinates, anchor-book reconciliation, CRISIL rating header parser, deterministic DRHP → RHP version diff | [`verideal/extraction.py`](verideal/extraction.py), [`verideal/anchor.py`](verideal/anchor.py), [`verideal/rating.py`](verideal/rating.py), [`verideal/diff.py`](verideal/diff.py), [`data/mandatory_fields.json`](data/mandatory_fields.json) |
| **Task 3: Source Hierarchy & Exceptions** | Strict 6-tier source hierarchy (`RHP` → `OFFICIAL_FILING` → `ANCHOR_FILING` → `INVESTMENT_POLICY` → `PUBLIC_SNAPSHOT` → `PREVIOUS_NOTE`), unresolved-conflict metric blocking, 6-category exception queue with mandatory audit rationale | [`verideal/store.py`](verideal/store.py), [`verideal/exceptions.py`](verideal/exceptions.py), [`verideal/pipeline.py`](verideal/pipeline.py) |
| **Task 4: Decimal Analytics & Policy Engine** | Unrounded Python `Decimal` metric calculations (all 4 IPO multiples: **P/E**, **P/B**, **P/S**, **EV/EBITDA** on Upper Price Band / verified Issue Price basis, never assuming Debt=0 or Cash=0), 7 mandatory AU policy rules + 3 issuer/annual/CME exposure limits, Decimal CME book loader, policy clause verifier, Mainboard/SME templates, automatic conclusion blocker | [`verideal/calc.py`](verideal/calc.py), [`verideal/policy.py`](verideal/policy.py), [`verideal/policy_updater.py`](verideal/policy_updater.py), [`verideal/cme_book.py`](verideal/cme_book.py), [`data/policy_theme2.json`](data/policy_theme2.json), [`data/templates/mainboard.json`](data/templates/mainboard.json), [`data/templates/sme.json`](data/templates/sme.json) |
| **Task 5: Deliverable Exports & AI Narration** | `.xlsx` IPO Working (9 sheets, **170 live Excel formulas**, portable LibreOffice recalculation), `.docx` + 1-click `.pdf` IC Note tagged `[EXTRACTED]` / `[COMPUTED]` / `[AI NARRATIVE]`, Markdown Exception Report, unified multi-provider guarded LLM narrator | [`verideal/xlsx_export.py`](verideal/xlsx_export.py), [`verideal/recalc.py`](verideal/recalc.py), [`verideal/ic_note.py`](verideal/ic_note.py), [`verideal/llm_narrator.py`](verideal/llm_narrator.py), [`verideal/pipeline.py`](verideal/pipeline.py) |
| **Task 6: Reviewer UI, RBAC & Audit Trail** | FastAPI + single-page reviewer workspace, ProofGraph cropped-box viewer, slash-ID (`{record_id:path}`) verify/correct routes (**100% verifiable records**: `200/200` local / `195/195` public demo, matching prior `198/198` coverage), Maker ≠ Checker sign-off, `VIEWER` confidential masking, SSO reverse-proxy headers (`VERIDEAL_ALLOW_DEMO_ROLE_SWITCH=0`), SQLite WAL / PostgreSQL persistence, tamper-evident Internal · Statutory · RBI SHA-256 audit chain | [`verideal/app.py`](verideal/app.py), [`verideal/static/index.html`](verideal/static/index.html), [`verideal/audit.py`](verideal/audit.py), [`verideal/persistence.py`](verideal/persistence.py) |

### 5 Canonical Output Objects (`verideal/models.py`)
1. `ExtractedFieldRecord` — Frozen source extraction record (`field_name`, `value`, `unit`, `period`, `source_file`, `page_or_section`, `confidence`, `validation_status`, `domain`, `source_tier`, ProofGraph `bbox`).
2. `CalculatedMetricRecord` — Unrounded `Decimal` result (`metric`, `result`, `formula`, cited `inputs`, `period`, `unit`, `exception_status`).
3. `ComplianceTestRecord` — Policy/limit verdict (`rule`, `policy_clause`, `threshold`, `actual_value`, `status`, `reviewer_note`, `system_note`, provenance flags).
4. `ICNoteSection` — Structured IC Note block (`section_name`, `[EXTRACTED]` `verified_facts`, `[COMPUTED]` `calculated_facts`, `[AI NARRATIVE]` `narrative`, `sources`, `reviewer_status`).
5. `AuditEvent` — Immutable SHA-256 hash-chained log entry (`user_or_system_action`, `timestamp`, `before_value`, `after_value`, `reason`, `version`, `actor`, `role`, `prev_hash`, `hash`).

*(Plus `ReviewerComment` for non-destructive free-text annotations attached to fields, policy rules, or IC Note sections, exported across the 5 deliverable files: `FolioProof_IPO_Working_v1.xlsx`, `FolioProof_IC_Note_Draft_v1.docx`, `FolioProof_IC_Note_Draft_v1.pdf`, `FolioProof_Exception_Report_v1.md`, and `FolioProof_Audit_Trail_v1.csv`.)*

---

## Verified Benchmark Results (`bench/rubric_scorecard.md`)

Evaluated against the 60-field verified gold set `AU-TONBO-60-v1` built from Tonbo Imaging India Limited's real public filings (10-Oct-2026 554-page RHP, Abridged Prospectus, 14-Oct-2026 Anchor Intimation Letter, approved time-stamped market snapshots, and CRISIL rating header facts).

### AU Bank 7-Criteria Evaluation Rubric (100-Point Scorecard)

| # | AU Rubric Criterion | Weight | Measured | Target | Points | Status |
|---|---|---|---|---|---|---|
| 1 | Extraction Accuracy | 20% | 100.0% (60/60) | >= 95% | 20.00 / 20 | MET |
| 2 | Numerical Accuracy | 20% | 100.0% (33/33) | 100% (0 errors) | 20.00 / 20 | MET |
| 3 | Source Traceability | 15% | 100.0% (167/167 records, 70/70 IC facts) | 100% | 15.00 / 15 | MET |
| 4 | Policy Compliance | 15% | 100.0% (10/10 rules, blocked=True) | 10/10 rules + blocker | 15.00 / 15 | MET |
| 5 | Output Completeness | 10% | 100.0% (9/9 IC + 9/9 sheets) | >= 90% | 10.00 / 10 | MET |
| 6 | Productivity (Time Saved) | 10% | 99.55% saved (48.76s cold, 4.08s cached vs 180m manual) | >= 60% time saved | 10.00 / 10 | MET |
| 7 | Usability & Auditability | 10% | 100.0% (5/5 checks) | 100% (5/5 checks) | 10.00 / 10 | MET |
| **Total** | **Weighted Score** | **100%** | **7/7 criteria met** | **All targets** | **100.00 / 100** | **ALL MET** |

- **8-Domain Extraction Coverage:** **60/60 (100.0%)** across all 8 AU domains (`anchor` 5/5, `financial` 15/15, `issue` 6/6, `issuer` 10/10, `market` 6/6, `objects` 5/5, `risk` 7/7, `valuation` 6/6).
- **Tonbo Valuation Multiples & Excel Reconciliation (`₹700.00` verified basis, 170 live Excel formulas, 33/33 MATCH, 0 errors):** **P/E `78.83x`** (`pe_at_issue_price_FY2026_diluted`), **P/B `7.25x`** (`price_to_book_at_issue_FY2026`), **P/S `11.06x`** (`price_to_sales_x`), **Enterprise Value `₹40,871.79 mn`**, **EV/EBITDA `39.07x`** (`ev_to_ebitda_x`). When only a Price Band is disclosed, FolioProof normalizes on the **Upper Price Band** and flags any lower-band Tier 2 filing; if `total_borrowings` or `cash_and_cash_equivalents` is absent, EV and EV/EBITDA stay `MISSING_INPUT` rather than assuming zero.
- **AU Treasury Webinar Alignment:** Designed directly around AU Bank's DCM / Treasury guidance — **bank-network safe** (`₹0` cloud egress offline / local Ollama mode or in-bank gateway), **QIB-sized & demand-only Anchor Book** (`30/90`-day lock-in awareness, never treated as post-listing performance guarantee), **Internal · Statutory · RBI SHA-256 audit trail**, **100% slash-ID verifiable records**, and **Upper Price Band** valuation normalization.
- **Productivity Note (Raw Draft vs. Realistic Human-in-the-Loop):**
  - **Raw automated draft generation:** **99.55% time saved** (`48.76 s` cold parse + deliverable build / `4.08 s` cached warm run vs. `180 min` manual analyst baseline).
  - **Realistic Human-in-the-Loop (HITL) end-to-end workflow:** **~82–91% total time saved** across 180–240 min baselines (and **64.5–90.9%** across 90–240 min baselines using the slowest `115.15 s` 729-page cold run + 20–30 min human Maker/Checker review; see `bench/rubric_scorecard.md`).

### Per-IPO LLM Token & Cost Efficiency

FX assumption: `1 USD = INR 85.00`. Narration prompt chars = `48,352` across 8 sections; 4-page RHP extraction prompt chars = `24,239`; Gemini token counts from live `usageMetadata` (reproducible via `python bench/run_live_llm_proof.py`).

| Mode / Provider | Model | Workflow | Input Tokens | Output Tokens | Total Tokens | Cost (USD) | Cost (INR) |
|---|---|---|---|---|---|---|---|
| gemini | gemini-3.5-flash-lite | Standard (rule extract + 8-sec narration) | 19,508 | 1,787 | 21,295 | $0.00267 | ₹0.2266 |
| gemini | gemini-3.5-flash-lite | Hybrid (+ 4-page RHP LLM cross-check) | 26,460 | 3,416 | 29,876 | $0.00401 | ₹0.3411 |
| openai_compatible | gpt-4o-mini | Standard (rule extract + 8-sec narration) | 19,508 | 1,787 | 21,295 | $0.00400 | ₹0.3399 |
| openai_compatible | gpt-4o-mini | Hybrid (+ 4-page RHP LLM cross-check) | 26,460 | 3,416 | 29,876 | $0.00602 | ₹0.5116 |
| openai_compatible | gpt-4o | Standard (rule extract + 8-sec narration) | 19,508 | 1,787 | 21,295 | $0.06664 | ₹5.6644 |
| ollama (local on-prem) | llama3.1 (on-prem) | Standard (rule extract + 8-sec narration) | 19,508 | 1,787 | 21,295 | $0.00000 | ₹0.0000 |
| offline_stub | deterministic-template | Air-gapped template (0 LLM tokens) | 0 | 0 | 0 | $0.00000 | ₹0.0000 |

---

## Data Honesty & One-Command AU Bank Onboarding

- **Real Public & Licensed Inputs Used:** `data/filings/` (Tonbo 554-page RHP dated 10-Oct-2026, Abridged Prospectus, 14-Oct-2026 Anchor Intimation Letter), `data/snapshots/` (time-stamped NSE/market snapshots), `data/tonbo_reference.json` (Aug 2026 DRHP + portal snapshots), and CRISIL rating action header facts.
- **Explicitly Labelled Pending / Synthetic Inputs:** `data/policy_theme2.json` carries Theme 2 thresholds with policy clause references marked `PENDING`, and `data/synthetic_scenario.json` carries labelled `SYNTHETIC` CME limits. Because real AU internal policy clauses and the 30-Sep-2026 CME exposure book are not yet supplied, FolioProof deliberately keeps the automated conclusion banner `BLOCKED` (`AUTOMATED CONCLUSION BLOCKED - human review required`).
- **One-Command AU Package Plug-In:** When AU Bank provides its 13-page scanned Investment Policy and 30-Sep-2026 CME book in `data/au_internal/` (git-ignored & docker-ignored), onboard and verify in a single command with zero code changes:

```bash
python scripts/day1_onboard.py --au-dir data/au_internal \
  --update-policy-ruleset data/policy_theme2.json \
  --update-sme-template data/templates/sme.json
```

Alternatively, point `VERIDEAL_AU_DIR`, `VERIDEAL_POLICY_FILE`, and `VERIDEAL_EXPOSURE_FILE` in `.env` (see `.env.example`).

---

## Common Commands

```bash
python -m pytest -q                       # Full test suite (151 tests, works offline)
python scripts/eval_gold_set.py           # Recompute 100-point rubric scorecard (--cold for cold timing)
python scripts/run_productivity_trial.py  # Recompute cold/warm runtime & per-IPO LLM cost table
python scripts/verify_setup.py --quick    # Verify Python, Tesseract eng+hin, and LibreOffice readiness
VERIDEAL_STATE_DB=out/verideal_state.db uvicorn verideal.app:app --port 8000  # Persist state across restarts
```
