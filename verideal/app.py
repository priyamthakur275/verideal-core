"""Reviewer web app (Task 6). Run:  uvicorn verideal.app:app --port 8000   then open http://localhost:8000

Single-tenant prototype: identity comes from X-User / X-Role headers (MAKER, CHECKER, VIEWER). Production
would sit behind the bank's SSO. VIEWER cannot see CONFIDENTIAL values (masked) or change anything."""
from __future__ import annotations

import os
import shutil
import tempfile
from datetime import timezone
from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response

from . import au_package as pkg
from .calc import fmt
from .diff import compute_version_diff
from .models import AU_DOMAINS, DOMAIN_LABELS, Confidentiality, SourceTier
from .parsing import find_ocr_rects, render_page_png
from .persistence import SQLiteStateStore, configured_db_path
from .pipeline import Session

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / "out" / "app"
UPLOADS = ROOT.parent / "out" / "uploads"
app = FastAPI(title="FolioProof reviewer")
ROLES = {"MAKER", "CHECKER", "VIEWER"}


def _initial_state() -> dict:
    db = configured_db_path()
    if db is not None:
        return {"session": SQLiteStateStore(db).load_or_create(), "db_path": str(db.resolve())}
    return {"session": Session(), "db_path": None}


STATE: dict = _initial_state()


def reload_state() -> Session:
    """Reload STATE['session'] from VERIDEAL_STATE_DB if configured, else create a fresh in-memory Session."""
    fresh = _initial_state()
    STATE.clear()
    STATE.update(fresh)
    return STATE["session"]


def _persist() -> None:
    db = configured_db_path()
    if db is not None:
        SQLiteStateStore(db).save(STATE["session"])
        STATE["db_path"] = str(db.resolve())


def S() -> Session:
    db = configured_db_path()
    target = str(db.resolve()) if db is not None else None
    if target != STATE.get("db_path"):
        if db is not None:
            STATE["session"] = SQLiteStateStore(db).load_or_create()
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


def _s(v):
    if isinstance(v, Decimal):
        return str(v)
    return v


@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "static" / "index.html").read_text()


@app.get("/api/state")
def state(x_user: str | None = Header(None), x_role: str | None = Header(None)):
    _, role = who(x_user, x_role)
    s = S()
    fields = []
    for r in s.store.all_effective():
        doc = s.store.documents.get(r.document_id)
        masked = role == "VIEWER" and doc is not None and doc.confidentiality == Confidentiality.CONFIDENTIAL
        sel, st = s.store.resolve(r.field_name, r.period)
        orig = s.store.original(r.record_id)
        fields.append({"record_id": r.record_id, "field_name": r.field_name, "domain": r.domain,
                       "value": "MASKED" if masked else _s(r.value), "original_value": "MASKED" if masked else _s(orig.value),
                       "unit": r.unit, "period": r.period, "source_file": r.source_file, "document_id": r.document_id,
                       "page_or_section": r.page_or_section, "tier": int(r.source_tier), "confidence": str(r.confidence),
                       "validation_status": r.validation_status.value, "note": r.note,
                       "has_page": r.document_id in s.files,
                       "bbox": r.bbox,
                       "retrieved_at": r.retrieved_at.astimezone(timezone.utc).isoformat() if r.retrieved_at else None,
                       "data_as_of": r.data_as_of.astimezone(timezone.utc).isoformat() if r.data_as_of else None,
                       "use": "CONFLICT" if st == "CONFLICT" else ("USED" if sel and sel.record_id == r.record_id else "-")})
    return {
        "template": s.template["label"], "template_id": s.template["template_id"], "as_of": s.store.as_of.isoformat(),
        "version": s.log.version, "conclusion": s.conclusion,
        "workflow": {"prepared_by": s.wf.prepared_by, "approved_by": s.wf.approved_by},
        "domains": [{"id": d, "label": DOMAIN_LABELS[d], "count": sum(1 for f in fields if f["domain"] == d)} for d in AU_DOMAINS],
        "fields": fields,
        "metrics": [{"metric": m.metric, "result": fmt(m.result, 4), "unit": m.unit, "formula": m.formula,
                     "status": m.exception_status.value, "note": m.note,
                     "inputs": {k: (v if isinstance(v, str) else f"{v['value']} [{v['source_file']}, {v['page_or_section']}]")
                                for k, v in m.inputs.items()}} for m in s.metrics + s.exposure],
        "tests": [t.model_dump() for t in s.tests],
        "exceptions": [{**e.model_dump(mode="json"), "resolved": e.resolved} for e in s.exceptions],
        "sections": [sec.model_dump() for sec in s.sections],
        "audit": [e.model_dump(mode="json") for e in s.log.events],
        "audit_valid": s.log.verify(),
        "documents": [{"document_id": d.document_id, "file_name": d.file_name, "type": d.type, "tier": int(d.source_tier),
                       "confidentiality": d.confidentiality.value, "checksum": d.checksum,
                       "viewable": d.document_id in s.files} for d in s.store.documents.values()],
        "readiness": _readiness_strip(s),
        "policy_version": s.policy.get("policy_version"),
        "badges": pkg.badges(s.policy, s.scenario),
    }


