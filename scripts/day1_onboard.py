"""Day-1 (10 Dec) AU Bank package onboarding helper.

Scans data/au/ (or a custom directory), writes SHA-256 checksums to MANIFEST.txt,
verifies whether AU's Tonbo RHP matches our already-indexed checksum, scaffolds
policy_au.json and cme_2026-09-30.json if missing, and prints exact env commands.

Usage:
    python scripts/day1_onboard.py --au-dir data/au
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KNOWN_RHP_SHA256 = "85e1fde8bb467bb48ef2ef63f771bee0992ab0f916e91a63c911a036ec6533bf"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def onboard(au_dir: Path) -> dict:
    au_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(
        p for p in au_dir.rglob("*")
        if p.is_file() and p.name not in {"MANIFEST.txt", ".DS_Store"}
    )

    manifest_lines = [
        f"# FolioProof AU Bank Package Manifest (generated {datetime.now(timezone.utc).isoformat()})",
        "# sha256  size_bytes  relative_path",
    ]
    rhp_match = None
    for p in files:
        digest = sha256_file(p)
        rel = p.relative_to(au_dir)
        manifest_lines.append(f"{digest}  {p.stat().st_size}  {rel}")
        if digest == KNOWN_RHP_SHA256:
            rhp_match = str(rel)

    manifest_path = au_dir / "MANIFEST.txt"
    manifest_path.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")

    policy_dst = au_dir / "policy_au.json"
    cme_dst = au_dir / "cme_2026-09-30.json"
    scaffolded = []

    policy_src = ROOT / "data" / "policy_theme2.json"
    if not policy_dst.exists() and policy_src.exists():
        shutil.copy2(policy_src, policy_dst)
        scaffolded.append(str(policy_dst))

    cme_src = ROOT / "data" / "templates" / "au_exposure_template.json"
    if not cme_dst.exists() and cme_src.exists():
        shutil.copy2(cme_src, cme_dst)
        scaffolded.append(str(cme_dst))

    return {
        "au_dir": str(au_dir),
        "file_count": len(files),
        "manifest": str(manifest_path),
        "rhp_exact_match": rhp_match,
        "scaffolded": scaffolded,
        "policy_file": str(policy_dst),
        "cme_file": str(cme_dst),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="FolioProof Day-1 AU Bank package onboarding")
    ap.add_argument("--au-dir", default=str(ROOT / "data" / "au"), help="Directory containing AU's Dec 10 files")
    args = ap.parse_args(argv)
    res = onboard(Path(args.au_dir))

    print(f"FolioProof Day-1 Onboarding ({res['au_dir']})")
    print(f"  Hashed files : {res['file_count']} -> {res['manifest']}")
    if res["rhp_exact_match"]:
        print(f"  RHP checksum : EXACT MATCH ({res['rhp_exact_match']}) — already indexed, zero re-parse needed!")
    else:
        print("  RHP checksum : No match yet (if AU's RHP is new, ingest with `python -m verideal.run_demo --ingest ...`)")
    if res["scaffolded"]:
        print("  Scaffolded   :")
        for s in res["scaffolded"]:
            print(f"    - {s}")
    else:
        print("  Scaffolded   : policy_au.json and cme_2026-09-30.json already exist")

    print("\nNext — after both teammates verify clauses & CME numbers, run:")
    print(f"  PowerShell : $env:VERIDEAL_POLICY_FILE=\"{res['policy_file']}\"; $env:VERIDEAL_EXPOSURE_FILE=\"{res['cme_file']}\"")
    print(f"  macOS/Linux: export VERIDEAL_POLICY_FILE=\"{res['policy_file']}\" VERIDEAL_EXPOSURE_FILE=\"{res['cme_file']}\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
