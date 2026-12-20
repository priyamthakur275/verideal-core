# FolioProof — 5-Minute Live Demo Script (22 Dec)

**Live URL:** `https://folioproof-7ums.onrender.com`  
**Theme:** AU Bank Theme 2 — Automated IPO Investment Note & Data Verification  
**Duration:** 5:00 live walkthrough (plus 30-second local offline fallback)

---

## Pre-Flight Checklist (5 Minutes Before Presenting)

1. Warm the Render instance (`GET https://folioproof-7ums.onrender.com/health` must return HTTP `200`, `status: "ok"`, `audit_chain_valid: true`).
2. Start a local offline standby on port `8000` in case venue Wi-Fi or Render cold-start stalls:
   ```bash
   cd /Users/priyam/.gemini/antigravity/scratch/verideal-core
   source .venv/bin/activate
   python -m verideal.run_demo
   VERIDEAL_LLM_PROVIDER=offline_stub uvicorn verideal.app:app --port 8000
   ```
3. Confirm header starts at `User = analyst_a`, `Role = MAKER`.

---

## 5-Minute Walkthrough

### 1. Overview & Honest Readiness (`0:00 – 0:50`)
- **Navigate:** **Overview** (`#/overview`).
- **Show:**
  1. Top status banner: **`Not ready for the investment committee`** (red/amber blocker reasons explaining why sign-off or `PENDING` / `SYNTHETIC` AU policy inputs remain incomplete).
  2. **Valuation card** and **Metrics** summary (multiples computed in Python `Decimal` at verified issue price/upper price band; on a loss-making issuer like Atomberg, Valuation displays **`Not meaningful: loss-making`** with links to Policy checks and Exceptions rather than a negative P/E).
  3. **Nine real SEBI filings benchmark table** (`blindSummary` shows Tonbo `60/60`, blind Travelstack `19/20`, blind Carlsberg `10/20` -> post-fix `20/20`, blind Atomberg `18/20` -> post-fix `20/20`, and blind Anjali LabTech `20/20` with `0` wrong values).
- **Talk track:** *"FolioProof does not auto-recommend an IPO. On load you see the deal posture, which domains are populated, and the exact reasons an IC package is still blocked."*

### 2. Sources & Document Integrity (`0:50 – 1:30`)
- **Navigate:** **Sources** (`#/sources`).
- **Show:**
  1. The 6-tier AU source hierarchy table (Tiers 1–6: RHP, official filing, anchor filing, AU policy, dated snapshot, previous note).
  2. Every uploaded document carries a **SHA-256 checksum**, document type, version/date, and retrieved-at timestamp.
  3. Point to the RHP/snapshot upload forms on **Sign-off & export** / **Sources**, where undated snapshots (`HTTP 422`) and `> 24 h` stale market data (`STALE_MARKET_DATA`) are enforced by the server.
- **Talk track:** *"Every file gets a SHA-256 fingerprint on ingest, and market snapshots are refused if they omit `data_as_of` timestamps."*

### 3. Extracted Data — Citation Click to Page Image (`1:30 – 2:25`)
- **Navigate:** **Extracted data** (`#/evidence`).
- **Show:**
  1. Filter to **Financial** (`revenue_from_operations`, `restated_profit`, or `ebitda`).
  2. **Click one record** to open the **evidence panel**:
     - Shows the **verbatim quote** verified word-for-word on that PDF page before acceptance.
     - Click **`Cropped BBox`** and **`Full Page`** to display the exact **cropped bounding box** from the PDF page image (`100%` / `150%` / `200%` zoom or `Fullscreen`).
- **Talk track:** *"No value is accepted without a verbatim quote on the cited page: if the extracted text is not verbatim on the cited PDF page, ingestion rejects it. One click shows the checker the cropped PDF box or full highlighted page."*

### 4. Policy Checks (`2:25 – 3:10`)
- **Navigate:** **Policy checks** (`#/policy`).
- **Show:**
  1. All **7 mandatory eligibility rules (`R1`–`R7`)** and **3 capital-market exposure limits (`L1`–`L3`)** evaluated deterministically.
  2. Point out the explicit **`PENDING`** clause badges and **`SYNTHETIC`** CME tags when running without AU's internal files.
