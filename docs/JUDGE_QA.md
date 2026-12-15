# FolioProof — Judge Q&A (22 Dec AU Evaluation)

Every number and protocol claim below is taken directly from the repository benchmark files or `README.md` (named per answer).

---

### 1. How were the gold sets made and frozen?

- **Tonbo Imaging reference gold set (`bench/rubric_scorecard.json`, `README.md`):** `AU-TONBO-60-v1` covers **60 fields across all 8 AU domains** (`anchor` 5, `financial` 15, `issue` 6, `issuer` 10, `market` 6, `objects` 5, `risk` 7, `valuation` 6), verified page-by-page against Tonbo's public 554-page RHP (`10 Oct 2026`), Abridged Prospectus, `14 Oct 2026` Anchor Letter, dated market snapshots, and CRISIL rating header.
- **Four true blind IPOs (`README.md`, `bench/blind_ipo5_validation.md`, `bench/blind_ipo7_validation.md`, `bench/blind_ipo8_validation.md`, `bench/blind_ipo9_validation.md`):** Before running FolioProof on an unseen RHP, expected values were transcribed from the RHP and checked line by line against each cited page before the first run, into a 20-field JSON gold set, computed the gold file's SHA-256, and recorded the frozen git commit and combined MD5 of `verideal/*.py`.
  - **Travelstack Tech (`bench/blind_ipo5_validation.md`):** Gold set `AU-TRAVELSTACK-BLIND5-20-v1` frozen `2026-12-14T10:09:02+00:00`, commit `0d2eaae`, MD5 `f68c03f07195f235985d0ffeafd473c5` -> **`19/20`**, **`0` wrong values**.
  - **Carlsberg India (`bench/blind_ipo7_validation.md`):** Gold set `AU-CARLSBERG-BLIND7-20-v1` frozen `2026-12-14T17:35:06+00:00`, commit `9df5cc7`, MD5 `d5f1da475453a0b5d3714c4f887987be` -> **`10/20`**, **`6` wrong values**.
  - **Atomberg Technologies (`bench/blind_ipo8_validation.md`):** Gold set `AU-ATOMBERG-BLIND8-20-v1` frozen `2026-12-15T09:43:02+00:00`, commit `2bc4461`, MD5 `5d9a7b2da9c832574325d04d3adb702a` -> **`18/20`**, **`0` wrong values**.
  - **Anjali LabTech (`bench/blind_ipo9_validation.md`, `bench/blind_ipo9_protocol_note.md`):** Selected per the fixed SEBI Mainboard ROC RHP rule (`Dec 15, 2026`, `0` skipped); gold set `AU-ANJALI-BLIND9-20-v1` frozen `2026-12-15T12:17:45+00:00` (`12:17:55 UTC` file mtime; see [`bench/blind_ipo9_protocol_note.md`](../bench/blind_ipo9_protocol_note.md)), commit `baebd83`, MD5 `579212f0d719da8f87f277e09e9fcca0` -> **`20/20`**, **`0` wrong values** across `69` records.
- Historical blind validation reports stay unmodified on record; post-fix re-runs are stored in separate `*_postfix_validation.*` files (`README.md`).

---

### 2. Why did Carlsberg score 10/20 on the blind run, and what changed?

- **What happened (`bench/blind_ipo7_validation.md`, `bench/blind_ipo7_validation.json`, `README.md`):** On the frozen blind run (`9df5cc7`), legacy `SequenceExtractor` ran before the table-aware `ICDRStandardExtractor` and read figures from two annexure notes instead of the restated consolidated statements, mis-mapping them to the wrong periods:
  1. **Note 48 (Joint Venture `NCC Crowns Private Limited`, `p.355`):** emitted `3` wrong `total_income` values — H1FY2027 `598.02` mis-mapped to consolidated FY2026, H1FY2026 `505.99` mis-mapped to consolidated FY2025, and FY2026 `988.05` mis-mapped to consolidated FY2024.
  2. **Note 54 (Reclassification table, `p.361`):** mis-mapped Note 54 FY2025 figures to the wrong periods — FY2025 Revised amount (`89064.95`) was placed in consolidated FY2026 (true FY2026 is `87087.90`), FY2025 Previously reported audited amount (`89388.53`, before restatement; restated FY2025 is `89064.95`) was placed in FY2025, and FY2025 Change in amount (`-323.58`) was placed in consolidated FY2024 (true FY2024 is `79424.91`).
  - Four additional fields missed due to an Ind-AS profit label (`Restated profit for the period/year (VII + VIII = IX)`), parent-row `(in ₹)` above `- Diluted`, and pure-OFS disclosure wording without `entirely`/`only`.
