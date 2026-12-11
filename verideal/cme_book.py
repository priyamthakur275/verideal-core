"""Deterministic Python Decimal loader for AU Bank's 30-Sep-2026 CME / exposure book.

Supports CSV, XLSX/XLSM, and PDF tables (digital pdfplumber tables or scanned OCR lines).
All amounts are converted to INR million using Decimal arithmetic only (never float).
Provenance is gated through verideal.au_package: SYNTHETIC tags retire ONLY when the file sits
inside the AU package directory, matches its au_manifest.json SHA-256 as Role.CME_EXPOSURE_BOOK,
and supplies complete issuer, annual IPO, CME, industry/group, and proposed-investment figures.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import openpyxl
import pdfplumber

from . import au_package as pkg
from .au_package import EXPECTED_CME_AS_ON, Provenance, ProvenanceStamp, Role, cme_content_sha256, sha256_file

INDUSTRY_GROUP_CAP_INR_MN = Decimal("500")     # Rs 50 crore Task 4 cap

_UNIT_MULT = {
    "inr_cr": Decimal("10"),
    "inr_crore": Decimal("10"),
    "cr": Decimal("10"),
    "crore": Decimal("10"),
    "crores": Decimal("10"),
    "inr_mn": Decimal("1"),
    "inr_million": Decimal("1"),
    "mn": Decimal("1"),
    "million": Decimal("1"),
    "millions": Decimal("1"),
    "inr_lakh": Decimal("0.1"),
    "lakh": Decimal("0.1"),
    "lakhs": Decimal("0.1"),
    "inr": Decimal("0.000001"),
}

_DATE_RXS = [
    (re.compile(r"(20\d\d)[-/](\d{1,2})[-/](\d{1,2})"),
     lambda m: f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}"),
    (re.compile(r"(\d{1,2})[-/ ](jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-/ ,]*(20\d\d)", re.I),
     lambda m: f"{m[3]}-{['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'].index(m[2].lower()[:3]) + 1:02d}-{int(m[1]):02d}"),
    (re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.](20\d\d)"),
     lambda m: f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"),
]


def _detect_unit(text: str, default: str = "INR_mn") -> Decimal:
    t = (text or "").lower()
    if re.search(r"\b(?:rs\.?|inr)?\s*(?:in\s+)?(?:crores?|cr\.?)\b", t) or "inr_cr" in t:
        return Decimal("10")
    if re.search(r"\b(?:rs\.?|inr)?\s*(?:in\s+)?(?:lakhs?|lac)\b", t) or "inr_lakh" in t:
        return Decimal("0.1")
    if re.search(r"\b(?:rs\.?|inr)?\s*(?:in\s+)?(?:millions?|mn)\b", t) or "inr_mn" in t:
        return Decimal("1")
    return _UNIT_MULT.get(default.lower(), Decimal("1"))


def _parse_decimal(raw: Any) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, Decimal):
        return raw
    if isinstance(raw, (int, float)):
        return Decimal(str(raw))
    s = str(raw).strip()
    if not s or s.lower() in {"-", "na", "n/a", "nil", "none", "null", "tbd"}:
        return None
    s = re.sub(r"(?:rs\.?|inr|₹|,|\s)", "", s, flags=re.I)
    s = re.sub(r"(?:cr(?:ore)?s?|mn|millions?|lakhs?)$", "", s, flags=re.I)
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _parse_amount_mn(raw: Any, row_mult: Decimal) -> Decimal | None:
    """Parse cell into INR million. Explicit unit suffix on the cell overrides row_mult."""
    if raw is None or isinstance(raw, bool):
        return None
    s = str(raw).strip()
    val = _parse_decimal(raw)
    if val is None:
        return None
    if re.search(r"\b(?:crores?|cr\.?)\b", s, re.I):
        return val * Decimal("10")
    if re.search(r"\b(?:lakhs?|lac)\b", s, re.I):
        return val * Decimal("0.1")
    if re.search(r"\b(?:millions?|mn)\b", s, re.I):
        return val
    return val * row_mult


def _parse_date(raw: Any) -> str | None:
    s = str(raw or "").strip()
    for rx, fmt_fn in _DATE_RXS:
        m = rx.search(s)
        if m:
            try:
                return datetime.strptime(fmt_fn(m), "%Y-%m-%d").date().isoformat()
            except ValueError:
                continue
    return None


@dataclass
class LimitLine:
    key: str                               # issuer | annual_ipo | cme | industry_group
    label: str
    limit_inr_mn: Decimal
    utilised_inr_mn: Decimal
    available_headroom_inr_mn: Decimal     # limit - utilised (pre-investment)
    after_inr_mn: Decimal | None = None
    headroom_after_inr_mn: Decimal | None = None
    utilisation_after_pct: Decimal | None = None
    source_location: str = ""


@dataclass
class CmeBookResult:
    source_file: str
    source_format: str                     # csv | xlsx | pdf
    sha256: str
    as_on_date: str | None
    proposed_investment_inr_mn: Decimal | None
    acquisition_price_inr: Decimal | None
    industry_group: str | None
    limits: dict[str, LimitLine] = field(default_factory=dict)
    industry_groups: dict[str, Decimal] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return (
            all(k in self.limits for k in ("issuer", "annual_ipo", "cme", "industry_group"))
            and self.proposed_investment_inr_mn is not None
        )


def _extract_tables_from_csv(path: Path) -> list[tuple[str, list[list[str]]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = [[c.strip() for c in row] for row in csv.reader(fh) if any(c.strip() for c in row)]
    return [("csv", rows)]


def _extract_tables_from_xlsx(path: Path) -> list[tuple[str, list[list[str]]]]:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    tables: list[tuple[str, list[list[str]]]] = []
    try:
        for name in wb.sheetnames:
            ws = wb[name]
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells = [str(c).strip() if c is not None else "" for c in row]
                if any(cells):
                    rows.append(cells)
            if rows:
                tables.append((f"sheet:{name}", rows))
    finally:
        wb.close()
    return tables


def _split_pdf_text_line(ln: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"\s{2,}|\t|\|", ln.strip()) if p.strip()]
    if len(parts) >= 2:
        return parts
    # Gridless PDF tables where pdfplumber extract_text() collapses column gaps to a single space
    m = re.match(r"^(.+?)\s+([0-9][0-9,]*(?:\.[0-9]+)?|\([0-9,.]+\))\s+([0-9][0-9,]*(?:\.[0-9]+)?|\([0-9,.]+\))(?:\s+([0-9][0-9,]*(?:\.[0-9]+)?|\([0-9,.]+\)))?$",
                 ln.strip())
    if m:
        return [g.strip() for g in m.groups() if g]
    return parts


def _extract_tables_from_pdf(path: Path) -> list[tuple[str, list[list[str]]]]:
    tables: list[tuple[str, list[list[str]]]] = []
    with pdfplumber.open(path) as plumb:
        for idx, page in enumerate(plumb.pages, 1):
            for t_idx, tbl in enumerate(page.extract_tables() or [], 1):
                rows = [[(c or "").strip() for c in row] for row in tbl if row and any((c or "").strip() for c in row)]
                if rows:
                    tables.append((f"p.{idx}:table{t_idx}", rows))
            txt = page.extract_text() or ""
            if txt.strip():
                lines = [_split_pdf_text_line(ln) for ln in txt.splitlines() if ln.strip()]
                lines = [row for row in lines if row]
                if lines:
                    tables.append((f"p.{idx}:text", lines))
    if not tables:
        from .au_ocr import ocr_document
        ocr_doc = ocr_document(path)
        for pg in ocr_doc.pages:
            rows = [_split_pdf_text_line(ln.text) for ln in pg.lines]
            rows = [row for row in rows if row]
            if rows:
                tables.append((f"p.{pg.pdf_page}:ocr", rows))
    return tables


def _classify_limit_row(label: str) -> str | None:
    t = re.sub(r"[^a-z0-9]+", " ", (label or "").lower()).strip()
    if not t:
        return None
    if any(k in t for k in ("proposed investment", "proposed allotment", "deal size", "acquisition price",
                            "industry group name", "as on")):
        return None
    if "annual" in t and ("ipo" in t or "primary" in t or "limit" in t):
        return "annual_ipo"
    if any(k in t for k in ("capital market exposure", "aggregate cme", "total cme", "cme limit")) or t == "cme":
        return "cme"
    if any(k in t for k in ("industry", "group concentration", "sector concentration", "sector exposure",
                            "group exposure")):
        return "industry_group"
    if "issuer" in t and ("limit" in t or "single" in t or "exposure" in t or t == "issuer"):
        return "issuer"
    return None


def _detect_columns(rows: list[list[str]]) -> tuple[int, dict[str, int], Decimal]:
    """Locate header row (if present), column indices, and table-wide unit multiplier."""
    table_mult = Decimal("1")
    for row in rows[:5]:
        joined = " ".join(row)
        m = _detect_unit(joined, default="__none__")
        if re.search(r"\b(?:crores?|cr\.?|lakhs?|millions?|mn)\b", joined, re.I):
            table_mult = m
            break

    for r_idx, row in enumerate(rows[:6]):
        if len(row) < 2:
            continue
        cols: dict[str, int] = {}
        for c_idx, cell in enumerate(row):
            h = cell.lower()
            if not h:
                continue
            if "label" not in cols and any(k in h for k in ("category", "limit name", "particular", "metric",
                                                           "exposure type", "item", "head", "limit")):
                # Avoid treating "Limit (Rs mn)" as the label column
                if not ("(" in h and any(u in h for u in ("rs", "inr", "cr", "mn", "lakh"))):
                    cols["label"] = c_idx
                    continue
            if "limit" not in cols and any(k in h for k in ("sanctioned", "ceiling", "max", "cap")) or (
                    "limit" not in cols and "limit" in h and "(" in h):
                cols["limit"] = c_idx
            elif "limit" not in cols and h.strip() in {"limit", "policy limit", "prudential limit"}:
                cols["limit"] = c_idx
            elif "utilised" not in cols and any(k in h for k in ("utilised", "utilized", "existing", "used",
                                                                 "outstanding", "drawn")):
                cols["utilised"] = c_idx
            elif "headroom" not in cols and any(k in h for k in ("headroom", "available", "balance", "unutilised")):
                cols["headroom"] = c_idx
            elif "unit" not in cols and h.strip() in {"unit", "units", "currency", "denomination"}:
                cols["unit"] = c_idx
        if "limit" in cols or "utilised" in cols:
            cols.setdefault("label", 0)
            if cols["label"] == cols.get("limit"):
                continue
            return r_idx + 1, cols, table_mult
    return 0, {"label": 0, "limit": 1, "utilised": 2}, table_mult


def load_cme_book(path: str | Path, *, proposed_investment_inr_mn: str | Decimal | None = None,
                  industry_group: str | None = None, acquisition_price_inr: str | Decimal | None = None,
                  default_unit: str = "INR_mn") -> CmeBookResult:
    """Parse an AU CME / exposure book (CSV, XLSX, or PDF) using Decimal arithmetic only."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".csv":
        fmt, tables = "csv", _extract_tables_from_csv(path)
    elif ext in {".xlsx", ".xlsm"}:
        fmt, tables = "xlsx", _extract_tables_from_xlsx(path)
    elif ext == ".pdf":
        fmt, tables = "pdf", _extract_tables_from_pdf(path)
    else:
        raise ValueError(f"Unsupported CME book format: {path.suffix}")

    digest = sha256_file(path)
    as_on: str | None = _parse_date(path.name)
    prop = _parse_decimal(proposed_investment_inr_mn)
    acq = _parse_decimal(acquisition_price_inr)
    ind_grp = industry_group
    limits: dict[str, LimitLine] = {}
    sector_exposures: dict[str, Decimal] = {}
    warnings: list[str] = []

    default_mult = _detect_unit("", default=default_unit)

    for loc, rows in tables:
        # Scan top lines/cells for as-on date and unit notes
        for row in rows[:5]:
            joined = " ".join(row)
            if as_on is None or "as on" in joined.lower() or "as at" in joined.lower():
                d = _parse_date(joined)
                if d:
                    as_on = d

        start_row, cols, tbl_mult = _detect_columns(rows)
        if tbl_mult == Decimal("1") and default_mult != Decimal("1"):
            tbl_mult = default_mult

        # Derive per-column unit overrides from header cells if present
        col_mults: dict[str, Decimal] = {}
        if start_row > 0:
            hdr = rows[start_row - 1]
            for ck in ("limit", "utilised", "headroom"):
                ci = cols.get(ck)
                if ci is not None and ci < len(hdr) and re.search(r"\b(?:crores?|cr\.?|lakhs?|millions?|mn)\b", hdr[ci], re.I):
                    col_mults[ck] = _detect_unit(hdr[ci])

        for r_idx, row in enumerate(rows):
            if r_idx < start_row:
                # Still inspect 2-cell metadata rows in header area
                if len(row) >= 2:
                    k_low = row[0].lower()
                    if ("as on" in k_low or "as at" in k_low or "date" in k_low) and _parse_date(row[1]):
                        as_on = _parse_date(row[1])
                continue
            l_idx = cols.get("label", 0)
            if l_idx >= len(row):
                continue
            label = row[l_idx]
            low = label.lower()

            row_mult = tbl_mult
            u_idx = cols.get("unit")
            if u_idx is not None and u_idx < len(row) and row[u_idx]:
                row_mult = _detect_unit(row[u_idx], default=default_unit)

            # Metadata key-value rows
            if any(k in low for k in ("proposed investment", "proposed allotment", "proposed_investment")):
                v = _parse_amount_mn(row[1] if len(row) > 1 else None, row_mult)
                if prop is None and v is not None:
                    prop = v
                continue
            if "acquisition price" in low or "issue price" in low:
                v = _parse_decimal(row[1] if len(row) > 1 else None)
                if acq is None and v is not None:
                    acq = v
                continue
            if low.strip() in {"industry group", "sector", "industry / group"} and len(row) > 1 and row[1]:
                if ind_grp is None:
                    ind_grp = row[1].strip()
                continue
            if ("as on" in low or "as at" in low) and len(row) > 1 and _parse_date(row[1]):
                as_on = _parse_date(row[1])
                continue

            key = _classify_limit_row(label)
            lim_i = cols.get("limit", 1)
            use_i = cols.get("utilised", 2)
            hd_i = cols.get("headroom")

            lim_v = _parse_amount_mn(row[lim_i], col_mults.get("limit", row_mult)) if lim_i < len(row) else None
            use_v = _parse_amount_mn(row[use_i], col_mults.get("utilised", row_mult)) if use_i < len(row) else None
            hd_v = _parse_amount_mn(row[hd_i], col_mults.get("headroom", row_mult)) if (hd_i is not None and hd_i < len(row)) else None

            if key is None:
                # Named sector row, e.g. "Defence electronics | 500 | 450"
                if use_v is not None and (lim_v is None or lim_v == INDUSTRY_GROUP_CAP_INR_MN):
                    sector_exposures[label.strip()] = use_v
                elif len(row) >= 2 and _parse_amount_mn(row[1], row_mult) is not None and "total" not in low:
                    # Two-column sector exposure table ("Defence electronics | 120")
                    v = _parse_amount_mn(row[1], row_mult)
                    if v is not None:
                        sector_exposures[label.strip()] = v
                continue

            if key == "industry_group" and lim_v is None:
                lim_v = INDUSTRY_GROUP_CAP_INR_MN
            if use_v is None and lim_v is not None and hd_v is not None:
                use_v = lim_v - hd_v
            if lim_v is None or use_v is None:
                continue

            avail = lim_v - use_v
            limits[key] = LimitLine(
                key=key, label=label, limit_inr_mn=lim_v, utilised_inr_mn=use_v,
                available_headroom_inr_mn=avail, source_location=f"{loc} row {r_idx + 1}",
            )

    # Match named industry group if industry_group wasn't a dedicated summary row
    if "industry_group" not in limits and ind_grp:
        matched = next((v for k, v in sector_exposures.items() if k.lower() == ind_grp.lower()), None)
        if matched is not None:
            limits["industry_group"] = LimitLine(
                key="industry_group", label=f"Industry/group ({ind_grp})",
                limit_inr_mn=INDUSTRY_GROUP_CAP_INR_MN, utilised_inr_mn=matched,
                available_headroom_inr_mn=INDUSTRY_GROUP_CAP_INR_MN - matched,
                source_location="sector exposure table",
            )

    if prop is not None:
        for line in limits.values():
            line.after_inr_mn = line.utilised_inr_mn + prop
            line.headroom_after_inr_mn = line.limit_inr_mn - line.after_inr_mn
            if line.limit_inr_mn > 0:
                line.utilisation_after_pct = (line.after_inr_mn / line.limit_inr_mn) * Decimal("100")

    if as_on and as_on != EXPECTED_CME_AS_ON:
        warnings.append(f"CME book date {as_on} differs from expected {EXPECTED_CME_AS_ON}")
    missing = [k for k in ("issuer", "annual_ipo", "cme", "industry_group") if k not in limits]
    if missing:
        warnings.append(f"Missing CME rows: {', '.join(missing)}")
    if prop is None:
        warnings.append("Proposed investment amount not provided")

    return CmeBookResult(
        source_file=path.name, source_format=fmt, sha256=digest, as_on_date=as_on,
        proposed_investment_inr_mn=prop, acquisition_price_inr=acq, industry_group=ind_grp,
        limits=limits, industry_groups=sector_exposures, warnings=warnings,
    )