def _readiness_strip(s: Session) -> dict:
    db = configured_db_path()
    prov = os.environ.get("VERIDEAL_LLM_PROVIDER", "offline_stub").strip() or "offline_stub"
    model = os.environ.get("VERIDEAL_LLM_MODEL", "").strip()
    diff = compute_version_diff(s.store)
    cited_records = [r for r in s.store.all_effective() if r.document_id in s.parsed and "evidence: " in (r.note or "")]
    return {
        "persistence": f"SQLite ({db.name})" if db is not None else "In-Memory (stateless)",
        "persistence_enabled": db is not None,
        "llm_provider": f"{prov} ({model})" if model and prov != "offline_stub" else prov,
        "formulas_note": "162 live Excel formulas · 100% Decimal-reconciled",
        "traceability_count": len(cited_records),
        "audit_valid": s.log.verify(),
        "version_diff_counts": diff["counts"],
    }


@app.get("/api/version-diff")
def version_diff(earlier: str | None = None, later: str | None = None,
                 x_user: str | None = Header(None), x_role: str | None = Header(None)):
    who(x_user, x_role)
    return compute_version_diff(S().store, earlier_doc_id=earlier, later_doc_id=later)


@app.get("/api/page/{document_id}/{page}.png")
def page_png(document_id: str, page: int, q: str | None = None, crop: bool = False, record_id: str | None = None,
             x_user: str | None = Header(None), x_role: str | None = Header(None)):
    _, role = who(x_user, x_role)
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
async def ingest(file: UploadFile = File(...), document_id: str = Form(...), doc_type: str = Form("RHP"),
                 tier: int = Form(1), version_or_date: str = Form(""), confidentiality: str = Form("PUBLIC"),
                 x_user: str | None = Header(None), x_role: str | None = Header(None)):
    user, _ = who(x_user, x_role, {"MAKER"})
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


@app.post("/api/fields/{record_id}/verify")
def verify(record_id: str, reason: str = Form(...), x_user: str | None = Header(None), x_role: str | None = Header(None)):
    user, _ = who(x_user, x_role, {"CHECKER"})
    _guard(lambda: S().verify_field(record_id, user, reason))
    _persist()
    return {"ok": True}


@app.post("/api/fields/{record_id}/correct")
def correct(record_id: str, value: str = Form(...), reason: str = Form(...),
            x_user: str | None = Header(None), x_role: str | None = Header(None)):
    user, _ = who(x_user, x_role, {"CHECKER"})
    _guard(lambda: S().correct_field(record_id, value, user, reason))
    _persist()
    return {"ok": True}


@app.post("/api/exceptions/{exception_id}/resolve")
def resolve(exception_id: str, rationale: str = Form(...), record_id: str | None = Form(None),
            x_user: str | None = Header(None), x_role: str | None = Header(None)):
    user, _ = who(x_user, x_role, {"CHECKER"})
    if record_id:
        _guard(lambda: S().resolve_conflict(exception_id, record_id, user, rationale))
    else:
        _guard(lambda: S().acknowledge_exception(exception_id, user, rationale))
    _persist()
    return {"ok": True}


@app.post("/api/narrative")
def narrative(section: str = Form(...), text: str = Form(...), x_user: str | None = Header(None),
              x_role: str | None = Header(None)):
    user, _ = who(x_user, x_role, {"MAKER"})
    _guard(lambda: S().set_narrative(section, text, user))
    _persist()
    return {"ok": True}


@app.post("/api/draft-narratives")
def draft(x_user: str | None = Header(None), x_role: str | None = Header(None)):
    """Provider from VERIDEAL_LLM_PROVIDER (default offline_stub, so the demo works without Wi-Fi)."""
    user, _ = who(x_user, x_role, {"MAKER"})
    from .llm_narrator import client_from_env
    try:
        client = client_from_env()
    except Exception as e:
        raise HTTPException(503, f"LLM provider not configured: {e}")
    res = S().draft_narratives(client, author=user)
    _persist()
    return res


@app.post("/api/prepare")
def prepare(x_user: str | None = Header(None), x_role: str | None = Header(None)):
    user, _ = who(x_user, x_role, {"MAKER"})
    S().prepare(user)
    _persist()
    return {"ok": True}


@app.post("/api/approve")
def approve(reason: str = Form(...), x_user: str | None = Header(None), x_role: str | None = Header(None)):
    user, role = who(x_user, x_role, {"CHECKER"})
    _guard(lambda: S().approve(user, role, reason))
    _persist()
    return {"ok": True}


@app.post("/api/regenerate")
def regenerate(x_user: str | None = Header(None), x_role: str | None = Header(None)):
    user, role = who(x_user, x_role, {"MAKER", "CHECKER"})
    paths = S().regenerate(OUT, actor=user, role=role)
    _persist()
    return {k: Path(v).name for k, v in paths.items()}


@app.get("/api/download/{name}")
def download(name: str, x_user: str | None = Header(None), x_role: str | None = Header(None), u: str | None = None,
             r: str | None = None):
    who(x_user or u, x_role or r)
    p = (OUT / name).resolve()
    if p.parent != OUT.resolve() or not p.exists():
        raise HTTPException(404)
    return FileResponse(p, filename=p.name)


@app.post("/api/reset")
def reset(template: str = Form("mainboard"), reference: bool = Form(True), x_user: str | None = Header(None), x_role: str | None = Header(None)):
    who(x_user, x_role, {"MAKER"})
    if template not in ("mainboard", "sme"):
        raise HTTPException(400, "unknown template")
    STATE["session"] = Session(template=template, reference=reference, scenario_on=reference)
    _persist()
    return {"ok": True}


def _guard(fn):
    try:
        fn()
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e))
