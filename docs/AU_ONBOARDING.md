# AU Bank Internal Package Onboarding Guide

AU Bank's internal investment policy and 30 Sep 2026 Capital Market Exposure (CME) book are not public, so FolioProof ships with `PENDING` policy clause placeholders and a labelled `SYNTHETIC-SCENARIO-A` exposure input (`data/synthetic_scenario.json`).

Drop AU's files into `data/au_internal/` (git-ignored and Docker-ignored) and run one command with zero code changes.

---

## 1. Expected Files & Formats in `data/au_internal/`

`verideal/au_package.py` classifies files automatically by filename keywords and extension (or via an optional `package_roles.json` override `{filename: role}`):

| Role | Filename keywords | Accepted formats | Notes |
|---|---|---|---|
| **AU Investment Policy** (`investment_policy_scan`) | Contains `polic` (e.g. `AU_Investment_Policy_Extract.pdf`) | `.pdf`, `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff` | Scanned or digital PDF; processed with `eng+hin` Tesseract OCR (`verideal/au_ocr.py`) |
| **CME / Exposure Book** (`cme_exposure_book`) | Contains `cme`, `exposure`, `capital_market`, `limit_book`, or `limits_book` | `.csv`, `.xlsx`, `.xlsm`, `.pdf` | Parsed in `Decimal` (`verideal/cme_book.py`); handles INR crore, million, and lakh units |
| **Policy Clause Map** (`policy_clause_map`, optional) | `.json` containing `clause` | `.json` | Optional reviewer transcription mapping rule IDs (`R1_CREDIT_RATING` .. `L3_CAPITAL_MARKET_EXPOSURE`) to clause numbers |
| **Deal Inputs** (`deal_inputs`, optional) | `.json` containing `deal` | `.json` | Optional `proposed_investment_inr_mn`, `industry_group`, `acquisition_price_inr`, `reviewed_by` |
| **Price-Band Ads** (`price_band_ad_en` / `price_band_ad_hi`, optional) | `financial_express` / `advert` + `en`, or `jansatta` / `hindi` | `.pdf`, `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff` | Cross-checked in English + Hindi for upper price band |

---

## 2. Run Day-1 Onboarding

From the repository root with Tesseract (`eng` + `hin`) installed:

```bash
.venv/bin/python scripts/day1_onboard.py \
  --au-dir data/au_internal \
  --update-policy-ruleset data/policy_theme2.json \
  --update-sme-template data/templates/sme.json
```

Optional flags: `--proposed-inr-mn <val>`, `--industry-group "<name>"`, `--acquisition-price <val>`, `--skip-ocr`, `--json`.

What `day1_onboard.py` produces inside `data/au_internal/`:
1. `au_manifest.json` and `MANIFEST.txt`: SHA-256 checksums, role classifications, and metadata for every file.
2. `cme_2026-09-30.json`: verified `Decimal` exposure limits and utilisation (`synthetic: false`).
3. `policy_au.json` (and updates `data/policy_theme2.json` / `data/templates/sme.json` only when all 10 clauses verify against the manifest-hashed policy scan).
4. `.folioproof_cache/`: OCR word-level caches (kept inside the git-ignored AU directory).

Then start FolioProof pointing at the onboarded directory (or let `Session` auto-discover `data/au_internal/`):

```bash
export VERIDEAL_AU_DIR="data/au_internal"
export VERIDEAL_POLICY_FILE="data/au_internal/policy_au.json"
export VERIDEAL_EXPOSURE_FILE="data/au_internal/cme_2026-09-30.json"
uvicorn verideal.app:app --port 8000
```

---

## 3. What Changes on Screen After Onboarding

Provenance is enforced in Python (`verideal/au_package.py`): flags retire **only** when the policy and exposure files sit inside `data/au_internal/`, match their roles in `au_manifest.json`, and still hash to the recorded SHA-256 checksums.

- **Policy checks tab**:
  - `PENDING CLAUSE` amber badges switch to `CLAUSE CITED` green badges, displaying the real AU policy clause references instead of `PENDING`.
  - `SYNTHETIC INPUT` dashed badges switch to real AU CME provenance (`AU_PACKAGE_VERIFIED`).
  - The callout banner updates to reflect verified policy clauses and real CME utilisation; rules R1–R7 and limits L1–L3 re-evaluate against AU's real thresholds and 30 Sep 2026 balances.
- **Calculations tab**:
  - Capital allocation bars drop the `SYNTHETIC inputs` badge and compute Issuer, Annual IPO, and CME utilisation against AU's real limits.
- **Overview & IC note / Excel exports**:
  - Yellow synthetic highlight cells in the Excel `Limits` sheet disappear, and `Limits` row notes cite AU's 30 Sep 2026 CME book.
  - The `PENDING` / `SYNTHETIC` blockers in the automated conclusion retire; the conclusion remains blocked only if an open conflict, policy breach, missing mandatory field, or missing Checker sign-off remains.
