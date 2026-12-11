"""Opt-in SQLite state persistence for FolioProof reviewer sessions (Task 6 hardening).

Enabled ONLY when the environment variable `VERIDEAL_STATE_DB` points to a SQLite database path.
When `VERIDEAL_STATE_DB` is unset or empty (the default), `verideal.app` stays purely in-memory
so existing tests and stateless rehearsals remain untouched.

Persisted tables:
  - session_meta          : template, reference/scenario flags, as_of, workflow prepared/approved, audit version
  - extra_documents       : dynamically ingested DocumentRecords + ExtractedFieldRecords + local PDF path
  - reviewer_overlays     : non-destructive field verifications & corrections (source records stay immutable)
  - conflict_selections   : reviewer-selected source record per (field_name, period)
  - exception_resolutions : conflict & exception rationales, selected values, actors, timestamps
  - narratives            : drafted or reviewer-edited IC Note section narratives
  - audit_events          : ordered SHA-256 hash-chained AuditEvents
"""
from __future__ import annotations

import dataclasses
import json
import os
import sqlite3
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .anchor import Allocation
from .models import AuditEvent, DocumentRecord, ExtractedFieldRecord, ValidationStatus
from .parsing import parse_pdf
from .pipeline import Session

ENV_VAR = "VERIDEAL_STATE_DB"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS session_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS extra_documents (
    seq          INTEGER PRIMARY KEY,
    document_id  TEXT UNIQUE NOT NULL,
    doc_json     TEXT NOT NULL,
    records_json TEXT NOT NULL,
    file_path    TEXT
);

