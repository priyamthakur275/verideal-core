"""Policy-ruleset updater for AU Bank's 13-page scanned Investment Policy extract.

Hard provenance gate:
- `update_policy_from_scan` refuses any scan that is not inside `au_dir`, listed in `au_manifest.json`
  as `Role.INVESTMENT_POLICY_SCAN`, and hash-verified on disk.
- Only matched rules replace `"PENDING - Investment Policy extract"`; unmatched rules stay PENDING.
- `clause_references_verified` becomes True ONLY when all 10 mandatory rules & limits carry verified
  clause numbers and page citations from the scanned policy.
- Extracts SME IPO eligibility (`PROHIBITED`, `CONDITIONAL`, `PERMITTED`, or `PENDING`) directly from
  the scanned policy text.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from . import au_ocr
from . import au_package as pkg
from .au_package import DATA, PENDING_PREFIX, Role, policy_content_sha256, sha256_file

# Clause/section heading patterns seen in Indian bank investment policies
_CLAUSE_PATTERNS = [
    re.compile(r"\b(Clause|Section|Para(?:graph)?|Rule|Article|Sub-?clause)\s+(\d+(?:\.\d+)*(?:\([a-z0-9]+\))*)", re.I),
    re.compile(r"^\s*(\d+(?:\.\d+){1,3})\s*[:\-.)]?\s+[A-Za-z]"),
    re.compile(r"^\s*(\d+)\.\s+[A-Z][A-Za-z\s,/&-]{3,}"),
]

RULE_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "R1_CREDIT_RATING": [
        re.compile(r"credit\s+rating.*?(?:bbb|stable|outlook|investment\s+grade)", re.I),
        re.compile(r"(?:bbb-|bbb\s*-)\s*(?:or\s+higher|and\s+above|stable)", re.I),
        re.compile(r"minimum\s+external\s+rating|rating\s+requirement", re.I),
    ],
    "R2_POST_ISSUE_MCAP": [
        re.compile(r"post[- ]?issue\s+market\s+cap", re.I),
        re.compile(r"market\s+capitali[sz]ation.*?(?:2,?000|crore|cr)", re.I),
    ],
    "R3_PROFITABILITY_3Y": [
        re.compile(r"(?:profit(?:able|ability)?|pat).*?(?:preceding\s+(?:3|three)|3\s+(?:consecutive|preceding)\s+(?:financial\s+)?years)", re.I),
        re.compile(r"(?:preceding|last|past)\s+(?:3|three)\s+(?:financial\s+)?years.*?profit", re.I),
    ],
    "R4_FREE_FLOAT": [
        re.compile(r"free\s+float|public\s+shareholding.*?(?:10%|ten\s+per\s*cent)", re.I),
        re.compile(r"post[- ]?issue\s+public\s+float", re.I),
    ],
    "R5_BANK_HOLDING": [
        re.compile(r"(?:bank\s+holding|equity\s+holding|shareholding\s+of\s+the\s+bank).*?(?:1%|one\s+per\s*cent|post[- ]?issue\s+equity)", re.I),
        re.compile(r"less\s+than\s+1%.*?post[- ]?issue", re.I),
    ],
    "R6_CONCENTRATION": [
        re.compile(r"industry\s*/?\s*group.*?(?:concentration|allotment|exposure|50\s*cr|500)", re.I),
        re.compile(r"(?:sector|group)\s+(?:concentration|exposure).*?(?:50\s*cr|crore)", re.I),
    ],
    "R7_STOP_LOSS": [
        re.compile(r"stop[- ]?loss.*?(?:5%|five\s+per\s*cent|acquisition)", re.I),
        re.compile(r"(?:5%|five\s+per\s*cent)\s+stop[- ]?loss", re.I),
    ],
    "L1_ISSUER_LIMIT": [
        re.compile(r"(?:single|per)[- ]?issuer\s+(?:exposure\s+)?limit|issuer\s+prudential\s+limit", re.I),
        re.compile(r"issuer\s+limit", re.I),
    ],
    "L2_ANNUAL_IPO_LIMIT": [
        re.compile(r"annual\s+(?:ipo|primary\s+market)\s+(?:investment\s+)?limit", re.I),
    ],
    "L3_CAPITAL_MARKET_EXPOSURE": [
        re.compile(r"(?:capital\s+market\s+exposure|cme)\s+(?:ceiling|limit|cap|prudential)", re.I),
        re.compile(r"aggregate\s+cme\s+limit", re.I),
    ],
}

SME_PATTERN = re.compile(r"\b(?:sme\s+ipo|sme\s+platform|nse\s+emerge|bse\s+sme|small\s+and\s+medium\s+enterprise)\b", re.I)
_VERSION_PATTERN = re.compile(r"(?:policy\s+(?:version|ref(?:erence)?|code)|circular\s+no\.?)\s*[:\-]?\s*([A-Z0-9][A-Z0-9._/-]{2,})", re.I)


def _extract_clause_id(text: str) -> str | None:
    for rx in _CLAUSE_PATTERNS:
        m = rx.search(text)
        if m:
            if m.lastindex and m.lastindex >= 2:
                return f"{m.group(1).title()} {m.group(2)}"
            return f"Clause {m.group(1)}"
    return None


def _page_citation(clause_id: str, pdf_page: int, printed_page: str | None) -> str:
    if printed_page and printed_page != str(pdf_page):
        return f"{clause_id} (p.{pdf_page}, printed {printed_page})"
    return f"{clause_id} (p.{pdf_page})"


def _classify_sme(line: str, clause_id: str, pdf_page: int, printed_page: str | None) -> dict[str, Any]:
    low = line.lower()
    cite = _page_citation(clause_id, pdf_page, printed_page)
    if any(k in low for k in ("not eligible", "ineligible", "prohibit", "barred", "not permitted", "excluded", "disallow")):
        status, eligible = "PROHIBITED", False
    elif any(k in low for k in ("subject to", "prior approval", "conditional", "only with", "provided that", "board approval")):
        status, eligible = "CONDITIONAL", True
    elif any(k in low for k in ("eligible", "permitted", "allowed")):
        status, eligible = "PERMITTED", True
    else:
        status, eligible = "CONDITIONAL", True
    return {
        "status": status,
        "eligible": eligible,
        "policy_clause": cite,
        "pdf_page": pdf_page,
        "printed_page": printed_page,
        "evidence": line,
        "note": f"SME IPO rule per {cite} ({status}): {line}",
    }


def extract_policy_clauses(ocr_doc: au_ocr.OcrDocument, clause_map: dict | None = None) -> dict[str, Any]:
    """Scan all pages of an OCR'd Investment Policy document for clause numbers, page citations, and SME eligibility."""
    citations: dict[str, dict[str, Any]] = {}
    sme_eligibility: dict[str, Any] | None = None
    detected_version: str | None = None
    active_clause = "Section 1"

    for pg in ocr_doc.pages:
        if detected_version is None:
            vm = _VERSION_PATTERN.search(pg.text)
            if vm:
                detected_version = vm.group(1).strip(".,;:")

        lines = pg.lines
        for idx, ln in enumerate(lines):
            found_cid = _extract_clause_id(ln.text)
            if found_cid:
                active_clause = found_cid

            window = ln.text if idx + 1 >= len(lines) else f"{ln.text} {lines[idx + 1].text}"
            win_cid = _extract_clause_id(ln.text) or active_clause

            for rule_id, patterns in RULE_PATTERNS.items():
                if rule_id in citations:
                    continue
                for text_probe, ev_text in ((ln.text, ln.text), (window, window)):
                    if any(rx.search(text_probe) for rx in patterns):
                        cid = _extract_clause_id(text_probe) or win_cid
                        box = au_ocr.find_bbox(pg, ev_text, min_ratio=0.75) or au_ocr.find_bbox(pg, ln.text, min_ratio=0.75)
                        citations[rule_id] = {
                            "clause_id": cid,
                            "policy_clause": _page_citation(cid, pg.pdf_page, pg.printed_page),
                            "pdf_page": pg.pdf_page,
                            "printed_page": pg.printed_page,
                            "evidence": ev_text[:240],
                            "bbox": box["rects"] if box else [ln.bbox],
                            "ocr_confidence": str(min(au_ocr.cap_confidence(ln.conf), au_ocr.OCR_CONFIDENCE_CAP)),
                        }
                        break

            if sme_eligibility is None and SME_PATTERN.search(ln.text):
                sme_cid = _extract_clause_id(ln.text) or active_clause
                sme_eligibility = _classify_sme(ln.text, sme_cid, pg.pdf_page, pg.printed_page)

    # Optional maker/checker overrides from policy_clause_map.json (must still point to a real OCR page)
    if clause_map:
        for rule_id, ov in (clause_map.get("rules") or {}).items():
            pno = int(ov.get("pdf_page", 1))
            if not (1 <= pno <= ocr_doc.page_count):
                raise ValueError(f"clause_map {rule_id}: pdf_page {pno} out of range 1..{ocr_doc.page_count}")
            pg = ocr_doc.page(pno)
            quote = ov.get("quote") or ov.get("evidence") or ""
            if quote:
                ok, _, _ = au_ocr.quote_on_page(pg, quote, min_ratio=0.80)
                if not ok:
                    raise ValueError(f"clause_map {rule_id}: quote not found on p.{pno}")
            cid = ov["clause_id"]
            box = au_ocr.find_bbox(pg, quote, min_ratio=0.75) if quote else None
            citations[rule_id] = {
                "clause_id": cid,
                "policy_clause": _page_citation(cid, pno, pg.printed_page),
                "pdf_page": pno,
                "printed_page": pg.printed_page,
                "evidence": quote[:240],
                "bbox": box["rects"] if box else [],
                "ocr_confidence": str(pg.capped_confidence),
            }
        if "sme_eligibility" in clause_map:
            ov = clause_map["sme_eligibility"]
            pno = int(ov.get("pdf_page", 1))
            if 1 <= pno <= ocr_doc.page_count:
                pg = ocr_doc.page(pno)
                cid = ov.get("clause_id", "SME Clause")
                sme_eligibility = {
                    "status": ov.get("status", "CONDITIONAL"),
                    "eligible": ov.get("eligible"),
                    "policy_clause": _page_citation(cid, pno, pg.printed_page),
                    "pdf_page": pno,
                    "printed_page": pg.printed_page,
                    "evidence": ov.get("quote", ""),
                    "note": ov.get("note") or f"SME IPO rule per {_page_citation(cid, pno, pg.printed_page)}",
                }

    if sme_eligibility is None:
        sme_eligibility = {
            "status": "PENDING",
            "eligible": None,
            "policy_clause": "PENDING - Investment Policy extract",
            "pdf_page": None,
            "printed_page": None,
            "evidence": "",
            "note": "SME eligibility not stated in scanned Investment Policy extract; manual review required.",
        }

    return {
        "policy_version": detected_version,
        "citations": citations,
        "sme_eligibility": sme_eligibility,
    }


