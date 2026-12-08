# FolioProof demo runbook (Team AuditCraft)

Two laptops, same install. **Track A laptop** drives the live demo. **Track B laptop** is the hot spare: it runs the same build, has the outputs and scorecard already generated, and takes over if anything fails. Decide between yourselves who holds which laptop.

## 1. Install (once per laptop, about 15 minutes)

**System tools**

| | Windows (PowerShell) | macOS |
|---|---|---|
| Python 3.11+ | `winget install Python.Python.3.12` | `brew install python@3.12` |
| Tesseract + Hindi | `winget install UB-Mannheim.TesseractOCR` (tick **Hindi** under additional language data) | `brew install tesseract tesseract-lang` |
| LibreOffice | `winget install TheDocumentFoundation.LibreOffice` | `brew install --cask libreoffice` |

Linux: `sudo apt install python3-venv tesseract-ocr tesseract-ocr-hin libreoffice-calc`.

**Project**

Windows (PowerShell):
```powershell
Expand-Archive folioproof-core-v4.1.zip -DestinationPath $HOME\folioproof
cd $HOME\folioproof\verideal-core
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python scripts\verify_setup.py
```

macOS / Linux:
```bash
unzip folioproof-core-v4.1.zip -d ~/folioproof && cd ~/folioproof/verideal-core
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/verify_setup.py
```

`verify_setup.py` must end with **Overall: OK** (or WARN with a reason you accept). It checks Python, packages, Tesseract with `eng` + `hin`, LibreOffice, the filings, the licensed CRISIL file, write access, and then runs the full test suite (about 2.5 minutes the first time while it builds the parse cache, about 80 s after that). Use `--quick` to skip the tests.

If Tesseract or LibreOffice is installed but not found, point to it:
`$env:VERIDEAL_TESSERACT="C:\Program Files\Tesseract-OCR\tesseract.exe"` and `$env:VERIDEAL_SOFFICE="C:\Program Files\LibreOffice\program\soffice.exe"` (macOS: `export VARIABLE=path`).

**Licensed file:** the CRISIL rationale is not in the zip. Each of you copies your own downloaded copy to `data/confidential/Tonbo_CRISIL_Rating_Rationale_2026-08-14.html`. Without it, check 1 shows MANUAL_REVIEW and one test is skipped. Never commit, share or project it.

## 2. Before you walk in (both laptops)

```bash
python scripts/verify_setup.py
python -m verideal.run_demo                      # pre-generates out/demo/*_v2.* (backup outputs)
python scripts/eval_gold_set.py                  # out/eval/scorecard.md (backup proof)
uvicorn verideal.app:app --port 8000             # open http://127.0.0.1:8000 (in-memory clean slate)
# Optional: persist state across server restarts during extended review:
# VERIDEAL_STATE_DB=out/verideal_state.db uvicorn verideal.app:app --port 8000
# Optional: run inside Docker (bundles Python 3.12, Tesseract eng+hin, and LibreOffice):
# docker compose up --build
```

- Turn Wi-Fi **off** and reload the page once. Everything below works offline: narratives and extraction fall back to `offline_stub` unless a live endpoint is reachable.
- Browser zoom 125%, close every other tab, notifications off.
- By default (`VERIDEAL_STATE_DB` unset), the app keeps state in memory so stopping and starting uvicorn resets cleanly between rehearsals. Set `VERIDEAL_STATE_DB=out/verideal_state.db` when you want reviewer overrides, conflict resolutions, workflow approvals, and the SHA-256 audit chain persisted to SQLite across restarts.

## 3. Five-minute live demo (click-through)

User and Role are the two fields at the top right. Use **analyst_a / MAKER** and **reviewer_b / CHECKER**.

| Time | Screen | Do | Say (one line) |
|---|---|---|---|
| 0:00 | **Overview** | Point at the red banner, the top **Live Readiness Strip**, and the document list. | "Real Tonbo RHP, abridged prospectus, anchor letter and CRISIL header. 162 live Excel formulas, 100% verbatim citations, conclusion blocked until humans decide." |
| 0:30 | **Evidence explorer** | Type `restated_profit` in the filter. Click the **Q1FY2027** RHP row; toggle **Cropped Box View** / **Full Page View**. | "Every number opens its page. Red box: the Q1 loss of 177.37 million on RHP PDF page 263, printed page 258." |
| 0:55 | same | Point at the **Inc42 3626 CONFLICT** row. | "A news site called revenue 'profit'. We don't pick; we flag." |
| 1:10 | **Version diff** | Click **Version diff** (`CHANGED` + `NEW_PERIOD` at top). | "Aug 2026 DRHP to Oct 2026 RHP diff: Offer for Sale cut 32.69% from 18.09M to 12.17M shares, Q1 FY27 loss newly disclosed, FY24–26 restated numbers unchanged." |
| 1:25 | **Exceptions** | Switch to reviewer_b / CHECKER. Resolve the 3 conflicts: `offer_for_sale_shares` → RHP record, reason "RHP cover p.139, tier 1"; `restated_profit FY2026` → RHP record, reason "RHP p.263; Inc42 mislabelled revenue"; `total_subscription` → Chittorgarh, reason "close-of-issue timestamp". Click **Select source** each time. | "Each decision needs a reason and goes in the hash-chained log." |
| 2:20 | **Policy checks** | Scroll the table. | "Check 1: CRISIL BBB+ Stable, conditional until AU's clause confirms a bank-loan rating counts. Check 6 shows `FAIL · SYNTHETIC INPUT` on labelled demo exposure. CME headroom shown." |
| 3:00 | **IC note** | Switch to analyst_a / MAKER. Click **Draft narratives with AI (maker)**. | "The drafter sees only cited facts. Any number not in them, or any 'recommend' wording, is rejected, retried once, then blocked." |
| 3:30 | **Ingest & outputs** | As analyst_a click **Mark prepared (maker)**. Switch to reviewer_b / CHECKER, type a reason, click **Approve package (checker)**, then **Regenerate outputs** and use the one-click `.xlsx` / `.docx` / `.md` / `.csv` download cards. | "Maker and checker must be different people. Every result in the workbook is a live formula over cited inputs." |
| 4:20 | **Audit trail** | Point at **Hash chain: VERIFIED** and the last events. | "Every action, before and after value, reason and actor, chained by SHA-256. Edit one row and the chain breaks." |
| 4:50 | close | | "Every number has evidence. Every exception has an explanation. Every decision stays human." |

