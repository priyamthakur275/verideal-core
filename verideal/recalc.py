"""Portable LibreOffice recalculation (Windows, macOS, Linux).

openpyxl writes formulas without cached values. A headless LibreOffice conversion computes every formula into a
copy; the original workbook is never modified. Used by the Excel test and the rubric evaluator."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from openpyxl import load_workbook

CANDIDATES = [
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    "/usr/bin/soffice", "/usr/local/bin/soffice", "/opt/homebrew/bin/soffice", "/snap/bin/libreoffice",
]
ERRORS = ("#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "Err:")


def find_soffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        hit = shutil.which(name)
        if hit:
            return hit
    env = os.environ.get("VERIDEAL_SOFFICE")
    if env and Path(env).exists():
        return env
    return next((c for c in CANDIDATES if Path(c).exists()), None)


def recalc_copy(xlsx: str | Path, out_dir: str | Path | None = None, timeout: int = 120) -> dict:
    """Return {'ok', 'path' (recalculated copy), 'formulas', 'errors', 'error_cells'} or {'ok': False, 'reason'}."""
    soffice = find_soffice()
    if not soffice:
        return {"ok": False, "reason": "LibreOffice (soffice) not found; install it or set VERIDEAL_SOFFICE"}
    xlsx = Path(xlsx).resolve()
    out_dir = Path(out_dir or tempfile.mkdtemp(prefix="verideal-recalc-")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="verideal-lo-profile-")).resolve()
    cmd = [soffice, "--headless", "--norestore", f"-env:UserInstallation={profile.as_uri()}", "--calc",
           "--convert-to", "xlsx", "--outdir", str(out_dir), str(xlsx)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "reason": f"LibreOffice timed out after {timeout} s"}
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    out = out_dir / xlsx.name
    if not out.exists() or out.samefile(xlsx):
        return {"ok": False, "reason": "LibreOffice produced no recalculated copy"}
    wf, wv = load_workbook(xlsx), load_workbook(out, data_only=True)
    formulas, bad = 0, []
    for ws in wf.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    formulas += 1
                    v = wv[ws.title][c.coordinate].value
                    if v is None or (isinstance(v, str) and v.startswith(ERRORS)):
                        bad.append(f"{ws.title}!{c.coordinate}")
    return {"ok": True, "path": str(out), "formulas": formulas, "errors": len(bad), "error_cells": bad[:50]}


if __name__ == "__main__":
    import json
    print(json.dumps(recalc_copy(sys.argv[1]), indent=2))