def update_policy_from_scan(
    policy_scan_path: str | Path,
    au_dir: str | Path | None = None,
    *,
    base_policy_path: str | Path | None = None,
    output_path: str | Path | None = None,
    target_ruleset_path: str | Path | None = None,
    target_sme_template_path: str | Path | None = None,
    clause_map: dict | None = None,
    ocr_doc: au_ocr.OcrDocument | None = None,
    policy_version: str | None = None,
) -> dict[str, Any]:
    """Update the policy JSON ruleset ONLY from a manifest-verified AU Investment Policy scan inside `au_dir`.

    Raises PermissionError if the scan fails the au_package manifest / SHA-256 verification.
    """
    resolved_dir = pkg.resolve_au_dir(au_dir)
    scan_path = Path(policy_scan_path)
    ok, why = pkg.verify_package_file(resolved_dir, scan_path, Role.INVESTMENT_POLICY_SCAN)
    if not ok:
        raise PermissionError(f"Refusing to update policy ruleset from unverified file: {why}")

    scan_sha = sha256_file(scan_path)
    if ocr_doc is None:
        ocr_doc = au_ocr.ocr_document(scan_path, lang=au_ocr.DEFAULT_LANG, cache_dir=resolved_dir / pkg.CACHE_DIRNAME)

    extracted = extract_policy_clauses(ocr_doc, clause_map=clause_map)
    citations = extracted["citations"]
    sme_elig = extracted["sme_eligibility"]

    base_path = Path(base_policy_path) if base_policy_path else (DATA / "policy_theme2.json")
    pol = copy.deepcopy(json.loads(base_path.read_text(encoding="utf-8")))

    matched_count = 0
    unmatched: list[str] = []
    for entry in pol.get("rules", []) + pol.get("limits", []):
        rid = entry["rule"]
        if rid in citations:
            entry["policy_clause"] = citations[rid]["policy_clause"]
            matched_count += 1
        else:
            entry["policy_clause"] = f"{PENDING_PREFIX} - Investment Policy extract"
            unmatched.append(rid)

    all_verified = (len(unmatched) == 0) and (matched_count == len(pol.get("rules", [])) + len(pol.get("limits", [])))
    pol["clause_references_verified"] = all_verified
    pol["policy_version"] = policy_version or extracted.get("policy_version") or f"AU-IP-{scan_sha[:8].upper()}"
    pol["policy_source"] = f"{scan_path.name} ({ocr_doc.page_count} pages, sha256 {scan_sha[:12]})"
    if all_verified:
        pol.pop("_blocker_note", None)
    else:
        pol["_blocker_note"] = f"Unmatched policy clauses still pending: {', '.join(unmatched)}"
    pol["sme_eligibility"] = sme_elig
    pol["clause_citations"] = citations
    pol["_au_provenance"] = {
        "au_dir": str(resolved_dir.resolve()),
        "policy_scan_file": scan_path.name,
        "policy_scan_sha256": scan_sha,
        "extracted_by": "au_policy_updater",
        "page_count": ocr_doc.page_count,
        "content_sha256": policy_content_sha256(pol),
    }

    out_file = Path(output_path) if output_path else (resolved_dir / "policy_au.json")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(pol, indent=2, ensure_ascii=False), encoding="utf-8")

    updated_targets: list[str] = [str(out_file)]
    if target_ruleset_path is not None and all_verified:
        tgt = Path(target_ruleset_path)
        tgt.parent.mkdir(parents=True, exist_ok=True)
        tgt.write_text(json.dumps(pol, indent=2, ensure_ascii=False), encoding="utf-8")
        updated_targets.append(str(tgt))

    if target_sme_template_path is not None and all_verified and sme_elig.get("status") != "PENDING":
        sme_path = Path(target_sme_template_path)
        sme_tpl = json.loads(sme_path.read_text(encoding="utf-8"))
        if sme_elig["status"] == "PERMITTED":
            sme_tpl["policy_note"] = None
        else:
            sme_tpl["policy_note"] = sme_elig["note"]
        sme_tpl["sme_eligibility"] = sme_elig
        sme_path.write_text(json.dumps(sme_tpl, indent=2, ensure_ascii=False), encoding="utf-8")
        updated_targets.append(str(sme_path))

    return {
        "policy": pol,
        "output_path": str(out_file),
        "updated_targets": updated_targets,
        "clause_references_verified": all_verified,
        "matched_rules": matched_count,
        "unmatched_rules": unmatched,
        "sme_eligibility": sme_elig,
        "ocr_pages": ocr_doc.page_count,
    }
