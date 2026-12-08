# FolioProof (prototype)

Team **AuditCraft**: Priyam Thakur (priyamthakur275@gmail.com) and Sarim Ali (sarimali.cs23@bmsce.ac.in).
AUreka 2026, Theme 2: AI-Powered IPO Note and Investment Working Automation. Decision support only; FolioProof never makes or executes an investment decision.
The Python package `verideal/`, the `VERIDEAL_*` environment variables and the repo folder name `verideal-core` keep their original internal name, so imports and the 91 tests are unchanged.

## Quick start (about 5 minutes)
```bash
python3 -m venv .venv && source .venv/bin/activate      # Windows: see DEMO_RUNBOOK.md
python -m pip install -r requirements.txt
python -m verideal.run_demo                              # Tonbo package -> out/demo: .xlsx, .docx, exception report, audit CSV
uvicorn verideal.app:app --port 8000                     # reviewer app at http://localhost:8000
```
Needs Tesseract (with the Hindi pack) and LibreOffice for OCR and Excel recalculation; `python scripts/verify_setup.py` checks both.

## Run it
Full install steps for Windows and macOS are in `DEMO_RUNBOOK.md`.
```
python -m pip install -r requirements.txt
# System tools: Tesseract with eng + hin language data, and LibreOffice (Excel recalculation)

python scripts/verify_setup.py            # readiness check, then the full test suite (~2.5 min first run, ~80 s after); --quick skips tests
python -m pytest -q                       # all tests (Excel recalc test needs LibreOffice; rating test needs the licensed file)
python scripts/eval_gold_set.py           # rubric scorecard -> out/eval/scorecard.md + .json (--cold for first-run timing)
python -m verideal.run_demo               # Tonbo real-filings package -> out/demo: .xlsx, .docx, exception report, audit CSV
python -m verideal.run_demo --no-review   # same, before reviewer decisions: conflicted metrics stay uncomputed
python -m verideal.run_demo --ingest FILE.pdf --id DOC-ID --tier 1 --type "Red Herring Prospectus"   # ingest another PDF
python bench/real_doc_benchmark.py data/filings/Tonbo_RHP_2026-10-10.pdf bench/real_rhp_result.json  # cold parse benchmark
uvicorn verideal.app:app --port 8000      # reviewer web app at http://localhost:8000
VERIDEAL_STATE_DB=out/verideal_state.db uvicorn verideal.app:app --port 8000  # opt-in SQLite state across restarts
python scripts/day1_onboard.py --au-dir data/au   # Dec 10 helper: SHA-256 manifest + policy/CME scaffolds
docker compose up --build                 # self-contained container (Tesseract eng+hin + LibreOffice included)
```
Narratives & LLM field extraction share one unified multi-provider client (`offline_stub` default, no network; or `gemini`, `openai_compatible`, `ollama`, `anthropic` via `VERIDEAL_LLM_PROVIDER`, `VERIDEAL_LLM_MODEL`, `VERIDEAL_LLM_BASE_URL`, `VERIDEAL_LLM_API_KEY`). Without a live provider configured, the deterministic rule extractor and offline template drafter run standalone.