- **What changed (`bench/carlsberg_postfix_validation.md`, `README.md`):** Four generic fixes were added with **zero issuer names** (verified by tests):
  1. Note/JV/reclassification guard and interim-period (`September 30` / `H1` / `6M` / `9M`) detection in `SequenceExtractor`, plus `ICDRStandardExtractor` precedence over `UNKNOWN`-unit records.
  2. Ind-AS `(VII + VIII = IX)` profit label support and parent-header `(in ₹)` carry-down for diluted EPS.
  3. Singular `STATEMENT OF CASH FLOW` carry-over across split pages.
  4. Pure-OFS wording without `entirely`/`only` and across paragraph breaks.
- **Post-fix result (`bench/carlsberg_postfix_validation.md`):** **`20/20` (`100.0%`)**, **`0` wrong values** across all `66` extracted records, and **`0` formula errors** across `68` workbook formulas.

---

### 3. What happens on a loss-making IPO (like Atomberg)?

- **Loss-making extraction (`bench/blind_ipo8_validation.md`, `bench/atomberg_postfix_validation.md`):** Atomberg reported negative restated profit (`-1990.80`, `-1174.05`, `-1488.81` INR mn in FY2024–FY2026), EBITDA (`-330.04` INR mn), diluted EPS (`-3.09` INR), RoNW (`-67.05%`), and operating cash flow (`-2483.60` INR mn).
  - After adding general bracketed-negative parsing (`(x)`, `(x%)`, `(x)%`, `₹(x)`, `(₹x)`, en/em/minus dashes) and Ind AS 33 diluted EPS label matching (`bench/atomberg_postfix_validation.md`), extraction rose from blind **`18/20`** to **`20/20`** with **`0` wrong values** across `66` records.
- **Valuation & Policy safeguards (`README.md`, Atomberg pipeline behaviour):**
  - FolioProof **never prints a negative P/E or negative EV/EBITDA multiple**. In `verideal/calc.py`, non-positive diluted EPS or negative EBITDA returns `NEGATIVE_DENOMINATOR` with the explicit explanation **`not meaningful: loss-making`** and directs the reviewer to **Policy checks** (`R3_PROFITABILITY_3Y`) and **Exceptions**.
  - On pre-price-band RHPs (where price band and post-issue shares are `[●]`), valuation multiples stay cleanly `MISSING_INPUT` rather than guessing zero debt or a synthetic price (`bench/atomberg_postfix_validation.md`, `bench/carlsberg_postfix_validation.md`).
  - Policy engine flags profitability breaches explicitly (e.g., Atomberg recorded `FAIL 2` on `bench/atomberg_postfix_validation.md`) and keeps the IC package blocked for human decision.

---

### 4. How does FolioProof handle data residency and running with no LLM (`offline_stub`)?

- **Zero network calls by default (`README.md`, `bench/productivity_trial.json`):** The default provider (`offline_stub` / `deterministic-template`) consumes **`0` LLM tokens (`₹0.00` / `$0.00`)** and makes **no outbound network calls**, rendering all IC note sections deterministically from cited facts.
- **No LLM ever does math (`README.md`, `bench/rubric_scorecard.json`, `bench/blind_ipo5_validation.json`, `bench/carlsberg_postfix_validation.json`, `bench/atomberg_postfix_validation.json`, `bench/blind_ipo9_validation.json`):** Extraction uses regex/table rules verified verbatim against PDF text, and all financial ratios, anchor reconciliations, and CME exposure checks execute in unrounded Python `Decimal` reconciled against Excel formulas (`33/33` reconciled on Tonbo across `170` formulas; `22/22` across `60` formulas on Travelstack; `26/26` across `68` formulas on Carlsberg, Atomberg, and Anjali LabTech).
- **Bank-hosted deployment options (`README.md`, `docs/AU_ONBOARDING.md`):** For banks preferring an LLM for prose narration, environment variables switch cleanly to an on-premises **Ollama** (`llama3.1`) endpoint (`₹0.00` external API cost) or an in-bank OpenAI-compatible gateway. Sensitive AU files sit inside `data/au_internal/`, which is git-ignored and Docker-ignored.

---

### 5. What does one IPO cost to process?

From `bench/productivity_trial.json` and `bench/rubric_scorecard.md` (measured live Gemini `usageMetadata` token counts on Tonbo: **`19,508` input + `1,787` output = `21,295` total tokens** standard across 8 narration sections; **`26,460` input + `3,416` output = `29,876` tokens** hybrid with 4-page RHP LLM cross-check; `1 USD = ₹85.00`):