def _dec_str(d: Decimal | None) -> str | None:
    if d is None:
        return None
    s = format(d, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def load_cme_scenario(path: str | Path, *, au_dir: str | Path | None = None,
                      proposed_investment_inr_mn: str | Decimal | None = None,
                      industry_group: str | None = None, acquisition_price_inr: str | Decimal | None = None,
                      reviewed_by: str | None = None, default_unit: str = "INR_mn") -> dict:
    """Load an AU CME book (CSV/XLSX/PDF) into the exposure scenario dict consumed by verideal.policy.evaluate.

    SYNTHETIC badge retires (synthetic=False + Provenance.AU_PACKAGE_VERIFIED) ONLY when:
      1. `path` verifies inside `au_dir` against `au_manifest.json` as Role.CME_EXPOSURE_BOOK; AND
      2. All 4 exposure lines + proposed_investment_inr_mn are present as valid Decimals.
    """
    path = Path(path)
    resolved_dir = pkg.resolve_au_dir(au_dir)
    ok_pkg, why_pkg = pkg.verify_package_file(resolved_dir, path, Role.CME_EXPOSURE_BOOK)
    book = load_cme_book(
        path, proposed_investment_inr_mn=proposed_investment_inr_mn,
        industry_group=industry_group, acquisition_price_inr=acquisition_price_inr,
        default_unit=default_unit,
    )

    ex: dict[str, Any] = {
        "industry_group_existing_inr_mn": (
            _dec_str(book.limits["industry_group"].utilised_inr_mn) if "industry_group" in book.limits else None
        ),
    }
    for k in ("issuer", "annual_ipo", "cme"):
        if k in book.limits:
            ex[k] = {
                "limit_inr_mn": _dec_str(book.limits[k].limit_inr_mn),
                "utilised_inr_mn": _dec_str(book.limits[k].utilised_inr_mn),
            }
        else:
            ex[k] = {"limit_inr_mn": None, "utilised_inr_mn": None}

    as_on = book.as_on_date or EXPECTED_CME_AS_ON
    verified_real = ok_pkg and book.complete
    scenario: dict[str, Any] = {
        "synthetic": not verified_real,
        "label": f"AU-CME-{as_on}" if verified_real else f"UNVERIFIED-CME-{as_on}",
        "source_document": f"{book.source_file} ({book.source_format.upper()}, sha256 {book.sha256[:12]})",
        "reviewed_by": reviewed_by,
        "proposed_investment_inr_mn": _dec_str(book.proposed_investment_inr_mn),
        "acquisition_price_inr": _dec_str(book.acquisition_price_inr),
        "industry_group": book.industry_group or "Unspecified industry group",
        "cme_summary_as_on": as_on,
        "exposures": ex,
        "credit_rating": None,
        "free_float_post_issue_pct": None,
        "warnings": list(book.warnings) + ([] if ok_pkg else [why_pkg]),
    }
    if verified_real:
        scenario["_au_cme_provenance"] = {
            "au_dir": str(resolved_dir.resolve()),
            "source_file": book.source_file,
            "source_format": book.source_format,
            "cme_book_sha256": book.sha256,
            "content_sha256": cme_content_sha256(scenario),
        }
        scenario["_au_provenance"] = ProvenanceStamp(
            Provenance.AU_PACKAGE_VERIFIED, book.source_file, book.sha256, why_pkg
        )
    else:
        reason = why_pkg if not ok_pkg else "; ".join(book.warnings)
        scenario["_au_provenance"] = ProvenanceStamp(
            Provenance.SYNTHETIC, book.source_file, book.sha256, f"CME inputs not verified: {reason}"
        )
    return scenario


def write_cme_json(scenario: dict, dst: str | Path) -> Path:
    dst = Path(dst)
    serialisable = {k: v for k, v in scenario.items() if not isinstance(v, ProvenanceStamp)}
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(serialisable, indent=2, ensure_ascii=False), encoding="utf-8")
    return dst
