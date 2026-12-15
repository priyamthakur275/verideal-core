# FolioProof — Phase 4 Submission Video & Dec 22 Presentation Walkthrough Script

**Target Duration:** 2 minutes 30 seconds (150 seconds)  
**Presenters:** Team AuditCraft (Priyam Thakur & Sarim Ali)  
**Mode:** 100% Wi-Fi-Off Deterministic Operation (verified identically for both laptops at the Dec 22 Virtual Presentation and Jaipur Finale)  
**Live Demo URL:** https://folioproof-7ums.onrender.com *(deployed on Render Free Tier — allow ~30–60s cold wake-up if idle)*

---

## Pre-Flight Checklist (Before Recording or Presenting)

1. **Reset demo state (optional, for a clean walk-through) and launch offline:**
   ```bash
   cd /Users/priyam/.gemini/antigravity/scratch/verideal-core
   source .venv/bin/activate
   rm -f out/verideal_state.db out/verideal_state.db-wal out/verideal_state.db-shm
   GEMINI_API_KEY="" OPENAI_API_KEY="" VERIDEAL_LLM_PROVIDER=offline_stub \
     VERIDEAL_STATE_DB=out/verideal_state.db uvicorn verideal.app:app --port 8000
   ```
2. **Open browser:** `http://localhost:8000` (local Wi-Fi-off mode) or `https://folioproof-7ums.onrender.com` (hosted Render demo — allow ~30–60s cold wake-up if idle) (recommended 125% zoom on 1080p screen; top header stays single-bar).
3. **Verify starting header controls:** `User = analyst_a`, `Role = MAKER`, top banner shows `AUTOMATED CONCLUSION BLOCKED - human review required`.

---

## 2.5-Minute Walkthrough (Exact Click Sequence & Talking Points)

### 1. Overview Tab & Verified Rubric Scorecard (`0:00 – 0:20`)
- **Click / View:** Land on **Overview** tab (`analyst_a`, `MAKER`).
- **Point At:**
  1. Top dark **Live Readiness Strip**: `10 rules` (`0 pass · 6 cond · 1 fail · 3 manual`), `170 live Excel formulas · 100% Decimal-reconciled`, verbatim PDF quotes (`100%`), `SQLite WAL` persistence, `offline_stub`, and `VERIFIED` SHA-256 audit chain.
  2. **Verified Rubric Scorecard (100/100)** card (`Benchmark: AU-TONBO-60-v1`): `7/7 criteria met`, `100%` extraction (`60/60`), `100%` numerical (`33/33` reconciled), `100%` traceability (`167/167` records, `70/70` IC facts), `99.55%` raw draft time saved (`48.76 s` cold / `4.08 s` warm vs `180m` manual), `153` tests passing, and `₹0.23/IPO` (`₹0.2266` Gemini 3.5 Flash-Lite standard; `₹0.00` offline).
  3. **Ingested source hierarchy (Tiers 1–5)** table (12 documents including Tonbo RHP, Abridged Prospectus, Anchor Intimation, CRISIL header, and time-stamped snapshots).
- **Talking Point:**
  > *"This is FolioProof for AU Bank DCM. On Tonbo Imaging's real 554-page RHP, FolioProof scores 100/100 on our 60-field gold benchmark with 153 tests in the suite, runs completely offline, and costs ₹0.23 per IPO with a live LLM. Across eight real IPOs, true blind extraction went from 2/20 to 9/20 to 19/20 (95%, 0 wrong) on a fresh 5th RHP. On the 7th, Carlsberg India, the blind run scored 10/20 and accepted 6 wrong values from joint-venture and reclassification note tables; we shipped generic Ind-AS fixes with no issuer names, keeping the original blind result on record. On the 8th, Atomberg Technologies, the true blind run on frozen commit 2bc4461 scored 18/20 (90%) with 0 wrong values accepted across all 56 records."*

---