| Mode / Provider | Model | Workflow | Tokens | Cost (USD) | Cost (INR) |
|---|---|---|---|---|---|
| `offline_stub` (default) | `deterministic-template` | Air-gapped template | 0 | `$0.00000` | `₹0.0000` |
| `ollama` (local on-prem) | `llama3.1 (on-prem)` | Standard narration | 21,295 | `$0.00000` | `₹0.0000` |
| `gemini` | `gemini-3.5-flash-lite` | Standard narration | 21,295 | `$0.00267` | **`₹0.2266`** |
| `gemini` | `gemini-3.5-flash-lite` | Hybrid (+ 4-page LLM cross-check) | 29,876 | `$0.00401` | **`₹0.3411`** |
| `openai_compatible` | `gpt-4o-mini` | Standard / Hybrid | 21,295 / 29,876 | `$0.00400` / `$0.00602` | `₹0.3399` / `₹0.5116` |
| `openai_compatible` | `gpt-4o` | Standard narration | 21,295 | `$0.06664` | `₹5.6644` |

*(Source: `bench/rubric_scorecard.md`, `bench/productivity_trial.json`, `README.md`.)*

---

### 6. Why does AU bid in the QIB portion rather than as an anchor investor?

- Per AU's guidance (`README.md`), AU participates in IPOs **in the QIB portion, not as an anchor investor**.
- Therefore, in FolioProof (`README.md`, `verideal/anchor.py`), the Anchor Allocation Letter is parsed and reconciled row-by-row strictly as an **institutional demand & concentration signal** (domestic mutual fund share, life insurer share, top-5 anchor concentration, and row-to-total `Decimal` reconciliation), rather than treating AU as an anchor allottee with lock-in allocation commitments.

---

### 7. What is still a placeholder right now?

Two AU-internal inputs are absent from the public repository and stay explicitly flagged everywhere (`README.md`, `bench/rubric_scorecard.json`):
1. **AU Investment Policy clauses (`data/policy_theme2.json`):** The scanned policy PDF is not public, so rule clauses display **`PENDING`** (`au_internal_note_status: "ABSENT"`).
2. **AU CME Exposure Book (`data/synthetic_scenario.json`):** The 30 Sep 2026 Capital Market Exposure book is not public, so limits `L1`–`L3` run on a clearly labelled **`SYNTHETIC`** scenario (`SYNTHETIC-SCENARIO-A`).
3. **Licensed CRISIL file (`README.md`):** Used locally only and excluded from the git repo.

Because `PENDING` and `SYNTHETIC` flags are active, the automated conclusion banner **remains blocked** (`blocked = True` in `bench/rubric_scorecard.json`) until AU places its real files in `data/au_internal/` and runs `scripts/day1_onboard.py` with zero code changes (`README.md`, `docs/AU_ONBOARDING.md`). Human wall-clock timing against manual prep also awaits the live trial (`bench/rubric_scorecard.json` / `README.md` note that `180m` and the `90m–240m` grid in `bench/time_saved_sensitivity.json` are baseline assumptions; `docs/PRODUCTIVITY_TRIAL.md` has the blank protocol sheet).

---

### 8. How can a CHECKER verify and trust each number?

1. **Verbatim quote & page image crop (`README.md`, `bench/rubric_scorecard.json`):** No value is accepted without a verbatim quote on the cited page (`167/167` source records and `70/70` IC facts cited on Tonbo in `bench/rubric_scorecard.json`). Clicking any record in **Extracted data** displays the PDF page image (`Full Page`) or zoomed **`Cropped BBox`** bounding box alongside the Tier (`T1`–`T6`, covering RHP, official filing, anchor filing, AU policy, dated snapshot, and previous note) and source SHA-256.
2. **Excel reconciliation (`bench/rubric_scorecard.json`, `bench/blind_ipo5_validation.json`, `bench/blind_ipo7_validation.md`, `bench/blind_ipo8_validation.md`, `bench/blind_ipo9_validation.md`):** All workbook cells link to live Excel formulas (`170` formulas on Tonbo, `60` formulas on Travelstack, `68` formulas on Carlsberg, Atomberg, and Anjali LabTech), verified in LibreOffice with **`0` formula errors**, matching Python `Decimal` **`33/33` (`100%`)** on Tonbo, **`22/22` (`100%`)** on Travelstack (`bench/blind_ipo5_validation.json`), and **`26/26` (`100%`)** on Carlsberg, Atomberg, and Anjali LabTech.
3. **Tamper-evident SHA-256 hash chain & dual control (`README.md`, `verideal/audit.py`):** Every upload, conflict resolution, manual override, comment, Maker preparation, Checker approval, and pack export writes an entry storing `prev_hash -> hash` (`SHA-256`). Editing any past row breaks verification (`checked on every load and by /health`), and Maker `≡` Checker self-approval is rejected with HTTP `403`.
