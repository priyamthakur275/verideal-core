"""AU Bank Phase 4 package onboarding CLI & orchestrator.

Defaults to `data/au_internal/` (with fallback to `data/au/` if `au_internal/` does not exist).
One command:
  1. Walks the AU package directory, verifies SHA-256 checksums, classifies every file by role, and
     writes `au_manifest.json` (all 8 Task-1 AU metadata fields) + `MANIFEST.txt`.
  2. Runs multi-page `eng+hin` Tesseract OCR with word bounding boxes on scanned policy extracts and
     Financial Express / Jansatta price-band ads, plus Hindi/English price-band cross-check.
  3. Loads AU's 30-Sep-2026 CME/exposure book (CSV/XLSX/PDF) using Python Decimal math.
  4. Updates `policy_au.json` (and optionally `data/policy_theme2.json`) ONLY when a manifest-verified
     Investment Policy scan is present in the AU package directory.

Usage:
    python scripts/day1_onboard.py [--au-dir data/au_internal] [--update-policy-ruleset data/policy_theme2.json]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from verideal import au_ocr, au_package as pkg, cme_book, policy_updater  # noqa: E402
from verideal.au_package import Role  # noqa: E402

KNOWN_RHP_SHA256 = pkg.KNOWN_RHP_SHA256
sha256_file = pkg.sha256_file


def onboard(
    au_dir: Path | None = None,
    *,
    run_ocr: bool = True,
    proposed_inr_mn: str | None = None,
    industry_group: str | None = None,
    acquisition_price: str | None = None,
    update_policy_ruleset: str | Path | None = None,
    update_sme_template: str | Path | None = None,
) -> dict:
    au_dir = pkg.resolve_au_dir(au_dir)
    au_dir.mkdir(parents=True, exist_ok=True)

    manifest = pkg.build_manifest(au_dir)
    manifest_json_path = pkg.write_manifest(au_dir, manifest)
    manifest_txt_path = au_dir / pkg.MANIFEST_TXT

    files = manifest["files"]
    rhp_match = next((e["relative_path"] for e in files if e["sha256_checksum"] == KNOWN_RHP_SHA256), None)
    roles: dict[str, list[str]] = {}
    for e in files:
        roles.setdefault(e["role"], []).append(e["relative_path"])

    cache_dir = au_dir / pkg.CACHE_DIRNAME
    ocr_reports: list[dict] = []
    ocr_docs_by_role: dict[str, tuple[au_ocr.OcrDocument, dict]] = {}
    ad_sources: list[tuple[au_ocr.OcrDocument, str, str]] = []
    price_band_check: dict | None = None

    if run_ocr:
        scan_roles = (
            (Role.INVESTMENT_POLICY_SCAN, None),
            (Role.PRICE_BAND_AD_EN, "en"),
            (Role.PRICE_BAND_AD_HI, "hi"),
        )
        for role, ad_lang in scan_roles:
            for entry in pkg.files_with_role(au_dir, role, manifest):
                fpath = au_dir / entry["relative_path"]
                ocr_doc = au_ocr.ocr_document(fpath, lang=au_ocr.DEFAULT_LANG, cache_dir=cache_dir)
                if role.value not in ocr_docs_by_role:
                    ocr_docs_by_role[role.value] = (ocr_doc, entry)
                ocr_reports.append({
                    "file": entry["relative_path"],
                    "document_id": entry["document_id"],
                    "role": role.value,
                    "pages": ocr_doc.page_count,
                    "mean_conf": round(ocr_doc.mean_conf, 2) if ocr_doc.mean_conf is not None else None,
                    "capped_confidence": str(au_ocr.cap_confidence(ocr_doc.mean_conf)),
                    "words": sum(len(p.words) for p in ocr_doc.pages),
                })
                if ad_lang:
                    ad_sources.append((ocr_doc, entry["document_id"], ad_lang))
        if ad_sources:
            chk = au_ocr.cross_check_price_band(ad_sources)
            price_band_check = {
                "status": chk.status,
                "fields": chk.fields,
                "conflicts": chk.conflicts,
                "records_count": len(chk.records),
            }
        if ocr_reports or price_band_check:
            cache_dir.mkdir(parents=True, exist_ok=True)
            (cache_dir / "ocr_summary.json").write_text(
                json.dumps({"ocr": ocr_reports, "price_band_check": price_band_check}, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    # Optional deal inputs JSON inside AU dir
    deal_inputs: dict = {}
    deal_entries = pkg.files_with_role(au_dir, Role.DEAL_INPUTS, manifest)
    if deal_entries:
        deal_inputs = json.loads((au_dir / deal_entries[0]["relative_path"]).read_text(encoding="utf-8"))

    prop = proposed_inr_mn if proposed_inr_mn is not None else deal_inputs.get("proposed_investment_inr_mn")
    ind = industry_group if industry_group is not None else deal_inputs.get("industry_group")
    acq = acquisition_price if acquisition_price is not None else deal_inputs.get("acquisition_price_inr")

    policy_dst = au_dir / "policy_au.json"
    cme_dst = au_dir / "cme_2026-09-30.json"
    scaffolded: list[str] = []

    # Load CME exposure book if present, else scaffold template
    cme_loaded: dict | None = None
    cme_entries = pkg.files_with_role(au_dir, Role.CME_EXPOSURE_BOOK, manifest)
    if cme_entries:
        cme_path = au_dir / cme_entries[0]["relative_path"]
        sc = cme_book.load_cme_scenario(
            cme_path,
            au_dir=au_dir,
            proposed_investment_inr_mn=prop,
            industry_group=ind,
            acquisition_price_inr=acq,
            reviewed_by=deal_inputs.get("reviewed_by"),
        )
        cme_book.write_cme_json(sc, cme_dst)
        cme_loaded = {
            "file": cme_entries[0]["relative_path"],
            "synthetic": sc["synthetic"],
            "label": sc["label"],
            "cme_summary_as_on": sc["cme_summary_as_on"],
            "warnings": sc.get("warnings", []),
        }
    else:
        cme_src = ROOT / "data" / "templates" / "au_exposure_template.json"
        if not cme_dst.exists() and cme_src.exists():
            shutil.copy2(cme_src, cme_dst)
            scaffolded.append(str(cme_dst))

    # Update policy ruleset if Investment Policy scan is present (and OCR ran), else scaffold template
    policy_updated: dict | None = None
    clause_map = None
    cm_entries = pkg.files_with_role(au_dir, Role.POLICY_CLAUSE_MAP, manifest)
    if cm_entries:
        clause_map = json.loads((au_dir / cm_entries[0]["relative_path"]).read_text(encoding="utf-8"))

    pol_entries = pkg.files_with_role(au_dir, Role.INVESTMENT_POLICY_SCAN, manifest)
    if pol_entries and run_ocr:
        pol_path = au_dir / pol_entries[0]["relative_path"]
        pol_ocr = ocr_docs_by_role.get(Role.INVESTMENT_POLICY_SCAN.value, (None, None))[0]
        upd = policy_updater.update_policy_from_scan(
            pol_path,
            au_dir=au_dir,
            output_path=policy_dst,
            target_ruleset_path=update_policy_ruleset,
            target_sme_template_path=update_sme_template,
            clause_map=clause_map,
            ocr_doc=pol_ocr,
        )
        policy_updated = {
            "file": pol_entries[0]["relative_path"],
            "policy_version": upd["policy"]["policy_version"],
            "clause_references_verified": upd["clause_references_verified"],
            "matched_rules": upd["matched_rules"],
            "unmatched_rules": upd["unmatched_rules"],
            "sme_status": upd["sme_eligibility"]["status"],
            "updated_targets": upd["updated_targets"],
        }
    else:
        policy_src = ROOT / "data" / "policy_theme2.json"
        if not policy_dst.exists() and policy_src.exists():
            shutil.copy2(policy_src, policy_dst)
            scaffolded.append(str(policy_dst))

    return {
        "au_dir": str(au_dir),
        "file_count": len(files),
        "manifest": str(manifest_txt_path),
        "manifest_json": str(manifest_json_path),
        "files": files,
        "roles": roles,
        "rhp_exact_match": rhp_match,
        "ocr": ocr_reports,
        "price_band_check": price_band_check,
        "cme_loaded": cme_loaded,
        "policy_updated": policy_updated,
        "scaffolded": scaffolded,
        "policy_file": str(policy_dst),
        "cme_file": str(cme_dst),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="FolioProof AU Bank Phase 4 package onboarding")
    ap.add_argument("--au-dir", default=None, help="Directory containing AU files (default: data/au_internal, fallback data/au)")
    ap.add_argument("--skip-ocr", action="store_true", help="Skip Tesseract OCR pass (manifest & CME only)")
    ap.add_argument("--proposed-inr-mn", default=None, help="Proposed investment in INR million (Decimal string)")
    ap.add_argument("--industry-group", default=None, help="Issuer industry/group name for CME lookup")
    ap.add_argument("--acquisition-price", default=None, help="Acquisition/issue price in INR")
    ap.add_argument("--update-policy-ruleset", default=None, help="Optional policy JSON path (e.g. data/policy_theme2.json) to update when all 10 clauses verify")
    ap.add_argument("--update-sme-template", default=None, help="Optional SME template JSON path to update with verified SME rule")
    ap.add_argument("--json", action="store_true", help="Print JSON summary")
    args = ap.parse_args(argv)
    res = onboard(
        Path(args.au_dir) if args.au_dir else None,
        run_ocr=not args.skip_ocr,
        proposed_inr_mn=args.proposed_inr_mn,
        industry_group=args.industry_group,
        acquisition_price=args.acquisition_price,
        update_policy_ruleset=args.update_policy_ruleset,
        update_sme_template=args.update_sme_template,
    )

    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    print(f"FolioProof AU Onboarding ({res['au_dir']})")
    print(f"  Hashed files : {res['file_count']} -> {res['manifest_json']} (+ MANIFEST.txt)")
    if res["roles"]:
        print("  Roles        :")
        for role_name, paths in sorted(res["roles"].items()):
            print(f"    - {role_name}: {', '.join(paths)}")
    if res["rhp_exact_match"]:
        print(f"  RHP checksum : EXACT MATCH ({res['rhp_exact_match']}) — already indexed")
    else:
        print("  RHP checksum : No match yet (ingest with `python -m verideal.run_demo --ingest ...`)")
    if res["ocr"]:
        print("  OCR (eng+hin):")
        for o in res["ocr"]:
            print(f"    - {o['file']} ({o['pages']}p): mean_conf={o['mean_conf']} capped={o['capped_confidence']} words={o['words']}")
    if res["price_band_check"]:
        pbc = res["price_band_check"]
        print(f"  Price-band   : {pbc['status']} ({pbc['records_count']} OCR records, {len(pbc['conflicts'])} conflicts)")
    if res["cme_loaded"]:
        c = res["cme_loaded"]
        print(f"  CME book     : {c['file']} -> {c['label']} (synthetic={c['synthetic']})")
    if res["policy_updated"]:
        p = res["policy_updated"]
        print(f"  Policy rules : {p['matched_rules']}/10 clauses mapped (verified={p['clause_references_verified']}, SME={p['sme_status']})")
    if res["scaffolded"]:
        print("  Scaffolded   :")
        for s in res["scaffolded"]:
            print(f"    - {s}")

    print("\nRun FolioProof with:")
    print(f"  macOS/Linux: export VERIDEAL_AU_DIR=\"{res['au_dir']}\" VERIDEAL_POLICY_FILE=\"{res['policy_file']}\" VERIDEAL_EXPOSURE_FILE=\"{res['cme_file']}\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