### 2. Evidence Explorer (8 Domains) & ProofGraph PDF Cropped Box View (`0:20 – 0:45`)
- **Click Sequence:**
  1. Left nav → **Evidence explorer** (shows `198` cited field records on the public demo; a local copy with the licensed CRISIL file shows `203`).
  2. Briefly sweep the **8 AU domain pills**: `Issuer Profile`, `Issue Terms`, `Financials`, `Valuation`, `Market & Subscription`, `Risk Factors`, `Objects of Issue`, `Anchor Book`.
  3. Type `restated_profit` in the filter box → click the **`restated_profit · Q1FY2027`** row (`-177.37 INR_mn`, `TONBO-RHP`).
  4. On the right **ProofGraph page inspector**, highlight `PDF page: 263`, `Printed page: 258`, and the red bounding-box crop in **Cropped Box View** (optionally click **Full Page View** or click the image for full-screen zoom, then press `Esc`).
- **Talking Point:**
  > *"Every single extracted value across all 8 AU domains is verbatim-checked against its cited PDF page. Clicking Q1 FY27 restated profit (-₹177.37 million) opens ProofGraph—showing PDF page 263, printed page 258, and the exact red-boxed line from the RHP table."*

---

### 3. DRHP → RHP Version Diff (`0:45 – 1:05`)
- **Click Sequence:**
  1. Left nav → **Version diff** (badge `16`).
  2. Point out the header comparison: **`TONBO-DAP-2026-08` (DRHP) → `TONBO-RHP` (Latest RHP)**.
  3. Point to the filter counts: `Changed (1)`, `New period (15)`, `Unchanged (15)`:
     - **`offer_for_sale_shares`** (`CHANGED`): `18,085,246 shares → 12,174,046 shares` (`-32.69%`, RHP `p.139 (printed 134)`).
     - **`Q1FY2027` interim rows** (`NEW_PERIOD`): highlight the 6 new interim financial rows (`restated_profit -177.37 INR_mn`, `ebitda -130.37 INR_mn`, `revenue_from_operations 360.08 INR_mn`, `total_income 373.24 INR_mn`, `net_worth 5,385.37 INR_mn`, `equity_share_capital 114.56 INR_mn`) alongside 9 new business/risk disclosures.
     - Click any diff row (e.g., `offer_for_sale_shares`) to demonstrate one-click navigation straight to its RHP ProofGraph highlight.
- **Talking Point:**
  > *"Analysts never have to eyeball DRHP vs. RHP redlines manually. Our deterministic diff engine immediately flags Tonbo's 32.69% OFS cut—18.08 million down to 12.17 million shares—plus the newly disclosed Q1 FY27 interim financial rows and ₹177.37 million loss, with one-click ProofGraph verification."*

---

### 4. Policy Checks & Honest Conclusion Blocker (`1:05 – 1:25`)
- **Click Sequence:**
  1. Left nav → **Policy checks** (`10` rules).
  2. Scan rules `R1_CREDIT_RATING` through `R7_STOP_LOSS` and limits `L1_ISSUER_LIMIT`, `L2_ANNUAL_IPO_LIMIT`, `L3_CAPITAL_MARKET_EXPOSURE`.
  3. Point to the `PENDING` policy clause badges, `SYNTHETIC INPUT` tags, and the bottom/top conclusion card: **`AUTOMATED CONCLUSION BLOCKED - human review required`**.
- **Talking Point:**
  > *"We evaluate all 10 mandatory AU policy checks and CME limits in Python Decimal. Notice FolioProof is honest by design: because AU's internal policy clauses are still PENDING and CME numbers are labelled SYNTHETIC, the conclusion stays strictly blocked. Once AU hands us the 13-page scanned policy and 30-Sep-2026 CME book, they plug in via a single command (`day1_onboard.py`) with zero code changes."*

---

