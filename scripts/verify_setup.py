"""Check a laptop is ready to run and demo FolioProof (Windows, macOS, Linux).

    python scripts/verify_setup.py            # environment checks, then the full test suite (~80 s)
    python scripts/verify_setup.py --quick    # environment checks only (a few seconds)
    python scripts/verify_setup.py --json     # machine-readable report

Exit code 0 when nothing is FAIL. WARN items do not block the demo but are explained."""
from __future__ import annotations

import argparse
import importlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PACKAGES = [("fastapi", "fastapi"), ("uvicorn", "uvicorn"), ("multipart", "python-multipart"), ("pydantic", "pydantic"),
            ("openpyxl", "openpyxl"), ("docx", "python-docx"), ("pymupdf", "pymupdf"), ("pdfplumber", "pdfplumber"),
            ("pytesseract", "pytesseract"), ("PIL", "Pillow"), ("httpx", "httpx"), ("pytest", "pytest")]
FILINGS = ["Tonbo_RHP_2026-10-10.pdf", "Tonbo_Abridged_Prospectus_2026-10.pdf", "Tonbo_Anchor_Intimation_2026-10-14.pdf"]
LICENSED = "data/confidential/Tonbo_CRISIL_Rating_Rationale_2026-08-14.html"
INSTALL = {
    "tesseract": {"Windows": "winget install UB-Mannheim.TesseractOCR  (tick 'Hindi' under additional languages), "
                             "or set VERIDEAL_TESSERACT to tesseract.exe",
                  "Darwin": "brew install tesseract tesseract-lang",
                  "Linux": "sudo apt install tesseract-ocr tesseract-ocr-hin"},
    "libreoffice": {"Windows": "winget install TheDocumentFoundation.LibreOffice  (or set VERIDEAL_SOFFICE)",
                    "Darwin": "brew install --cask libreoffice",
                    "Linux": "sudo apt install libreoffice-calc"},
}


def check(name, status, detail, fix=""):
    return {"check": name, "status": status, "detail": detail, "fix": fix}


def run_checks() -> list[dict]:
    osname = platform.system()
    out = []
    v = sys.version_info
    out.append(check("Python >= 3.10", "OK" if v >= (3, 10) else "FAIL", platform.python_version(),
                     "" if v >= (3, 10) else "Install Python 3.11+ from python.org"))
    missing = []
    for mod, pip_name in PACKAGES:
        try:
            importlib.import_module(mod)
        except Exception:
            missing.append(pip_name)
    out.append(check("Python packages", "FAIL" if missing else "OK",
                     f"missing: {', '.join(missing)}" if missing else f"{len(PACKAGES)} packages import",
                     "python -m pip install -r requirements.txt" if missing else ""))

    try:
        import shutil

        cmd = os.environ.get("VERIDEAL_TESSERACT") or shutil.which("tesseract")
        if not cmd and osname == "Windows":
            for cand in [r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                         r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"]:
                if Path(cand).exists():
                    cmd = cand
                    break
        if not cmd:
            raise FileNotFoundError("tesseract binary not on PATH")
        ver_proc = subprocess.run([cmd, "--version"], capture_output=True, text=True, check=True)
        ver = (ver_proc.stdout.splitlines() or ["unknown"])[0].strip()
        lang_proc = subprocess.run([cmd, "--list-langs"], capture_output=True, text=True, check=True)
        langs = {ln.strip() for ln in lang_proc.stdout.splitlines()[1:] if ln.strip()}
        need = {"eng", "hin"} - langs
        out.append(check("Tesseract OCR", "OK", f"{ver} at {cmd}"))
        out.append(check("OCR languages eng + hin", "FAIL" if need else "OK",
                         f"missing: {', '.join(sorted(need))}" if need else "eng, hin installed",
                         INSTALL["tesseract"].get(osname, "") if need else ""))
    except Exception as e:
        out.append(check("Tesseract OCR", "FAIL", f"not found ({type(e).__name__})", INSTALL["tesseract"].get(osname, "")))

    from verideal.recalc import find_soffice
    so = find_soffice()
    out.append(check("LibreOffice (Excel recalculation)", "OK" if so else "WARN", so or "not found",
                     "" if so else INSTALL["libreoffice"].get(osname, "") + "; without it the Excel test is skipped "
                     "and numerical accuracy is NOT_MEASURED"))

    have = [f for f in FILINGS if (ROOT / "data" / "filings" / f).exists()]
    out.append(check("Tonbo public filings", "OK" if len(have) == len(FILINGS) else "FAIL",
                     f"{len(have)}/{len(FILINGS)} in data/filings",
                     "" if len(have) == len(FILINGS) else "Re-extract folioproof-core-v4.1.zip; the filings ship inside it"))
    lic = (ROOT / LICENSED).exists()
    out.append(check("CRISIL rationale (licensed, optional)", "OK" if lic else "WARN",
                     "present" if lic else "absent: check 1 shows MANUAL_REVIEW and the rating test is skipped",
                     "" if lic else f"Copy the rationale you downloaded to {LICENSED} (never commit or share it)"))
    prov = os.environ.get("VERIDEAL_LLM_PROVIDER", "offline_stub")
    out.append(check("Narrative provider", "OK", f"{prov} (offline_stub needs no network)"))
    try:
        probe = ROOT / "out" / ".write_probe"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok")
        probe.unlink()
        out.append(check("Write access to out/", "OK", str(ROOT / "out")))
    except OSError as e:
        out.append(check("Write access to out/", "FAIL", str(e), "Unzip to a folder you own (not Program Files)"))
    return out


def run_tests() -> dict:
    t = time.perf_counter()
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ROOT,
                       capture_output=True, text=True)
    tail = [ln for ln in p.stdout.strip().splitlines() if ln.strip()][-1:] or ["no output"]
    return check("Test suite (pytest -q)", "OK" if p.returncode == 0 else "FAIL",
                 f"{tail[0]} [{time.perf_counter() - t:.0f} s]",
                 "" if p.returncode == 0 else "Run `python -m pytest -q` and read the first failure")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="FolioProof laptop readiness check")
    ap.add_argument("--quick", action="store_true", help="skip the test suite")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--who", default=os.environ.get("USERNAME") or os.environ.get("USER") or "this laptop")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    rows = run_checks()
    if not a.quick:
        rows.append(run_tests())
    worst = "FAIL" if any(r["status"] == "FAIL" for r in rows) else "WARN" if any(r["status"] == "WARN" for r in rows) else "OK"
    report = {"who": a.who, "platform": f"{platform.system()} {platform.release()}", "overall": worst,
              "seconds": round(time.perf_counter() - t0, 1), "checks": rows}
    if a.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"FolioProof setup check for {a.who} on {report['platform']}\n")
        for r in rows:
            print(f"[{r['status']:^4}] {r['check']}: {r['detail']}")
            if r["fix"]:
                print(f"       fix: {r['fix']}")
        verdict = {"OK": "READY FOR THE DEMO", "WARN": "READY, with warnings above", "FAIL": "NOT READY: fix the FAIL items"}
        print(f"\nOverall: {worst} - {verdict[worst]} ({report['seconds']} s)")
    return 1 if worst == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
