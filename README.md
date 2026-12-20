# FolioProof

FolioProof prepares the IPO working and Investment Committee note that AU Small Finance Bank's DCM desk writes for each IPO it evaluates. It reads the SEBI offer documents, exchange filings and market data, ties every figure to the page it came from, runs AU's investment rules, and produces the Excel working, the IC note and a full audit trail.

It is decision support. It never recommends or executes an investment; the apply or skip call stays with the Investment Committee.

**Live demo:** https://folioproof-7ums.onrender.com (free tier, so the first request after a quiet period can take 30 to 60 seconds)

## How a deal moves through it

| Step | What happens |
|---|---|
| 1. Sources | Upload the RHP, DRHP, abridged prospectus, anchor letter and dated market snapshots. Each file gets a SHA-256 checksum and a source tier. |
| 2. Extracted data | Values are read from all eight AU domains (issuer, issue, financials, valuation, market, risk, objects, anchor book). A value is kept only if its quote appears word for word on the cited page. |
| 3. Version diff | The draft prospectus is compared with the RHP, with page references on both sides. |
| 4. Calculations | Ratios, multiples and exposure limits are computed in Python `Decimal` on unrounded inputs. The Excel working carries the same calculations as live formulas. |
| 5. Policy checks | Seven mandatory rules and three exposure limits run against the extracted data. |
| 6. Exceptions | Disputed values, missing fields and stale market data go to a checker. A disputed value blocks every metric that uses it until the checker picks a source. |
| 7. IC note | Ten sections. Every number is cited or computed; a language model only drafts the prose, and a guard rejects any draft with an uncited number or recommendation wording. |
| 8. Sign-off & export | The maker prepares, a different checker approves (self-approval is refused), then five files are generated. |

Every action is written to a SHA-256 hash chain, so editing any past entry breaks the chain.

## Built for a bank network

- No model does any arithmetic. Numbers come from the filings or from Python.
- The default mode makes no network calls at all. Narration can instead use a local Ollama model or an in-bank OpenAI-compatible gateway (for example one in front of Azure OpenAI), set through environment variables.
- Source precedence follows AU's guidance: SEBI offer documents and exchange filings outrank aggregators such as Chittorgarh. When sources disagree, the higher tier is pre-selected and a checker confirms it.
- Valuation is done on the upper end of the price band when the filings carry one, otherwise on the verified issue price. Missing debt or cash leaves enterprise value uncomputed rather than assumed to be zero.
- Anchor book quality is reported as a demand signal only. AU bids in the QIB portion, not as an anchor investor.

## Results

### Nine real SEBI filings, same code

| Issuer | Sector | Test | Result | Wrong values | Excel formula errors |
|---|---|---|---|---|---|
| Tonbo Imaging | Defence electronics, OFS | Reference case | 60/60 gold fields | 0 | 0 (170 formulas) |
| TMC Transformers | Power equipment, fresh issue | Development (first run 2/20) | 20/20 | 0 | 0 |
| Encube Ethicals | Pharma, OFS | Development (blind run 2/20) | 20/20 | 0 | 0 |
| Crystal Crop Protection | Agrochemicals, fresh issue and OFS | Development (blind run 9/20) | 20/20 | 0 | 0 |
| Travelstack Tech | Travel tech, fresh issue and OFS | True blind | 19/20 | 0 | 0 |
| Apar Advertisers | BSE SME | SME check, no gold set | 30/30 records quoted word for word (initial 28/28) | 0 | 0 (68 formulas) |
| Carlsberg India | FMCG, OFS | Development (blind run 10/20, 6 wrong) | 20/20 | 0 | 0 (68 formulas) |
| Atomberg Technologies | Consumer appliances, fresh issue and OFS | Development (blind run 18/20, 0 wrong) | 20/20 | 0 | 0 (68 formulas) |
| Anjali LabTech | Lab-grown diamonds, fresh issue and OFS | True blind | 20/20 | 0 | 0 (68 formulas) |

Four of these were true blind tests: the gold set and the code were frozen and fingerprinted before the first run, and the results were committed unedited.