## What each part does
| Stage (AU's MVP journey) | Module | What it does |
|---|---|---|
| 1 Ingestion | `models.ingest_file`, `parsing.py` | 8 metadata fields + SHA-256; page-indexed text (PyMuPDF), tables (pdfplumber), OCR eng+hin (Tesseract) for scanned pages; PDF page and printed page kept separately; parse cache by checksum |
| 2 Public inputs | `data/tonbo_reference.json`, `store.py` | Snapshots must carry `retrieved_at`; tier 5 in the hierarchy |
| 3 Extraction | `extraction.py`, `diff.py` | Rule extractor plus unified multi-provider `LLMExtractor` (untrusted-data prompt). **Every candidate's quote must appear verbatim on the cited page, and the value inside that quote**, or it is rejected. `diff.py` computes deterministic DRHP → RHP cross-version diffs (`CHANGED`, `NEW_PERIOD`, `UNCHANGED`) |
| 4 Analytics | `calc.py` | Python Decimal, unrounded; inputs resolved by field + period through the 6-tier hierarchy; **unresolved conflicts block the metric**; div-by-zero / negative denominator / non-comparable flags |
| 5 Compliance | `policy.py`, `data/policy_theme2.json` | 7 mandatory checks + issuer / annual / CME limits with utilisation and headroom; PASS / FAIL / CONDITIONAL / MANUAL_REVIEW; conclusion blocker |
| 6 Output | `xlsx_export.py`, `ic_note.py`, `pipeline.exception_report_md`, `audit.export_csv` | IPO Working with live Excel formulas reconciled to the engine; Word IC note tagged [EXTRACTED] / [COMPUTED] / [AI NARRATIVE]; exception report; audit CSV |
| 7 Review | `pipeline.Session`, `app.py`, `persistence.py`, `static/index.html` | Verify / correct with reason (overlays: source never mutated), DRHP → RHP Version Diff tab, Cropped/Full Page ProofGraph viewer, conflict resolution, maker-checker approval (invalidated by any later change), hash-chained audit, opt-in `VERIDEAL_STATE_DB` SQLite persistence, roles MAKER / CHECKER / VIEWER with confidential masking |
| Templates | `data/templates/mainboard.json`, `sme.json` | Mainboard and SME sections and extra mandatory fields; SME eligibility marked PENDING until AU's policy is read |
| AI narrative | `Session.draft_narratives` | Model drafts from a section's cited facts only; any number not in those facts, or recommendation language, gets the draft rejected |

## Prototype head-start (built 6 Dec, for 10 Dec)
- `verideal/llm_narrator.py` & `verideal/extraction.py`: unified multi-provider client (`VERIDEAL_LLM_PROVIDER` = `openai_compatible` | `ollama` | `gemini` | `anthropic` | `offline_stub`, default), plus `VERIDEAL_LLM_BASE_URL`, `VERIDEAL_LLM_MODEL` (`gemini-3.5-flash-lite` verified live), `VERIDEAL_LLM_API_KEY` (sent in a header, never the URL), HTTP 429/502/503/504 backoff, and `VERIDEAL_LLM_FALLBACK=offline_stub`. Post-generation narrator guard checks every number against cited facts/metrics and blocks recommendation language; post-extraction guard checks every quote verbatim against the cited page. Tests: `tests/test_narrator.py`, `tests/test_extraction_llm.py`.
- `verideal/diff.py` & `GET /api/version-diff`: deterministic DRHP (Aug 2026) → RHP (Oct 2026) diff engine surfacing Tonbo's OFS cut (`18,085,246` → `12,174,046`, `-32.69%`), new `Q1FY2027` interim loss (`-177.37 INR_mn`), and unchanged restated `FY24–FY26` figures. Tests: `tests/test_diff.py`.
- `verideal/persistence.py`: opt-in SQLite state persistence (`VERIDEAL_STATE_DB=out/verideal_state.db`) preserving overlays, conflict selections, approvals, uploaded PDFs, and SHA-256 hash-chained audit events across `uvicorn` restarts (with tamper detection). Tests: `tests/test_persistence.py`, `tests/test_demo_e2e.py`.
- `scripts/day1_onboard.py`, `Dockerfile`, `docker-compose.yml`: one-command Dec 10 AU Bank package manifest + scaffold generator, and reproducible container deployment.
- `scripts/eval_gold_set.py --gold data/gold_tonbo_starter.json [--cold]`: rubric scorecard (extraction, numerical, traceability, completeness, runtime) as Markdown + JSON in `out/eval/`. Unmeasurable items are reported as NOT_MEASURED. The 29-field starter gold set is a regression check, not an accuracy claim (see DEMO_RUNBOOK.md section 6).
- `scripts/verify_setup.py [--quick] [--json]`: laptop readiness (Python, packages, Tesseract eng+hin, LibreOffice, filings, licensed file, tests).
- `verideal/recalc.py`: portable LibreOffice recalculation into a copy (Windows/macOS/Linux); the Excel test no longer depends on this build machine.
- Day 1 swaps by env, no code change: `VERIDEAL_POLICY_FILE` (AU's transcribed policy), `VERIDEAL_EXPOSURE_FILE` (AU's CME book from `data/templates/au_exposure_template.json`, `"synthetic": false` removes the SYNTHETIC labels). Tests: `tests/test_day1_config.py`.
- Source resolution: within one tier the newest filing wins (RHP-stage October documents over the August draft).
- `DEMO_RUNBOOK.md`: install per OS, five-minute click-through, Day-1 checklist.

## Measured
- Hindi + English OCR: degraded synthetic bilingual price-band scan, 9/9 lines exact, 94.3% mean confidence (`test_bilingual_scanned_price_band_ocr_and_extraction`). With `hin+eng` order, 2 tokens misread; extracted values still agree (`test_ocr_language_order_misreads_are_contained`).
- Real RHP (Tonbo, 10 Oct 2026, SHA-256 85e1fde8...6533bf): 554 pages, 940 tables on 245 pages, OCR on pages 4, 319 and 448, parse 58.1 s, peak RSS 299.6 MB (`bench/real_doc_benchmark.py`, `bench/real_rhp_result.json`).
- Real filings: 85 records from the RHP and abridged prospectus, every quote verbatim on its page, zero cross-document disagreements; anchor letter 43 rows reconcile to 3,648,013 x Rs700 = Rs2,553,609,100; top-5 31.69%, domestic MFs 57.72%, life insurers 7.83% (`tests/test_real_filings.py`).
- Tests: see `python -m pytest -q` (the rating test skips if the licensed rationale is absent). Excel: 29/29 formulas (22 metrics + 7 anchor-book checks) match the Decimal engine.
- Scale: 554-page synthetic prospectus, 554 pages and 554 tables indexed in 22.1 s, 147 MB peak memory, cached re-parse 0.01 s (`bench/scale_result.json`, `tests/test_scale.py`).

## Data honesty
- `data/filings/`: REAL public Tonbo filings: RHP dated 10 Oct 2026 (tier 1), Abridged Prospectus (tier 2), Anchor Intimation Letter to BSE/NSE dated 14 Oct 2026 (tier 3). Ingested automatically by `Session` when present.
- `data/tonbo_reference.json`: REAL. Tier 2 = SEBI-hosted Draft Abridged Prospectus (DRHP of 4 Aug 2026), read 6 Dec 2026; tier 5 = public-portal snapshots. Not yet reviewer-VERIFIED. The ingested RHP (tier 1) now supersedes these.
- `data/synthetic_scenario.json`: SYNTHETIC limits, CME utilisation and proposed investment. Not AU Bank data.
- `tests/fixtures/make_fixture.py`: SYNTHETIC test prospectus ("Synthetic Optics Limited"), including a scanned page and a prompt-injection line.
- `data/policy_theme2.json`: thresholds from the Theme 2 problem statement; clause references PENDING until the scanned policy extract is ingested, so conclusions stay blocked.
- `DEMO_RESOLUTIONS` in `pipeline.py` are scripted reviewer decisions for the demo, each logged with a rationale.

## Not yet done
- Running the pipeline on AU's internal files (13-page scanned policy, 30-Sep-2026 CME book, sample Excel/Word templates) and measuring extraction accuracy on a hand-verified gold set.
- Mapping outputs onto AU's sample Excel / Word templates.
- Live Gemini (`gemini-3.5-flash-lite`) verified end-to-end on both `[AI NARRATIVE]` drafting (8/8 Tonbo IC Note sections passing number & recommendation guards) and `LLMExtractor` field extraction (23/23 candidates on Tonbo's real RHP passing verbatim-quote verification; see `bench/live_llm_extraction_result.json` and `bench/live_llm_narration_result.json`, reproducible via `python bench/run_live_llm_proof.py`). Ollama, OpenAI-compatible gateways, and Anthropic share the same header-only transport and offline fallback.
- Production hardening beyond prototype scope: enterprise SSO replacing `X-User`/`X-Role` headers, and at-rest KMS encryption on the opt-in `VERIDEAL_STATE_DB` SQLite store.