### 5. Exceptions Queue (Inc42 Conflict) & Free-Text Reviewer Comment (`1:25 – 1:50`)
- **Click Sequence:**
  1. Top-right header: change `User` to `checker_b` and `Role` to **`CHECKER`**.
  2. Left nav → **Exceptions**.
  3. Locate **`EX-09C961ED`** (`restated_profit FY2026` — `508.80` in Tier 1 RHP vs `3626` in Tier 5 Inc42 article, `612.66%` spread).
  4. In the dropdown select **`508.80 · T1 · Tonbo_RHP_2026-10-10.pdf`**, enter audit rationale `"Tier 1 audited RHP p.263 supersedes Tier 5 Inc42 news report"`, and click **Select source**.
  5. Navigate to **IC note** (or stay on **Policy checks**), type a free-text note (e.g., `"Verify Q1 FY27 margin compression with deal team"` in any `Reviewer comments` input), and click **Comment**.
- **Talking Point:**
  > *"Unresolved conflicts block downstream metrics. Here, Inc42 reported ₹3,626 mn vs ₹508.80 mn in the audited RHP. As Checker, I select Tier 1 RHP with a mandatory audit rationale, unlocking dependent ratios. Reviewers can also attach free-text comments to any field, policy rule, or IC section—logged directly to the audit chain without ever mutating source extractions."*

---

### 6. Public-Snapshot Upload (2b) & Maker ≠ Checker Sign-Off (`1:50 – 2:10`)
- **Click Sequence:**
  1. Left nav → **Ingest & outputs**.
  2. Briefly point to Card **2b. Upload Public Market Snapshot (maker)** on the right (requires `.html/.json/.csv`, `source_name`, `retrieved_at` UTC, `data_as_of` UTC; automatically flags `STALE_MARKET_DATA` if >24 hours old).
  3. In Card **1. Maker–Checker sign-off & deliverable export**:
     - Switch header to `analyst_a` / **`MAKER`** → click **Mark prepared (maker)**.
     - (Optional quick proof: stay on `analyst_a`, switch Role to `CHECKER`, click **Approve package** to show `Refused: Maker and Checker must be different users`.)
     - Switch header to `checker_b` / **`CHECKER`** → enter Checker approval rationale `"All 8 domains & RHP Tier-1 conflict verified"` → click **Approve package (checker)**.
- **Talking Point:**
  > *"Public portal snapshots are timestamp-gated so stale market data is caught automatically. And sign-off enforces strict Maker ≠ Checker separation—same-user approval is blocked at the API level, and any post-approval edit automatically invalidates the sign-off."*

---

### 7. Regenerate & Download All 5 Outputs + Audit Trail (`2:10 – 2:30`)
- **Click Sequence:**
  1. In Card **1**, click **Regenerate outputs (.xlsx · .docx · .pdf · .md · .csv)**.
  2. Highlight the **5 one-click download cards** that appear:
     - **`.xlsx` IPO Working** (`170 live Excel formulas`, 33 formula checks reconciled against Python `Decimal`)
     - **`.docx` IC Note** (tagged `[EXTRACTED]` / `[COMPUTED]` / `[AI NARRATIVE]`)
     - **`.pdf` IC Note** (1-click print-ready committee PDF via LibreOffice)
     - **`.md` Exception Report** (6 Theme 2 categories + resolutions)
     - **`.csv` Audit Trail**
  3. Left nav → **Audit trail**. Point to the green **`HASH CHAIN VERIFIED`** badge and the newest entries (`PREPARE`, `APPROVE`, `RESOLVE_CONFLICT`, `COMMENT`, `REGENERATE`) with SHA-256 hashes.
- **Talking Point:**
  > *"One click regenerates all five institutional deliverables—including a live-formula Excel working, tagged Word and PDF IC Notes, Exception Report, and Audit CSV. Every action is sealed in a tamper-evident SHA-256 hash chain. Thank you—we're ready for questions."*

---

## 5-Question Judge Q&A Cheat Sheet