- **Travelstack Tech** (`bench/blind_ipo5_validation.md`): 19/20 with no wrong values (`22/22` formulas reconciled across `60` workbook formulas). Gold set frozen at 2026-12-14 10:09 UTC, code frozen at `0d2eaae`.
- **Carlsberg India** (`bench/blind_ipo7_validation.md`): 10/20, and 6 values were wrong. The legacy table reader took figures from a joint-venture note and a reclassification note instead of the consolidated statements. Four generic fixes followed, none of them naming an issuer: a guard for note and reclassification tables, interim-period headers, the Ind-AS `(VII + VIII = IX)` profit label and singular "statement of cash flow", and pure-OFS wording. Re-run as a development set (`bench/carlsberg_postfix_validation.md`) it scores 20/20 with no wrong values across all 66 records. The original blind result stays on record.
- **Atomberg Technologies**: blind `18/20` (`2bc4461`, 0 wrong; [`bench/blind_ipo8_validation.md`](bench/blind_ipo8_validation.md)) stays on record; `20/20` (`bench/atomberg_postfix_validation.md`, MD5 `d8b91864de36ff7468756460d06cbdf5`) after a general bracketed-negative fix (`(x)`, `(x%)`, `(x)%`, `₹(x)`, `(₹x)`, en/em/minus dashes) and Ind AS 33 consolidated diluted EPS label support (`attributable to owners of the Holding Company / Parent`), with `0` wrong values across all 66 records.
- **Anjali LabTech** (`bench/blind_ipo9_validation.md`): `20/20` (`100.0%`) with `0` wrong values across all `69` extracted records and `26/26` formulas reconciled across `68` workbook formulas (`0` errors). Gold set frozen at `2026-12-15 12:17:45 UTC`, code frozen at `baebd83` (MD5 `579212f0d719da8f87f277e09e9fcca0`, unchanged).

The extraction modules contain no issuer names, and a test enforces that.

### Tonbo reference case, scored against AU's rubric

Gold set `AU-TONBO-60-v1`, built from Tonbo Imaging's public filings (554-page RHP dated 10 Oct 2026, abridged prospectus, 14 Oct 2026 anchor letter, dated market snapshots, CRISIL rating header).

| Criterion | Weight | Measured | Target |
|---|---|---|---|
| Extraction accuracy | 20% | 100% (60/60) | at least 95% |
| Numerical accuracy | 20% | 100% (33/33 reconciled) | no errors |
| Source traceability | 15% | 100% (167/167 records, 70/70 IC facts) | 100% |
| Policy compliance | 15% | 10/10 rules, conclusion blocked | 10/10 and blocker |
| Output completeness | 10% | 9/9 note sections, 9/9 sheets | at least 90% |
| Productivity | 10% | Machine runtime measured: 49.33 s cold / 4.07 s cached. Manual baseline of 180 min is an ASSUMPTION; no human timing trial completed yet (see docs/PRODUCTIVITY_TRIAL.md) | at least 60% |
| Usability and auditability | 10% | 5/5 checks | 5/5 |

Weighted score: 100/100. Coverage is 60/60 across all eight domains.

On Tonbo, at the verified issue price of ₹700.00: P/E 78.83x, P/B 7.25x, P/S 11.06x, enterprise value ₹40,871.79 mn and EV/EBITDA 39.07x.

The productivity figure is machine time for the first draft. Including 20 to 30 minutes of maker and checker review, the time saved is about 82 to 91% against 180 to 240 minute baselines, and 64.5 to 90.9% across 90 to 240 minutes using the slowest run (115 s on a 729-page RHP). The manual baselines are assumptions, not a measured trial; `scripts/run_productivity_trial.py` records a timed run.

### Cost per IPO

With Gemini 3.5 Flash-Lite, one IPO costs about ₹0.23 in model calls (21,295 tokens). With a local Ollama model or the offline mode it costs nothing. The full table is in `bench/rubric_scorecard.md` (FX assumption: 1 USD = ₹85).

## What is not real yet

AU's internal documents are not public, so two inputs are placeholders and are labelled as such everywhere they appear:

- Policy clause references show `PENDING` (`data/policy_theme2.json`).
- Exposure limits run on a labelled synthetic scenario (`data/synthetic_scenario.json`), not on AU's 30 Sep 2026 capital-market exposure book.