CREATE TABLE IF NOT EXISTS reviewer_overlays (
    record_id  TEXT PRIMARY KEY,
    value_text TEXT,
    value_type TEXT NOT NULL,
    status     TEXT NOT NULL,
    reviewer   TEXT NOT NULL,
    rationale  TEXT NOT NULL,
    version    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS conflict_selections (
    field_name TEXT NOT NULL,
    period     TEXT NOT NULL,
    record_id  TEXT NOT NULL,
    PRIMARY KEY (field_name, period)
);

CREATE TABLE IF NOT EXISTS exception_resolutions (
    exception_id    TEXT PRIMARY KEY,
    selected_value  TEXT NOT NULL,
    rationale       TEXT NOT NULL,
    selected_source TEXT NOT NULL,
    resolved_by     TEXT NOT NULL,
    resolved_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS narratives (
    section_name   TEXT PRIMARY KEY,
    narrative_text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    seq                   INTEGER PRIMARY KEY,
    version               INTEGER NOT NULL,
    timestamp             TEXT NOT NULL,
    user_or_system_action TEXT NOT NULL,
    actor                 TEXT NOT NULL,
    role                  TEXT NOT NULL,
    source_file           TEXT,
    page_or_section       TEXT,
    before_value          TEXT,
    after_value           TEXT,
    reason                TEXT NOT NULL,
    prev_hash             TEXT NOT NULL,
    hash                  TEXT NOT NULL
);
"""


def configured_db_path() -> Path | None:
    """Return the configured SQLite path if `VERIDEAL_STATE_DB` is set, else None."""
    raw = os.environ.get(ENV_VAR, "").strip()
    return Path(raw) if raw else None


def _encode_value(val) -> tuple[str | None, str]:
    if val is None:
        return None, "none"
    if isinstance(val, Decimal):
        return str(val), "decimal"
    return str(val), "str"


def _decode_value(text: str | None, vtype: str):
    if vtype == "none" or text is None:
        return None
    if vtype == "decimal":
        return Decimal(text)
    return text


def _json_default(obj):
    if isinstance(obj, Allocation):
        return {"__allocation__": dataclasses.asdict(obj)}
    if isinstance(obj, Decimal):
        return {"__decimal__": str(obj)}
    if isinstance(obj, datetime):
        return {"__datetime__": obj.isoformat()}
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _json_object_hook(d: dict):
    if "__allocation__" in d and len(d) == 1:
        return Allocation(**d["__allocation__"])
    if "__decimal__" in d and len(d) == 1:
        return Decimal(d["__decimal__"])
    if "__datetime__" in d and len(d) == 1:
        return datetime.fromisoformat(d["__datetime__"])
    return d


class SQLiteStateStore:
    """Atomic SQLite persistence for a FolioProof `Session`."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA_SQL)
        return conn

    def has_saved_session(self) -> bool:
        if not self.db_path.exists():
            return False
        with self._connect() as conn:
            row = conn.execute("SELECT 1 FROM session_meta WHERE key = 'template' LIMIT 1").fetchone()
            return row is not None

    def save(self, session: Session) -> None:
        """Persist the full review state atomically in a single SQLite transaction."""
        template_name = str(session.template.get("template_id", "MAINBOARD")).lower()
        has_reference = "TONBO-DAP-2026-08" in session.store.documents
        scenario_on = session.scenario is not None

        # Identify baseline document IDs loaded by Session(template, reference, scenario_on)
        builtin_doc_ids = set()
        if has_reference:
            builtin_doc_ids |= {
                "TONBO-DAP-2026-08", "SNAP-CHITTORGARH", "SNAP-MSTOCK",
                "SNAP-5PAISA", "SNAP-INC42", "SNAP-TAPETIDE",
                "TONBO-RHP", "TONBO-AP", "TONBO-ANCHOR", "CRISIL-RR",
                "SNAP-TONBO-SUB", "SNAP-TONBO-MKT",
            }

        meta = {
            "template": template_name,
            "reference": "1" if has_reference else "0",
            "scenario_on": "1" if scenario_on else "0",
            "as_of": session.store.as_of.isoformat(),
            "audit_version": str(session.log.version),
            "prepared_by": session.wf.prepared_by or "",
            "approved_by": session.wf.approved_by or "",
            "anchor_json": json.dumps(session.anchor, default=_json_default) if session.anchor is not None else "",
        }

        with self._connect() as conn:
            conn.execute("DELETE FROM session_meta")
            conn.execute("DELETE FROM extra_documents")
            conn.execute("DELETE FROM reviewer_overlays")
            conn.execute("DELETE FROM conflict_selections")
            conn.execute("DELETE FROM exception_resolutions")
            conn.execute("DELETE FROM narratives")
            conn.execute("DELETE FROM audit_events")

            conn.executemany(
                "INSERT INTO session_meta (key, value) VALUES (?, ?)",
                list(meta.items()),
            )

            extra_seq = 0
            for doc_id, doc in session.store.documents.items():
                if doc_id in builtin_doc_ids:
                    continue
                orig_recs = [
                    session.store.original(rid).model_dump(mode="json")
                    for rid in session.store._records
                    if session.store._records[rid].document_id == doc_id
                ]
                fpath = str(session.files[doc_id]) if doc_id in session.files else None
                conn.execute(
                    "INSERT INTO extra_documents (seq, document_id, doc_json, records_json, file_path) VALUES (?, ?, ?, ?, ?)",
                    (extra_seq, doc_id, doc.model_dump_json(), json.dumps(orig_recs), fpath),
                )
                extra_seq += 1

            for record_id, ov in session.store.overlays.items():
                vtext, vtype = _encode_value(ov["value"])
                status_val = ov["status"].value if isinstance(ov["status"], ValidationStatus) else str(ov["status"])
                conn.execute(
                    """INSERT INTO reviewer_overlays
                       (record_id, value_text, value_type, status, reviewer, rationale, version)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (record_id, vtext, vtype, status_val, ov["reviewer"], ov["rationale"], int(ov["version"])),
                )

            for (field_name, period), record_id in session.store.selections.items():
                conn.execute(
                    "INSERT INTO conflict_selections (field_name, period, record_id) VALUES (?, ?, ?)",
                    (field_name, period, record_id),
                )

            for exc_id, res in session.resolutions.items():
                resolved_at = res["resolved_at"]
                ts_str = resolved_at.isoformat() if isinstance(resolved_at, datetime) else str(resolved_at)
                conn.execute(
                    """INSERT INTO exception_resolutions
                       (exception_id, selected_value, rationale, selected_source, resolved_by, resolved_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        exc_id,
                        str(res["selected_value"]),
                        str(res["rationale"]),
                        str(res["selected_source"]),
                        str(res["resolved_by"]),
                        ts_str,
                    ),
                )

            for sec_name, text in session.narratives.items():
                conn.execute(
                    "INSERT INTO narratives (section_name, narrative_text) VALUES (?, ?)",
                    (sec_name, text),
                )

            for seq, ev in enumerate(session.log.events):
                conn.execute(
                    """INSERT INTO audit_events
                       (seq, version, timestamp, user_or_system_action, actor, role, source_file,
                        page_or_section, before_value, after_value, reason, prev_hash, hash)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        seq,
                        ev.version,
                        ev.timestamp.isoformat(),
                        ev.user_or_system_action,
                        ev.actor,
                        ev.role,
                        ev.source_file,
                        ev.page_or_section,
                        ev.before_value,
                        ev.after_value,
                        ev.reason,
                        ev.prev_hash,
                        ev.hash,
                    ),
                )

    def load(self) -> Session:
        """Reconstruct a `Session` from SQLite, preserving immutable originals, overlays, workflow, and hash chain."""
        with self._connect() as conn:
            meta_rows = conn.execute("SELECT key, value FROM session_meta").fetchall()
            if not meta_rows:
                raise KeyError(f"No saved FolioProof session in {self.db_path}")
            meta = {r["key"]: r["value"] for r in meta_rows}

            template_name = meta.get("template", "mainboard")
            has_reference = meta.get("reference", "1") == "1"
            scenario_on = meta.get("scenario_on", "1") == "1"

            session = Session(template=template_name, reference=has_reference, scenario_on=scenario_on)
            if meta.get("as_of"):
                session.store.as_of = datetime.fromisoformat(meta["as_of"])

            # Restore extra ingested documents & their original ExtractedFieldRecords
            for row in conn.execute("SELECT * FROM extra_documents ORDER BY seq ASC").fetchall():
                doc = DocumentRecord.model_validate_json(row["doc_json"])
                raw_recs = json.loads(row["records_json"])
                recs = []
                for rd in raw_recs:
                    # Preserve Decimal vs str on ExtractedFieldRecord.value
                    val = rd.get("value")
                    if val is not None:
                        try:
                            rd["value"] = Decimal(str(val))
                        except Exception:
                            rd["value"] = str(val)
                    rd["confidence"] = Decimal(str(rd["confidence"]))
                    recs.append(ExtractedFieldRecord(**rd))
                session.store.add([doc], recs)
                if row["file_path"]:
                    fp = Path(row["file_path"])
                    if fp.exists():
                        session.files[doc.document_id] = fp
                        if fp.suffix.lower() == ".pdf":
                            session.parsed[doc.document_id] = parse_pdf(fp)

            if meta.get("anchor_json"):
                session.anchor = json.loads(meta["anchor_json"], object_hook=_json_object_hook)

            # Restore non-destructive reviewer overlays
            for row in conn.execute("SELECT * FROM reviewer_overlays").fetchall():
                session.store.overlays[row["record_id"]] = {
                    "value": _decode_value(row["value_text"], row["value_type"]),
                    "status": ValidationStatus(row["status"]),
                    "reviewer": row["reviewer"],
                    "rationale": row["rationale"],
                    "version": int(row["version"]),
                }

            # Restore conflict selections
            for row in conn.execute("SELECT * FROM conflict_selections").fetchall():
                session.store.selections[(row["field_name"], row["period"])] = row["record_id"]

            # Restore exception resolutions
            for row in conn.execute("SELECT * FROM exception_resolutions").fetchall():
                session.resolutions[row["exception_id"]] = {
                    "selected_value": row["selected_value"],
                    "rationale": row["rationale"],
                    "selected_source": row["selected_source"],
                    "resolved_by": row["resolved_by"],
                    "resolved_at": datetime.fromisoformat(row["resolved_at"]),
                }

            # Restore narratives
            for row in conn.execute("SELECT * FROM narratives").fetchall():
                session.narratives[row["section_name"]] = row["narrative_text"]

            # Restore workflow state
            session.wf.prepared_by = meta.get("prepared_by") or None
            session.wf.approved_by = meta.get("approved_by") or None

            # Restore exact hash-chained audit events & version
            events: list[AuditEvent] = []
            for row in conn.execute("SELECT * FROM audit_events ORDER BY seq ASC").fetchall():
                events.append(
                    AuditEvent(
                        version=int(row["version"]),
                        timestamp=datetime.fromisoformat(row["timestamp"]),
                        user_or_system_action=row["user_or_system_action"],
                        actor=row["actor"],
                        role=row["role"],
                        source_file=row["source_file"],
                        page_or_section=row["page_or_section"],
                        before_value=row["before_value"],
                        after_value=row["after_value"],
                        reason=row["reason"],
                        prev_hash=row["prev_hash"],
                        hash=row["hash"],
                    )
                )
            session.log.events = events
            session.log.version = int(meta.get("audit_version", "0"))

            # Recompute derived metrics, policy checks, exceptions, and IC note sections
            session.recompute()
            return session

    def load_or_create(self, factory=Session) -> Session:
        """Load persisted session if one exists in `db_path`, otherwise create via `factory()` and save it."""
        if self.has_saved_session():
            return self.load()
        session = factory()
        self.save(session)
        return session