### Q1. How do you prevent LLM hallucinations in financial figures and IC Note prose?
- **Three-layer deterministic guard:**
  1. **Extraction Guard (`verideal/extraction.py`):** Every `LLMExtractor` candidate is rejected unless its exact quote appears verbatim on the cited PDF page and contains the extracted numeric value.
  2. **Zero LLM Arithmetic (`verideal/calc.py` + `verideal/xlsx_export.py`):** The LLM never computes numbers. All ratios, limits, and anchor checks run in unrounded Python `Decimal` and reconcile against 162 live Excel formulas.
  3. **Post-Generation Narration Guard (`verideal/llm_narrator.py`):** The narrator only sees section-scoped `<facts>` JSON; `validate()` blocks any number not present in those cited facts and rejects investment-recommendation language (*"invest"*, *"subscribe"*, *"recommend"*).

### Q2. How quickly can you onboard AU Bank's actual 13-page scanned Investment Policy and 30-Sep-2026 CME book?
- **One command, zero code changes:** Drop AU's internal files into `data/au_internal/` (git-ignored & docker-ignored) and run:
  ```bash
  python scripts/day1_onboard.py --au-dir data/au_internal \
    --update-policy-ruleset data/policy_theme2.json \
    --update-sme-template data/templates/sme.json
  ```
- `verideal/au_ocr.py` runs multi-page Tesseract `eng+hin` OCR, `verideal/policy_updater.py` maps verified clauses, `verideal/cme_book.py` loads `Decimal` CME balances, and `SYNTHETIC`/`PENDING` badges clear automatically only when provenance gates pass.

### Q3. Is FolioProof ready for enterprise AWS deployment and ChatGPT API at the Finale?
- **Yes — ready out of the box (documented in `docs/AWS_DEPLOYMENT.md`):**
  - **Container & Startup:** `Dockerfile` + `docker-compose.yml` pre-warm the SHA-256 parse cache, booting in `<10s` with `/health` monitoring.
  - **Database & Auth:** Set `DATABASE_URL=postgresql://...` to switch from SQLite WAL to Amazon RDS PostgreSQL, and set `VERIDEAL_ALLOW_DEMO_ROLE_SWITCH=0` behind AWS ALB / Bank SSO (`X-Auth-User`, `X-Auth-Role`).
  - **1-Line ChatGPT / Private LLM Switch:** Set `VERIDEAL_LLM_PROVIDER=openai_compatible`, `VERIDEAL_LLM_BASE_URL=https://api.openai.com/v1` (or AU's internal VPC gateway), and `VERIDEAL_LLM_MODEL=gpt-4o-mini` with `VERIDEAL_LLM_FALLBACK=offline_stub`.

### Q4. How do you keep LLM and cloud infrastructure costs so low?
- **Deterministic first, section-scoped LLM second:**
  - Rule extraction, table parsing, Decimal math, and Excel generation use **`0` LLM tokens**.
  - SHA-256 parse caching (`58.1 s → 0.01 s` cached) avoids re-parsing 554-page RHPs across Maker/Checker cycles.
  - Only section-scoped `<facts>` JSON (`~21.3k` total tokens/IPO, never the full 554-page PDF) hits the LLM: **`₹0.2266`/IPO** on Gemini 3.5 Flash-Lite, **`₹0.3399`/IPO** on `gpt-4o-mini`, or **`₹0.00`/IPO** on local Ollama / `offline_stub`.
  - Full AWS HA monthly footprint (`ap-south-1` ECS Fargate + RDS Postgres + S3 + ALB) is **`$94–$131/mo`** (or **`$16–$28/mo`** Pilot tier).

### Q5. How do you handle SME IPOs vs. Mainboard IPOs?
- **Template-driven (`data/templates/mainboard.json` & `data/templates/sme.json`):** Users can switch between `Mainboard IPO` and `SME IPO` directly in the **Ingest & outputs** tab (`Start new package`), adding SME-specific mandatory fields and IC Note sections.
- **Policy Honesty:** SME-specific AU eligibility thresholds remain explicitly marked `PENDING` until AU's internal policy scan is onboarded via `--update-sme-template`.