Because of this the automated conclusion always stays blocked. When AU's files are placed in `data/au_internal/` (ignored by git and Docker), one command verifies their checksums, loads the exposure book and updates the rules, with no code changes:

```bash
python scripts/day1_onboard.py --au-dir data/au_internal \
  --update-policy-ruleset data/policy_theme2.json \
  --update-sme-template data/templates/sme.json
```

The licensed CRISIL rating file is used locally and is not in this repository.

## Running it

```bash
python3 -m venv .venv && source .venv/bin/activate && python -m pip install -r requirements.txt
python -m verideal.run_demo            # builds all five files in out/demo/
uvicorn verideal.app:app --port 8000   # reviewer workspace at http://localhost:8000
```

Or with Docker, which includes Tesseract (English and Hindi), LibreOffice and a health check:

```bash
docker compose up --build
```

Running without Docker needs Tesseract with the `eng` and `hin` language packs, and LibreOffice for formula recalculation and PDF export. `python scripts/verify_setup.py` checks both.

Packaged source archives (`FolioProof_Source_Code.zip`) omit the raw SEBI filing PDFs under `data/` to keep the upload compact. Download public RHPs from SEBI's Red Herring Documents list (`https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=15&smid=11`) or test pre-loaded filings on the live demo (`https://folioproof-7ums.onrender.com`). With the filings present all 209 tests pass; without them, 169 pass, 40 are skipped (because they need the omitted PDFs), and 0 fail.

Other commands:

```bash
python -m pytest -q                       # 209 tests, run offline
python scripts/eval_gold_set.py           # recompute the rubric scorecard (--cold for cold timing)
python scripts/run_productivity_trial.py  # runtimes and per-IPO model cost
python scripts/eval_second_ipo.py --gold bench/gold_set_blind5_v1.json --rhp <path to RHP>
VERIDEAL_STATE_DB=out/verideal_state.db uvicorn verideal.app:app --port 8000   # keep state across restarts
```

## How it is built

```text
Filings, dated snapshots, AU policy and exposure book
        │
        ▼
Extraction ── quote must match the cited page; bounding box kept for the page view
        │
        ▼
Calculations ── Python Decimal, six-tier source hierarchy, disputed inputs block metrics
        │
        ▼
Policy engine ── 7 mandatory rules, 3 exposure limits, conclusion blocker
        │
        ▼
Review ── maker and checker are different users; corrections are overlays, originals are kept
        │
        ▼
Audit chain and exports ── .xlsx, .docx, .pdf, .md, .csv
```

| Area | Main modules |
|---|---|
| Ingestion and OCR | `verideal/parsing.py`, `verideal/au_ocr.py`, `verideal/market_snapshot.py`, `verideal/au_package.py` |
| Extraction and diff | `verideal/extraction.py`, `verideal/icdr_extractor.py`, `verideal/anchor.py`, `verideal/rating.py`, `verideal/diff.py` |
| Sources and exceptions | `verideal/store.py`, `verideal/exceptions.py`, `verideal/pipeline.py` |
| Calculations and policy | `verideal/calc.py`, `verideal/policy.py`, `verideal/policy_updater.py`, `verideal/cme_book.py` |
| Outputs and narration | `verideal/xlsx_export.py`, `verideal/recalc.py`, `verideal/ic_note.py`, `verideal/llm_narrator.py` |
| Web app, roles and audit | `verideal/app.py`, `verideal/static/index.html`, `verideal/audit.py`, `verideal/persistence.py` |

The web app is a FastAPI service with a single-page reviewer workspace. Roles come from headers, so it can sit behind the bank's single sign-on proxy (`VERIDEAL_ALLOW_DEMO_ROLE_SWITCH=0` turns off the demo role switch). State persists in SQLite (WAL) or PostgreSQL.

The package is still called `verideal`, an earlier working name, so imports and `VERIDEAL_*` settings keep working.

More detail: [AWS deployment](docs/AWS_DEPLOYMENT.md), [demo script](docs/PHASE4_DEMO_SCRIPT.md), [rubric scorecard](bench/rubric_scorecard.md), [install and demo runbook](DEMO_RUNBOOK.md).
