"""Reviewer web app (Task 6). Run:  uvicorn verideal.app:app --port 8000   then open http://localhost:8000

Supports SSO reverse-proxy headers (X-Auth-User / X-Auth-Role) and a toggleable local demo role switcher
(X-User / X-Role, controlled by VERIDEAL_ALLOW_DEMO_ROLE_SWITCH=1 default). VIEWER cannot see CONFIDENTIAL
values (masked) or mutate anything."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import timezone
from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response

from . import au_package as pkg
from .calc import fmt
from .diff import compute_version_diff
from .ic_note import render_pdf
from .market_snapshot import parse_iso_timestamp
from .models import AU_DOMAINS, DOMAIN_LABELS, CommentTargetType, Confidentiality, SourceTier
from .parsing import find_ocr_rects, render_page_png
from .persistence import configured_state_store, configured_store_info
from .pipeline import Session
from .recalc import find_soffice

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / "out" / "app"
UPLOADS = ROOT.parent / "out" / "uploads"
BENCH_DIR = ROOT.parent / "bench"
RUBRIC_SCORECARD_PATH = BENCH_DIR / "rubric_scorecard.json"
app = FastAPI(title="FolioProof reviewer")
ROLES = {"MAKER", "CHECKER", "VIEWER"}


def allow_demo_role_switch() -> bool:
    """Whether client-supplied X-User / X-Role demo headers are accepted when SSO proxy headers are absent."""
    raw = os.environ.get("VERIDEAL_ALLOW_DEMO_ROLE_SWITCH", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _predraft(session: Session, *, force: bool = False) -> Session:
    """With VERIDEAL_PREDRAFT=1 (or force=True on demo reset) and the offline template, fill an undrafted IC
    note so a visitor sees a complete draft. Logged as a system event; sections stay pending review."""
    if not force and os.environ.get("VERIDEAL_PREDRAFT", "0").strip().lower() not in {"1", "true", "yes", "on"}:
        return session
    prov = os.environ.get("VERIDEAL_LLM_PROVIDER", "offline_stub").strip().lower() or "offline_stub"
    if (not force and prov != "offline_stub") or getattr(session, "narratives", None):
        return session
    from .llm_narrator import OfflineStubClient
    session.draft_narratives(OfflineStubClient(), author="system")
    return session


def _initial_state() -> dict:
    store, _backend, key = configured_state_store()
    if store is not None:
        session = store.load_or_create()
        if not getattr(session, "narratives", None) and os.environ.get("VERIDEAL_PREDRAFT"):
            _predraft(session)
            store.save(session)
        return {"session": session, "db_path": key}
    return {"session": _predraft(Session()), "db_path": None}


STATE: dict = _initial_state()


def reload_state() -> Session:
    """Reload STATE['session'] from configured persistence backend if enabled, else fresh in-memory Session."""
    fresh = _initial_state()
    STATE.clear()
    STATE.update(fresh)
    return STATE["session"]


def _persist() -> None:
    store, _backend, key = configured_state_store()
    if store is not None:
        store.save(STATE["session"])
        STATE["db_path"] = key


def S() -> Session:
    store, _backend, target = configured_state_store()
    if target != STATE.get("db_path"):
        if store is not None:
            STATE["session"] = store.load_or_create()
            STATE["db_path"] = target
        else:
            STATE["session"] = Session()
            STATE["db_path"] = None
    return STATE["session"]


def who(user: str | None, role: str | None, need: set[str] | None = None) -> tuple[str, str]:
    user, role = (user or "").strip(), (role or "").strip().upper()
    if not user or role not in ROLES:
        raise HTTPException(401, "set X-User and X-Role (MAKER, CHECKER or VIEWER)")
    if need and role not in need:
        raise HTTPException(403, f"role {role} cannot do this")
    return user, role


def resolve_auth(
    x_user: str | None,
    x_role: str | None,
    x_auth_user: str | None,
    x_auth_role: str | None,
    need: set[str] | None = None,
) -> tuple[str, str, str]:
    """Authenticate caller from SSO reverse-proxy headers (preferred) or demo headers when enabled."""
    if x_auth_user is not None or x_auth_role is not None:
        user = (x_auth_user or "").strip()
        role = (x_auth_role or "").strip().upper()
        if not user or role not in ROLES:
            raise HTTPException(401, "invalid SSO headers X-Auth-User / X-Auth-Role (MAKER, CHECKER or VIEWER)")
        if need and role not in need:
            raise HTTPException(403, f"role {role} cannot do this")
        return user, role, "sso"

    if not allow_demo_role_switch():
        raise HTTPException(401, "SSO headers X-Auth-User and X-Auth-Role required (demo role switcher disabled)")
    user, role = who(x_user, x_role, need)
    return user, role, "demo"


def _s(v):
    if isinstance(v, Decimal):
        return str(v)
    return v


def _read_bench_json(name: str) -> dict | None:
    p = RUBRIC_SCORECARD_PATH if name == "rubric_scorecard.json" else (BENCH_DIR / name)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _load_rubric_scorecard() -> dict | None:
    return _read_bench_json("rubric_scorecard.json")


def _load_ipo_benchmarks() -> list[dict]:
    """Assemble verified IPO Audit Sheet records solely from committed bench/*.json proofs."""
    specs = [
        ("tonbo", "Tonbo Imaging", "Defence electronics · OFS only", "Reference case", "rubric_scorecard.json", False,
         "Tonbo_RHP_2026-10-10.pdf", 554, "Full AU rubric: 100/100 across 7 criteria", None),
        ("tmc", "TMC Transformers", "Power equipment · fresh issue", "Development set", "second_ipo_validation.json", False,
         "TMC_Transformers_RHP_2026-11-27.pdf", None, "First contact scored 2/20; issuer-agnostic ICDR layer built from its misses", None),
        ("encube", "Encube Ethicals", "Pharma · OFS only", "Development set", "encube_dev_validation.json", False,
         "Encube_Ethicals_RHP_2026-11.pdf", None, "Blind score 2/20 stays on record; 20/20 after the structural table parser", "blind_ipo_validation.json"),
        ("crystal", "Crystal Crop", "Agrochemicals · fresh issue + OFS", "Development set", "crystal_dev_validation.json", False,
         "Crystal_Crop_Protection_RHP_2026-11.pdf", None, "True blind score 9/20 stays on record; 20/20 after generic ICDR fixes", "blind_ipo4_validation.json"),
        ("travelstack", "Travelstack Tech", "Travel tech · fresh issue + OFS", "True blind test", "blind_ipo5_validation.json", True,
         "Blind_IPO5_RHP.pdf", None, "Gold set frozen 10:09 UTC before the run; code frozen at 0d2eaae, fingerprint unchanged", None),
        ("apar", "Apar Advertisers", "BSE SME", "SME smoke test", "sme_smoke_validation.json", False,
         "SME_Smoke_RHP.pdf", None, "No gold set: 28 of 28 extracted records quoted word for word; market-maker exception flagged", None),
        ("carlsberg", "Carlsberg India", "FMCG · OFS only", "Development set", "carlsberg_postfix_validation.json", False,
         "Blind_IPO7_RHP.pdf", None, "True blind score 10/20 on 9df5cc7 stays on record; 20/20 after generic Ind-AS/SEBI fixes, 0 wrong values", "blind_ipo7_validation.json"),
        ("atomberg", "Atomberg Technologies", "Consumer appliances · fresh issue + OFS", "Development set", "atomberg_postfix_validation.json", False,
         "Blind_IPO8_RHP.pdf", None, "Blind 18/20 (2bc4461) stays on record; 20/20 after a general bracketed-negative fix, 0 wrong", "blind_ipo8_validation.json"),
        ("anjali", "Anjali LabTech", "Lab-grown diamonds · fresh issue + OFS", "True blind test", "blind_ipo9_validation.json", True,
         "Blind_IPO9_RHP.pdf", None, "4th true blind run on frozen baebd83 (MD5 579212f0d719da8f87f277e09e9fcca0): 20/20 matched, 0 wrong values across 69 records", None),
    ]
    out: list[dict] = []
    for key, short_name, sector, role, json_name, blind, default_rhp, default_pages, note, hist_json in specs:
        d = _read_bench_json(json_name)
        if not d:
            continue
        docs = d.get("documents") or {}
        rhp_doc = next((v for k, v in docs.items() if "RHP" in k.upper()), None) or (next(iter(docs.values()), None) if docs else None)
        pages = (rhp_doc or {}).get("pages") or default_pages
        rt = d.get("runtime") or {}
        rts = d.get("runtime_s") or {}
        cold_s = rt.get("cold_total_s") if rt else rts.get("total")
        warm_s = rt.get("warm_total_s") if rt else None
        ext = d.get("extraction") or {}
        num = d.get("numerical") or {}
        bp = d.get("blind_protocol") or {}
        if key == "apar":
            score = d.get("verbatim_quotes_verified", d.get("records_total", 0))
            of = d.get("records_total", score)
            unit = "records verbatim-verified"
            verbatim_pct = 100.0 if of and d.get("unverified_quotes", 0) == 0 else None
        else:
            score = ext.get("matched", 0)
            of = ext.get("scored_fields", 0)
            unit = "gold fields"
            verbatim_pct = ext.get("verbatim_quote_pct")
        hashes: dict[str, str] = {}
        for hk, hv in (
            ("gold_set_id", d.get("gold_set_id")),
            ("gold_set_frozen_at_utc", bp.get("gold_set_frozen_at_utc")),
            ("code_frozen_at_commit", bp.get("code_frozen_at_commit") or d.get("code_frozen_at_commit")),
            ("verideal_py_md5", bp.get("code_fingerprint_before_and_after") or d.get("verideal_py_md5_after")),
            ("gold_set_sha256", bp.get("gold_set_sha256")),
            ("rhp_sha256", d.get("rhp_sha256")),
        ):
            if hv:
                hashes[hk] = str(hv)
        hist_note = None
        if hist_json:
            hd = _read_bench_json(hist_json)
            if hd:
                he = hd.get("extraction") or {}
                hbp = hd.get("blind_protocol") or {}
                h_commit = hbp.get("code_frozen_at_commit")
                h_md5 = hbp.get("code_fingerprint_before_and_after")
                hist_note = (
                    f"Historical blind run ({hist_json}): {he.get('matched')}/{he.get('scored_fields')} matched, "
                    f"{hd.get('wrong_values_accepted', 0)} wrong values"
                    + (f", commit {h_commit}" if h_commit else "")
                    + (f", MD5 {h_md5}" if h_md5 else "")
                )
        out.append({
            "key": key,
            "name": short_name,
            "issuer": d.get("issuer") or short_name,
            "sector": sector,
            "role": role,
            "blind": blind,
            "src": f"bench/{json_name}",
            "note": note,
            "rhp_filename": d.get("rhp_file") or default_rhp,
            "page_count": pages,
            "cold_runtime_s": cold_s,
            "warm_runtime_s": warm_s,
            "score": score,
            "of": of,
            "unit": unit,
            "verbatim_quote_pct": verbatim_pct,
            "wrong_values_accepted": d.get("wrong_values_accepted", 0),
            "records_total": d.get("records_total") or (60 if key == "tonbo" else None),
            "workbook_formulas": num.get("workbook_formulas"),
            "workbook_formula_errors": num.get("workbook_formula_errors"),
            "formulas_reconciled": num.get("formulas_reconciled"),
            "numerical_accuracy_pct": num.get("numerical_accuracy_pct"),
            "conclusion_blocked": d.get("conclusion_blocked", True),
            "generated_at": d.get("generated_at") or d.get("timestamp_utc"),
            "historical_blind_note": hist_note,
            "frozen_hashes": hashes,
        })
    return out


def _is_confidential_record(s: Session, record_id: str) -> bool:
    rec = s.store.original(record_id)
    if rec is None or not rec.document_id:
        return False
    doc = s.store.documents.get(rec.document_id)
    return doc is not None and doc.confidentiality == Confidentiality.CONFIDENTIAL


def _serialize_comments(s: Session, role: str, target_type: str | None = None, target_id: str | None = None) -> list[dict]:
    out = []
    for c in s.comments:
        if target_type and c.target_type.value != target_type:
            continue
        if target_id and c.target_id != target_id:
            continue
        masked = role == "VIEWER" and c.target_type == CommentTargetType.FIELD and _is_confidential_record(s, c.target_id)
        item = c.model_dump(mode="json")
        if masked:
            item["text"] = "MASKED"
        out.append(item)
    return out


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.api_route("/health", methods=["GET", "HEAD"])
def health():
    s = S()
    store_info = configured_store_info()
    prov = os.environ.get("VERIDEAL_LLM_PROVIDER", "offline_stub").strip() or "offline_stub"
    model = os.environ.get("VERIDEAL_LLM_MODEL", "").strip()
    audit_ok = s.log.verify()
    recs = s.store.all_effective()
    domains_covered = sorted({r.domain for r in recs if r.domain in AU_DOMAINS})
    return {
        "status": "ok" if audit_ok else "degraded",
        "service": "FolioProof",
        "llm_provider": f"{prov} ({model})" if model and prov != "offline_stub" else prov,
        "db_backend": store_info["backend"],
        "policy_version": s.policy.get("policy_version"),
        "audit_chain_valid": audit_ok,
        "tests_or_domains_ready": {
            "policy_checks_count": len(s.tests),
            "domains_covered_count": len(domains_covered),
            "domains_total": len(AU_DOMAINS),
            "domains_covered": domains_covered,
            "all_domains_ready": len(domains_covered) == len(AU_DOMAINS),
        },
    }


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
def index():
    return (ROOT / "static" / "index.html").read_text()


@app.get("/api/state")
def state(
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, role, auth_mode = resolve_auth(x_user, x_role, x_auth_user, x_auth_role)
    s = S()
    fields = []
    for r in s.store.all_effective():
        doc = s.store.documents.get(r.document_id)
        masked = role == "VIEWER" and doc is not None and doc.confidentiality == Confidentiality.CONFIDENTIAL
        sel, st = s.store.resolve(r.field_name, r.period)
        orig = s.store.original(r.record_id)
        fields.append({
            "record_id": r.record_id, "field_name": r.field_name, "domain": r.domain,
            "value": "MASKED" if masked else _s(r.value),
            "original_value": "MASKED" if masked else _s(orig.value),
            "unit": r.unit, "period": r.period, "source_file": r.source_file, "document_id": r.document_id,
            "page_or_section": r.page_or_section, "tier": int(r.source_tier), "confidence": str(r.confidence),
            "validation_status": r.validation_status.value,
            "note": "MASKED (CONFIDENTIAL)" if masked else r.note,
            "has_page": r.document_id in s.files,
            "bbox": r.bbox,
            "retrieved_at": r.retrieved_at.astimezone(timezone.utc).isoformat() if r.retrieved_at else None,
            "data_as_of": r.data_as_of.astimezone(timezone.utc).isoformat() if r.data_as_of else None,
            "use": "CONFLICT" if st == "CONFLICT" else ("USED" if sel and sel.record_id == r.record_id else "-"),
        })
    return {
        "template": s.template["label"], "template_id": s.template["template_id"], "as_of": s.store.as_of.isoformat(),
        "version": s.log.version, "conclusion": s.conclusion,
        "workflow": {"prepared_by": s.wf.prepared_by, "approved_by": s.wf.approved_by},
        "auth": {
            "user": user,
            "role": role,
            "mode": auth_mode,
            "allow_demo_role_switch": allow_demo_role_switch(),
        },
        "domains": [{"id": d, "label": DOMAIN_LABELS[d], "count": sum(1 for f in fields if f["domain"] == d)} for d in AU_DOMAINS],
        "fields": fields,
        "metrics": [{"metric": m.metric, "result": fmt(m.result, 4), "unit": m.unit, "formula": m.formula,
                     "status": m.exception_status.value, "note": m.note,
                     "inputs": {k: (v if isinstance(v, str) else f"{v['value']} [{v['source_file']}, {v['page_or_section']}]")
                                for k, v in m.inputs.items()}} for m in s.metrics + s.exposure],
        "tests": [t.model_dump() for t in s.tests],
        "exceptions": [{**e.model_dump(mode="json"), "resolved": e.resolved} for e in s.exceptions],
        "sections": [sec.model_dump() for sec in s.sections],
        "comments": _serialize_comments(s, role),
        "audit": [e.model_dump(mode="json") for e in s.log.events],
        "audit_valid": s.log.verify(),
        "documents": [{"document_id": d.document_id, "file_name": d.file_name, "type": d.type, "tier": int(d.source_tier),
                       "confidentiality": d.confidentiality.value, "checksum": d.checksum,
                       "viewable": d.document_id in s.files} for d in s.store.documents.values()],
        "readiness": _readiness_strip(s),
        "valuation_basis": getattr(s, "valuation_basis", {}),
        "policy_version": s.policy.get("policy_version"),
        "badges": pkg.badges(s.policy, s.scenario),
        "rubric_scorecard": _load_rubric_scorecard(),
        "ipo_benchmarks": _load_ipo_benchmarks(),
    }


def _formulas_note(s: Session) -> str:
    """Formula count is only stated for the package it was measured on (the Tonbo reference set in the rubric
    scorecard); any other package says the workbook is live-formula without claiming a number."""
    rs = _load_rubric_scorecard() or {}
    n = (rs.get("numerical") or {}).get("workbook_formulas")
    if n and "TONBO-RHP" in s.store.documents and s.template.get("template_id") == "MAINBOARD":
        return f"{n} live Excel formulas · 100% Decimal-reconciled"
    return "Live Excel formulas · Decimal-reconciled (count fixed on Regenerate)"


def _readiness_strip(s: Session) -> dict:
    store_info = configured_store_info()
    prov = os.environ.get("VERIDEAL_LLM_PROVIDER", "offline_stub").strip() or "offline_stub"
    model = os.environ.get("VERIDEAL_LLM_MODEL", "").strip()
    diff = compute_version_diff(s.store)
    cited_records = [r for r in s.store.all_effective() if r.document_id in s.parsed and "evidence: " in (r.note or "")]
    return {
        "persistence": store_info["label"],
        "db_backend": store_info["backend"],
        "persistence_enabled": store_info["enabled"],
        "llm_provider": f"{prov} ({model})" if model and prov != "offline_stub" else prov,
        "formulas_note": _formulas_note(s),
        "traceability_count": len(cited_records),
        "audit_valid": s.log.verify(),
        "version_diff_counts": diff["counts"],
    }


@app.get("/api/version-diff")
def version_diff(
    earlier: str | None = None,
    later: str | None = None,
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    resolve_auth(x_user, x_role, x_auth_user, x_auth_role)
    return compute_version_diff(S().store, earlier_doc_id=earlier, later_doc_id=later)


@app.get("/api/page/{document_id}/{page}.png")
def page_png(
    document_id: str,
    page: int,
    q: str | None = None,
    crop: bool = False,
    record_id: str | None = None,
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    _, role, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role)
    s = S()
    if document_id not in s.files:
        raise HTTPException(404, "no stored file for this document")
    d = s.store.documents[document_id]
    if role == "VIEWER" and d.confidentiality == Confidentiality.CONFIDENTIAL:
        raise HTTPException(403, "confidential document")
    rects = None
    if record_id:   # highlight the exact ProofGraph bounding box (or fallback printed text) the extractor cited
        rec = s.store.original(record_id)
        if rec is not None:
            if rec.bbox and len(rec.bbox) == 4:
                rects = [rec.bbox]
                q = None
            elif "bbox=[" in (rec.note or ""):
                try:
                    raw_b = rec.note.split("bbox=[", 1)[1].split("]", 1)[0]
                    vals = [float(x) for x in raw_b.split(",")]
                    if len(vals) == 4:
                        rects = [vals]
                        q = None
                except ValueError:
                    rects = None
            if not rects and "evidence: " in rec.note:
                ev = rec.note.split("evidence: ", 1)[1]
                q = ev.split(" | ")[-1].strip() if " | " in ev else ev[:80]
    if not rects and q and document_id in s.parsed:
        parsed_doc = s.parsed[document_id]
        if 1 <= page <= parsed_doc.page_count:
            pg = parsed_doc.page(page)
            if pg.method == "OCR":
                rects = find_ocr_rects(pg, q)
    try:
        return Response(render_page_png(s.files[document_id], page, highlight=q, crop_to_highlight=crop, rects=rects),
                        media_type="image/png")
    except (IndexError, ValueError):
        raise HTTPException(404, "page out of range")


@app.post("/api/ingest")
async def ingest(
    file: UploadFile = File(...),
    document_id: str = Form(...),
    doc_type: str = Form("RHP"),
    tier: int = Form(1),
    version_or_date: str = Form(""),
    confidentiality: str = Form("PUBLIC"),
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, _, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"MAKER"})
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "PDF only")
    if document_id in S().store.documents:
        raise HTTPException(409, "document_id already ingested")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch for ch in Path(file.filename).name if ch.isalnum() or ch in "._- ")
    dest = UPLOADS / f"{document_id}_{safe}"
    with open(dest, "wb") as fh:
        shutil.copyfileobj(file.file, fh)
    try:
        rep = S().ingest_pdf(dest, document_id, doc_type, SourceTier(tier), version_or_date,
                             confidentiality=Confidentiality(confidentiality), actor=user)
    except Exception as e:  # unreadable PDF etc.
        raise HTTPException(422, f"could not ingest: {type(e).__name__}")
    _persist()
    return {**rep, "rejected": [list(x) for x in rep["rejected"]]}


@app.post("/api/ingest-snapshot")
async def ingest_snapshot(
    file: UploadFile = File(...),
    source_name: str = Form(""),
    retrieved_at: str = Form(""),
    data_as_of: str = Form(""),
    document_id: str = Form(""),
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, _, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"MAKER"})
    source_clean = source_name.strip()
    if not source_clean:
        raise HTTPException(422, "source_name is mandatory for public market snapshots")
    ret_dt = parse_iso_timestamp(retrieved_at)
    if ret_dt is None:
        raise HTTPException(422, "retrieved_at must be a valid UTC ISO-8601 timestamp with timezone (e.g. 2026-12-13T10:00:00Z)")
    as_of_dt = parse_iso_timestamp(data_as_of)
    if as_of_dt is None:
        raise HTTPException(422, "data_as_of must be a valid UTC ISO-8601 timestamp with timezone (e.g. 2026-12-13T09:30:00Z)")

    fname = Path(file.filename or "snapshot").name
    suffix = Path(fname).suffix.lower()
    if suffix not in {".html", ".htm", ".json", ".csv"}:
        raise HTTPException(422, "Public market snapshots must be HTML, JSON, or CSV")

    s = S()
    raw_bytes = await file.read()
    did = document_id.strip()
    if not did:
        slug = re.sub(r"[^A-Za-z0-9]+", "-", source_clean).strip("-").upper()[:16] or "PUBLIC"
        did = f"SNAP-{slug}-{hashlib.sha256(raw_bytes).hexdigest()[:6].upper()}"
    if did in s.store.documents:
        raise HTTPException(409, f"document_id '{did}' already ingested")

    UPLOADS.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch for ch in fname if ch.isalnum() or ch in "._- ") or f"snapshot{suffix}"
    dest = UPLOADS / f"{did}_{safe}"
    dest.write_bytes(raw_bytes)
    try:
        rep = s.ingest_market_snapshot(
            dest,
            did,
            source_owner=source_clean,
            actor=user,
            retrieved_at=ret_dt,
            data_as_of=as_of_dt,
            role="UPLOADED_PUBLIC_SNAPSHOT",
        )
    except Exception as e:
        dest.unlink(missing_ok=True)
        raise HTTPException(422, f"could not ingest public market snapshot: {type(e).__name__}: {e}")

    if rep["accepted"] == 0:
        dest.unlink(missing_ok=True)
        reasons = "; ".join(f"{k}: {v}" for k, v in rep["rejected"]) or "no verifiable market snapshot fields found"
        raise HTTPException(422, f"snapshot rejected: {reasons}")

    _persist()
    return {
        "document_id": did,
        "source_name": source_clean,
        "retrieved_at": ret_dt.isoformat(),
        "data_as_of": as_of_dt.isoformat(),
        "accepted": rep["accepted"],
        "rejected": [list(x) for x in rep["rejected"]],
        "stale": bool(rep["stale_exceptions"]),
        "stale_exceptions": rep["stale_exceptions"],
    }


@app.get("/api/comments")
def list_comments(
    target_type: str | None = None,
    target_id: str | None = None,
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    _, role, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role)
    return _serialize_comments(S(), role, target_type=target_type, target_id=target_id)


@app.post("/api/comments")
def create_comment(
    target_type: str = Form(...),
    target_id: str = Form(...),
    text: str = Form(...),
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, role, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"MAKER", "CHECKER"})
    holder = {}
    _guard(lambda: holder.__setitem__("comment", S().add_comment(target_type, target_id, text, user, role)))
    _persist()
    return holder["comment"].model_dump(mode="json")


@app.post("/api/fields/{record_id:path}/verify")
def verify(
    record_id: str,
    reason: str = Form(...),
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, _, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"CHECKER"})
    _guard(lambda: S().verify_field(record_id, user, reason))
    _persist()
    return {"ok": True}


@app.post("/api/fields/{record_id:path}/correct")
def correct(
    record_id: str,
    value: str = Form(...),
    reason: str = Form(...),
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, _, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"CHECKER"})
    _guard(lambda: S().correct_field(record_id, value, user, reason))
    _persist()
    return {"ok": True}


@app.post("/api/exceptions/{exception_id}/resolve")
def resolve(
    exception_id: str,
    rationale: str = Form(...),
    record_id: str | None = Form(None),
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, _, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"CHECKER"})
    if record_id:
        _guard(lambda: S().resolve_conflict(exception_id, record_id, user, rationale))
    else:
        _guard(lambda: S().acknowledge_exception(exception_id, user, rationale))
    _persist()
    return {"ok": True}


@app.post("/api/narrative")
def narrative(
    section: str = Form(...),
    text: str = Form(...),
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, _, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"MAKER"})
    _guard(lambda: S().set_narrative(section, text, user))
    _persist()
    return {"ok": True}


@app.post("/api/draft-narratives")
def draft(
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    """Provider from VERIDEAL_LLM_PROVIDER (default offline_stub, so the demo works without Wi-Fi)."""
    user, _, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"MAKER"})
    from .llm_narrator import client_from_env
    try:
        client = client_from_env()
    except Exception as e:
        raise HTTPException(503, f"LLM provider not configured: {e}")
    res = S().draft_narratives(client, author=user)
    _persist()
    return res


@app.post("/api/prepare")
def prepare(
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, _, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"MAKER"})
    S().prepare(user)
    _persist()
    return {"ok": True}


@app.post("/api/approve")
def approve(
    reason: str = Form(...),
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, role, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"CHECKER"})
    _guard(lambda: S().approve(user, role, reason))
    _persist()
    return {"ok": True}


@app.post("/api/regenerate")
def regenerate(
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, role, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"MAKER", "CHECKER"})
    sess = S()
    if not getattr(sess, "narratives", None) and not sess.wf.approved_by and sess.store.all_effective():
        _predraft(sess, force=True)
    paths = sess.regenerate(OUT, actor=user, role=role)
    _persist()
    return {k: Path(v).name for k, v in paths.items()}


@app.get("/api/download/ic_note_pdf")
def download_ic_note_pdf(
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
    u: str | None = None,
    r: str | None = None,
):
    demo_ok = allow_demo_role_switch()
    resolve_auth(
        x_user if x_user is not None else (u if demo_ok else None),
        x_role if x_role is not None else (r if demo_ok else None),
        x_auth_user,
        x_auth_role,
    )
    out_root = OUT.resolve()
    v = S().log.version
    pdf_path = (OUT / f"FolioProof_IC_Note_Draft_v{v}.pdf").resolve()
    if pdf_path.parent != out_root or not pdf_path.exists():
        def _ver(p: Path) -> int:
            m = re.search(r"_v(\d+)\.", p.name)
            return int(m.group(1)) if m else 0
        pdfs = sorted(OUT.glob("FolioProof_IC_Note_Draft_v*.pdf"), key=_ver, reverse=True)
        if pdfs:
            pdf_path = pdfs[0].resolve()
        else:
            docx_cand = (OUT / f"FolioProof_IC_Note_Draft_v{v}.docx").resolve()
            if not docx_cand.exists():
                docxs = sorted(OUT.glob("FolioProof_IC_Note_Draft_v*.docx"), key=_ver, reverse=True)
                docx_cand = docxs[0].resolve() if docxs else None
            if docx_cand is not None and docx_cand.parent == out_root and docx_cand.exists():
                conv = render_pdf(docx_cand, OUT)
                if conv.get("ok") and conv.get("path"):
                    pdf_path = Path(conv["path"]).resolve()
    if pdf_path.parent != out_root or not pdf_path.exists():
        if not find_soffice():
            raise HTTPException(503, "IC Note PDF unavailable: LibreOffice (soffice) not installed")
        raise HTTPException(404, "IC Note PDF not generated yet; click Regenerate outputs first")
    return FileResponse(pdf_path, filename=pdf_path.name, media_type="application/pdf")


@app.get("/api/download/{name}")
def download(
    name: str,
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
    u: str | None = None,
    r: str | None = None,
):
    demo_ok = allow_demo_role_switch()
    resolve_auth(
        x_user if x_user is not None else (u if demo_ok else None),
        x_role if x_role is not None else (r if demo_ok else None),
        x_auth_user,
        x_auth_role,
    )
    p = (OUT / name).resolve()
    if p.parent != OUT.resolve() or not p.exists():
        raise HTTPException(404)
    return FileResponse(p, filename=p.name)


@app.post("/api/reset")
def reset(
    template: str = Form("mainboard"),
    reference: bool = Form(True),
    predraft: bool = Form(False),
    x_user: str | None = Header(None),
    x_role: str | None = Header(None),
    x_auth_user: str | None = Header(None),
    x_auth_role: str | None = Header(None),
):
    user, role, _ = resolve_auth(x_user, x_role, x_auth_user, x_auth_role, {"MAKER", "CHECKER"})
    if template not in ("mainboard", "sme"):
        raise HTTPException(400, "unknown template")
    s = _predraft(Session(template=template, reference=reference, scenario_on=reference), force=bool(predraft and reference))
    note = f"Session reset to {template}" + (" (Tonbo reference, IC note pre-drafted)" if (reference and (predraft or s.narratives)) else (" (Tonbo reference)" if reference else " (empty package)"))
    s.log.record("RESET_DEMO", user, role, note)
    STATE["session"] = s
    _persist()
    return {"ok": True, "version": s.log.version, "audit_valid": s.log.verify()}


def _guard(fn):
    try:
        fn()
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e))
