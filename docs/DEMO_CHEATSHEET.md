# FolioProof — Live Demo Cheat Sheet (22 Dec AU Evaluation)

**Live URL:** `https://folioproof-7ums.onrender.com` (wake via `/health` 10 minutes before presenting)  
**Reset Demo Rule:** Use **CHECKER -> Reset demo** on `#/outputs` **once before starting** and **once after Q&A** — wait **~1 minute without reloading the page** while `"Resetting… about 1 minute, please wait"` completes. Never click Reset demo mid-demo.

---

## 1. Six Demo Stages (Exact Click Paths & URLs)

1. **Overview & Honest Readiness (`#/overview`)**
   - Point to the red blocker banner (`Not ready for the investment committee`), `10/10 sections drafted`, Valuation multiples (verified ₹700 price basis; loss-making issuers explicitly show `Not meaningful: loss-making`), Demand signals (`293.56x` QIB; AU bids QIB, not anchor), and the 9-IPO / 4-blind benchmark summary.
2. **Extracted Data & Verbatim Proof (`#/evidence`)**
   - Filter `restated_profit` -> click **Q1 FY2027 (`-177.37 ₹ mn`)** (`RHP p.263`) -> show the verbatim quote, **`Cropped BBox`**, and **`Full Page`** image proof. Also note the FY2026 conflict (`₹508.80 mn` RHP vs `₹3,626 mn` Inc42).
3. **Policy Checks (`#/policy`)**
   - Walk **R1–R7** & **L1–L3**, showing explicit **`PENDING: AU clause not loaded`** and **`SYNTHETIC INPUT`** badges plus the `"What the checker does next"` guidance (loadable via `scripts/day1_onboard.py` with zero code changes).
4. **Exceptions (`#/exceptions`)**
   - Show **`64`** open exceptions grouped severity-first (**CRITICAL -> HIGH -> MEDIUM**), each displaying its one-line **`Why it matters`** rationale. Note unresolved conflicts block downstream ratios until a Checker resolves them.
5. **IC Note (`#/icnote`)**
   - Show all **`10/10`** sections pre-drafted (**`TEMPLATE DRAFT`**, offline `₹0` mode) and click an inline **`RHP p.__`** chip inside a paragraph to open the cited PDF box without leaving the note.
6. **Sign-Off, Downloads & Audit Chain (`#/outputs` -> `#/audit`)**
   - Top bar `Role: Maker` (`analyst_a`) -> click **`Mark prepared`**.
   - Show separation of duties (Maker cannot self-approve -> HTTP `403`).
   - Switch `Role: Checker` (`checker_b`) -> enter approval reason -> click **`Approve`** -> click **`Generate all five files`** (`~10 s`) to produce `.xlsx` (`170` formulas, `0` errors), `.docx`, Executive `.pdf`, Exception `.md`, and Audit `.csv`.
   - Open **Audit log (`#/audit`)** -> confirm **`Hash chain verified`** (`prev_hash -> hash` SHA-256 chain).

---

## 2. 30-Second Offline Fallback (If Live Site Is Slow / Network Drops)

Pre-started local copy (`VERIDEAL_LLM_PROVIDER=offline_stub VERIDEAL_PREDRAFT=1 uvicorn verideal.app:app --port 8000` at **`http://localhost:8000`**):
- **0:00–0:10:** `#/overview` (blocker banner + 9-IPO blind benchmark) -> **0:10–0:20:** `#/evidence` (one-click RHP p.263 cropped box) + `#/policy` (`PENDING` / `SYNTHETIC`) -> **0:20–0:30:** `#/outputs` (pre-built files) & `#/audit` (`Hash chain verified`).

---

## 3. Six One-Breath Judge Answers (`FolioProof_Trial_and_Rehearsal_Plan.md`)

1. **Why trust the numbers?** Every value has a verbatim quote and page; Python `Decimal` does all maths; no model does arithmetic.
2. **What if the model is wrong?** The pipeline runs with no model at all (`offline_stub`); narration passes a validator; a Checker approves.
3. **Carlsberg 10/20: what changed?** A generic table-parser fix for note and reclassification tables; then Atomberg and Anjali were tested, and Anjali scored 20/20 on an unseen IPO.
4. **What is still placeholder?** AU's policy clauses and exposure book, marked `PENDING` and `SYNTHETIC`; load them with `scripts/day1_onboard.py`.
5. **Is this production?** No, it is a prototype on a free host; the deck's AWS plan (`docs/AWS_DEPLOYMENT.md`) shows the production path.
6. **Does it recommend?** Never — decision support only.