- **Talk track:** *"We never invent AU's private limits. Policy clauses stay marked `PENDING` and CME figures stay marked `SYNTHETIC` until AU drops its policy PDF and 30 Sep 2026 exposure book into `data/au_internal/` and runs `scripts/day1_onboard.py` with zero code changes."*

### 5. Maker Prepares, Self-Approval Blocked (`403`), Checker Approves (`3:10 – 4:15`)
- **Navigate:** **Sign-off & export** (`#/outputs`).
- **Steps (live):**
  1. Confirm header is `User = analyst_a`, `Role = MAKER`. Click **`Mark prepared`**. Pill updates to `Prepared by analyst_a`.
  2. **Demonstrate self-approval block (`HTTP 403`):** Switch `Role` to `CHECKER` while keeping `User = analyst_a` (or show the blocked API check via DevTools/terminal):
     ```bash
     curl -i -s -X POST https://folioproof-7ums.onrender.com/api/approve \
       -H "X-User: analyst_a" -H "X-Role: CHECKER" -F "reason=self-check test"
     ```
     Show **`HTTP 403`** (`maker cannot approve own work`).
  3. **Checker approves:** Switch `User` to `checker_b` and `Role` to `CHECKER`. Enter an approval reason (e.g., `"Spot-checked T1 RHP financial citations and anchor reconciliation"`) and click **`Approve`**. Pill updates to `Approved by checker_b`.
- **Talk track:** *"Separation of duties is enforced on the server, not in CSS: the maker (`analyst_a`) gets `HTTP 403` if they try to approve their own draft. Switching to `checker_b` records a reasoned `CHECKER` sign-off."*

### 6. Generate All 5 Deliverables & Verify Audit Hash Chain (`4:15 – 5:00`)
- **On Sign-off & export (`#/outputs`):**
  1. Click **`Generate all five files`** (`FolioProof_IPO_Working_v*.xlsx`, `FolioProof_IC_Note_Draft_v*.docx`, `FolioProof_IC_Note_Draft_v*.pdf`, `FolioProof_Exception_Report_v*.md`, `FolioProof_Audit_Trail_v*.csv`).
- **Navigate:** **Audit log** (`#/audit`).
  2. Show the green banner **`Hash chain verified`** (`N events · Checked on every load and by /health`), `Head hash`, and every `prev_hash -> hash` SHA-256 link including `PREPARE_PACKAGE`, the `APPROVE_PACKAGE` event by `checker_b`, and deliverable generation.
- **Talk track:** *"Every edit, comment, and sign-off appends to a SHA-256 hash chain checked on every load and at `/health`. All five deliverables are now ready with cell-level citations."*

---

## 30-Second Fallback (If Live Site Is Cold-Starting or Network Drops)

If `https://folioproof-7ums.onrender.com` shows **`Waking up, about 1 minute`** during the live slot or venue Wi-Fi drops, switch immediately to the pre-warmed local offline instance at **`http://localhost:8000`** (zero external network calls):

```bash
VERIDEAL_LLM_PROVIDER=offline_stub VERIDEAL_PREDRAFT=1 .venv/bin/python -m uvicorn verideal.app:app --port 8000
```

Run this 30-second sequence:
- **0:00–0:10:** On `#/overview`, show the Tonbo/Atomberg scorecard and blocker banner (`Not ready for the investment committee`).
- **0:10–0:20:** Click `#/evidence` -> click any financial record to render the cropped PDF bounding box locally, then jump to `#/policy` to show `PENDING` / `SYNTHETIC` gates.
- **0:20–0:30:** Switch to `#/outputs` -> show pre-built deliverables in `out/demo/` (already verified on startup), and finish on `#/audit` showing **`Hash chain verified`**.

Backup evidence files on disk in `bench/`: `bench/rubric_scorecard.md`, `bench/blind_ipo5_validation.json`, `bench/blind_ipo7_validation.json`, `bench/blind_ipo8_validation.json`, `bench/blind_ipo9_validation.json`, and `bench/productivity_trial.json`.