Order matters: draft narratives **before** Mark prepared, because any edit after approval resets it (by design).

**If something breaks:** say "switching to the backup", hand over to Track B, and open `out/demo/` and `out/eval/scorecard.md` there. Never debug live.

## 4. Narrative & extraction LLM provider (optional, for a live model)

Both `Session.draft_narratives()` and `LLMExtractor` share the same `VERIDEAL_LLM_*` configuration:

| Provider | Settings |
|---|---|
| Offline (default) | nothing to set (`offline_stub`) |
| Ollama on the laptop | `VERIDEAL_LLM_PROVIDER=ollama`, `VERIDEAL_LLM_MODEL=llama3.1` (run `ollama pull llama3.1` first; works offline) |
| In-bank gateway / vLLM / LM Studio | `VERIDEAL_LLM_PROVIDER=openai_compatible`, `VERIDEAL_LLM_BASE_URL=https://.../v1`, `VERIDEAL_LLM_MODEL=...`, `VERIDEAL_LLM_API_KEY=...` |
| Gemini (verified live) | `VERIDEAL_LLM_PROVIDER=gemini`, `VERIDEAL_LLM_MODEL=gemini-3.5-flash-lite`, `VERIDEAL_LLM_API_KEY=...` (pass `--env-file .env` to uvicorn) |
| Anthropic | `VERIDEAL_LLM_PROVIDER=anthropic`, `VERIDEAL_LLM_MODEL=claude-sonnet-4-5`, `VERIDEAL_LLM_API_KEY=...` |

If the endpoint cannot be reached, each section falls back to the offline template and the audit log records `PROVIDER_UNREACHABLE`. Set `VERIDEAL_LLM_FALLBACK=none` to block instead. Rehearse with the provider you will actually use; do not switch on the day.

## 5. Day 1 (10 Dec) ingestion checklist

Keep every AU file in `data/au/` and out of any zip, repo or screen share you don't control.

1. **Run the Day-1 onboarding helper:** `python scripts/day1_onboard.py --au-dir data/au` writes SHA-256 checksums + sizes to `data/au/MANIFEST.txt`, checks whether AU's Tonbo RHP matches our pre-indexed checksum, and scaffolds `data/au/policy_au.json` + `data/au/cme_2026-09-30.json`.
2. **RHP.** If AU's checksum equals `85e1fde8bb467bb48ef2ef63f771bee0992ab0f916e91a63c911a036ec6533bf`, it is the file we already run on: nothing to do. If not: `python -m verideal.run_demo --ingest data/au/RHP.pdf --id AU-RHP --tier 1 --type "Red Herring Prospectus" --version <date>` and read every rejected citation it prints.
3. **13-page scanned policy.** Ingest it as tier 4 (**Ingest & outputs** tab, or `--tier 4 --type "Investment Policy"`). Open each OCR page in the Evidence explorer. Copy `data/policy_theme2.json` to `data/au/policy_au.json`; for every rule fill `policy_clause` (clause number and page) and correct any threshold. Set `"clause_references_verified": true` only after **both** of you have checked each clause against the scan. Then set `VERIDEAL_POLICY_FILE=data/au/policy_au.json`.
4. **CME book (30-Sep-2026).** Copy `data/templates/au_exposure_template.json` to `data/au/cme_2026-09-30.json`. Fill every `null` from the book (INR million, as text), set `reviewed_by`, keep `"synthetic": false`. Set `VERIDEAL_EXPOSURE_FILE=data/au/cme_2026-09-30.json`. The SYNTHETIC labels disappear from the workbook, note and exception report automatically; check 6 and the limits now run on AU's numbers but stay CONDITIONAL until verified.
5. **Sample Excel and Word templates.** List every sheet, column and section that differs from ours (`out/demo/*`). Change the section order in `data/templates/mainboard.json` first; layout changes to `xlsx_export.py` and `ic_note.py` follow on 12–13 Dec.
6. **Gold set.** Copy `data/gold_tonbo_starter.json` and grow it to 50–60 fields. Choose fields from **AU's sample note and template**, not from what FolioProof already extracts, so the score is a real test. One of you reads each value off the page; the other checks it.
7. **Measure.** `python -m pytest -q`, then `python scripts/eval_gold_set.py --gold data/au/gold_au.json --cold`. Save `out/eval/scorecard.md` with the date. These are the numbers we quote; nothing is estimated.

## 6. About the starter scorecard

`data/gold_tonbo_starter.json` (29 fields) was seeded from values we read in the filings during the build, so a 100% score there proves the pipeline is stable, not that it is accurate on unseen fields. Treat it as a regression check until the Day-1 gold set exists. The runtime it reports uses the parse cache; add `--cold` for first-run timing (about a minute for the 554-page RHP on our build machine).
