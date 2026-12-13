"""Opt-in SQLite (WAL) and optional PostgreSQL state persistence for FolioProof reviewer sessions.

Configuration precedence:
  1. `DATABASE_URL` starting with `postgresql://` or `postgres://` -> `PostgresStateStore`
  2. `DATABASE_URL` starting with `sqlite:///...` -> `SQLiteStateStore`
  3. `VERIDEAL_STATE_DB` -> `SQLiteStateStore`
  4. Unset (the default) -> pure in-memory `Session` so existing stateless tests remain untouched.

Persisted tables:
  - session_meta          : template, reference/scenario flags, as_of, workflow prepared/approved, audit version
  - extra_documents       : dynamically ingested DocumentRecords + ExtractedFieldRecords + local file path
  - reviewer_overlays     : non-destructive field verifications & corrections (source records stay immutable)
  - conflict_selections   : reviewer-selected source record per (field_name, period)
  - exception_resolutions : conflict & exception rationales, selected values, actors, timestamps
  - narratives            : drafted or reviewer-edited IC Note section narratives
  - reviewer_comments     : free-text reviewer comments on fields, policy checks, and IC Note sections
  - audit_events          : ordered SHA-256 hash-chained AuditEvents
"""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from .anchor import Allocation
from .models import (
    AuditEvent,
    CommentTargetType,
    DocumentRecord,
    ExtractedFieldRecord,
    ReviewerComment,
    ValidationStatus,
)
from .parsing import parse_pdf
from .pipeline import Session

ENV_VAR = "VERIDEAL_STATE_DB"
DATABASE_URL_ENV = "DATABASE_URL"

_BUILTIN_DOC_IDS = frozenset({
    "TONBO-DAP-2026-08", "SNAP-CHITTORGARH", "SNAP-MSTOCK",
    "SNAP-5PAISA", "SNAP-INC42", "SNAP-TAPETIDE",
    "TONBO-RHP", "TONBO-AP", "TONBO-ANCHOR", "CRISIL-RR",
    "SNAP-TONBO-SUB", "SNAP-TONBO-MKT",
})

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

CREATE TABLE IF NOT EXISTS reviewer_comments (
    seq         INTEGER PRIMARY KEY,
    comment_id  TEXT UNIQUE NOT NULL,
    target_type TEXT NOT NULL,
    target_id   TEXT NOT NULL,
    text        TEXT NOT NULL,
    actor       TEXT NOT NULL,
    role        TEXT NOT NULL,
    timestamp   TEXT NOT NULL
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

PG_SCHEMA_STATEMENTS: tuple[str, ...] = (
    "CREATE TABLE IF NOT EXISTS session_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS extra_documents (seq INTEGER PRIMARY KEY, document_id TEXT UNIQUE NOT NULL, doc_json TEXT NOT NULL, records_json TEXT NOT NULL, file_path TEXT)",
    "CREATE TABLE IF NOT EXISTS reviewer_overlays (record_id TEXT PRIMARY KEY, value_text TEXT, value_type TEXT NOT NULL, status TEXT NOT NULL, reviewer TEXT NOT NULL, rationale TEXT NOT NULL, version INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS conflict_selections (field_name TEXT NOT NULL, period TEXT NOT NULL, record_id TEXT NOT NULL, PRIMARY KEY (field_name, period))",
    "CREATE TABLE IF NOT EXISTS exception_resolutions (exception_id TEXT PRIMARY KEY, selected_value TEXT NOT NULL, rationale TEXT NOT NULL, selected_source TEXT NOT NULL, resolved_by TEXT NOT NULL, resolved_at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS narratives (section_name TEXT PRIMARY KEY, narrative_text TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS reviewer_comments (seq INTEGER PRIMARY KEY, comment_id TEXT UNIQUE NOT NULL, target_type TEXT NOT NULL, target_id TEXT NOT NULL, text TEXT NOT NULL, actor TEXT NOT NULL, role TEXT NOT NULL, timestamp TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS audit_events (seq INTEGER PRIMARY KEY, version INTEGER NOT NULL, timestamp TEXT NOT NULL, user_or_system_action TEXT NOT NULL, actor TEXT NOT NULL, role TEXT NOT NULL, source_file TEXT, page_or_section TEXT, before_value TEXT, after_value TEXT, reason TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL)",
)

_LOCK_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.RLock] = {}


def _lock_for_key(key: str) -> threading.RLock:
    with _LOCK_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PATH_LOCKS[key] = lock
        return lock


def configured_database_url() -> str | None:
    raw = os.environ.get(DATABASE_URL_ENV, "").strip()
    return raw or None


def configured_db_path() -> Path | None:
    """Return the configured SQLite path if `VERIDEAL_STATE_DB` or `sqlite:///` `DATABASE_URL` is set, else None."""
    url = configured_database_url()
    if url:
        low = url.lower()
        if low.startswith("sqlite:///"):
            raw_path = url[len("sqlite:///"):].strip()
            return Path(raw_path) if raw_path else None
        if low.startswith(("postgres://", "postgresql://")):
            return None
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


def _serialize_session(session: Session) -> dict[str, Any]:
    template_name = str(session.template.get("template_id", "MAINBOARD")).lower()
    has_reference = "TONBO-DAP-2026-08" in session.store.documents
    scenario_on = session.scenario is not None
    builtin_doc_ids = set(_BUILTIN_DOC_IDS) if has_reference else set()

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

    extra_docs: list[tuple] = []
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
        extra_docs.append((extra_seq, doc_id, doc.model_dump_json(), json.dumps(orig_recs), fpath))
        extra_seq += 1

    overlays: list[tuple] = []
    for record_id, ov in session.store.overlays.items():
        vtext, vtype = _encode_value(ov["value"])
        status_val = ov["status"].value if isinstance(ov["status"], ValidationStatus) else str(ov["status"])
        overlays.append((record_id, vtext, vtype, status_val, ov["reviewer"], ov["rationale"], int(ov["version"])))

    selections = [(field_name, period, record_id) for (field_name, period), record_id in session.store.selections.items()]

    resolutions: list[tuple] = []
    for exc_id, res in session.resolutions.items():
        resolved_at = res["resolved_at"]
        ts_str = resolved_at.isoformat() if isinstance(resolved_at, datetime) else str(resolved_at)
        resolutions.append((
            exc_id,
            str(res["selected_value"]),
            str(res["rationale"]),
            str(res["selected_source"]),
            str(res["resolved_by"]),
            ts_str,
        ))

    narratives = [(sec_name, text) for sec_name, text in session.narratives.items()]

    comments = [
        (
            seq,
            c.comment_id,
            c.target_type.value,
            c.target_id,
            c.text,
            c.actor,
            c.role,
            c.timestamp.isoformat(),
        )
        for seq, c in enumerate(session.comments)
    ]

    audit_events = [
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
        )
        for seq, ev in enumerate(session.log.events)
    ]

    return {
        "meta": list(meta.items()),
        "extra_docs": extra_docs,
        "overlays": overlays,
        "selections": selections,
        "resolutions": resolutions,
        "narratives": narratives,
        "comments": comments,
        "audit_events": audit_events,
    }


def _deserialize_session(data: dict[str, Any], source_label: str) -> Session:
    meta = dict(data["meta"])
    if not meta:
        raise KeyError(f"No saved FolioProof session in {source_label}")

    template_name = meta.get("template", "mainboard")
    has_reference = meta.get("reference", "1") == "1"
    scenario_on = meta.get("scenario_on", "1") == "1"

    session = Session(template=template_name, reference=has_reference, scenario_on=scenario_on)
    if meta.get("as_of"):
        session.store.as_of = datetime.fromisoformat(meta["as_of"])

    for _seq, _doc_id, doc_json, records_json, file_path in data["extra_docs"]:
        doc = DocumentRecord.model_validate_json(doc_json)
        raw_recs = json.loads(records_json)
        recs = []
        for rd in raw_recs:
            val = rd.get("value")
            if val is not None:
                try:
                    rd["value"] = Decimal(str(val))
                except Exception:
                    rd["value"] = str(val)
            rd["confidence"] = Decimal(str(rd["confidence"]))
            recs.append(ExtractedFieldRecord(**rd))
        session.store.add([doc], recs)
        if file_path:
            fp = Path(file_path)
            if fp.exists():
                session.files[doc.document_id] = fp
                if fp.suffix.lower() == ".pdf":
                    session.parsed[doc.document_id] = parse_pdf(fp)

    if meta.get("anchor_json"):
        session.anchor = json.loads(meta["anchor_json"], object_hook=_json_object_hook)

    for record_id, vtext, vtype, status, reviewer, rationale, version in data["overlays"]:
        session.store.overlays[record_id] = {
            "value": _decode_value(vtext, vtype),
            "status": ValidationStatus(status),
            "reviewer": reviewer,
            "rationale": rationale,
            "version": int(version),
        }

    for field_name, period, record_id in data["selections"]:
        session.store.selections[(field_name, period)] = record_id

    for exc_id, selected_value, rationale, selected_source, resolved_by, resolved_at in data["resolutions"]:
        session.resolutions[exc_id] = {
            "selected_value": selected_value,
            "rationale": rationale,
            "selected_source": selected_source,
            "resolved_by": resolved_by,
            "resolved_at": datetime.fromisoformat(resolved_at),
        }

    for sec_name, text in data["narratives"]:
        session.narratives[sec_name] = text

    comments: list[ReviewerComment] = []
    for _seq, comment_id, target_type, target_id, text, actor, role, ts in data.get("comments", []):
        comments.append(
            ReviewerComment(
                comment_id=comment_id,
                target_type=CommentTargetType(target_type),
                target_id=target_id,
                text=text,
                actor=actor,
                role=role,
                timestamp=datetime.fromisoformat(ts),
            )
        )
    session.comments = comments

    session.wf.prepared_by = meta.get("prepared_by") or None
    session.wf.approved_by = meta.get("approved_by") or None

    events: list[AuditEvent] = []
    for (
        _seq, version, timestamp, action, actor, role,
        source_file, page_or_section, before_value, after_value,
        reason, prev_hash, ev_hash,
    ) in data["audit_events"]:
        events.append(
            AuditEvent(
                version=int(version),
                timestamp=datetime.fromisoformat(timestamp),
                user_or_system_action=action,
                actor=actor,
                role=role,
                source_file=source_file,
                page_or_section=page_or_section,
                before_value=before_value,
                after_value=after_value,
                reason=reason,
                prev_hash=prev_hash,
                hash=ev_hash,
            )
        )
    session.log.events = events
    session.log.version = int(meta.get("audit_version", "0"))

    session.recompute()
    return session


class SQLiteStateStore:
    """Thread-safe, WAL-enabled atomic SQLite persistence for a FolioProof `Session`."""

    backend_name = "sqlite"

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self._lock = _lock_for_key(f"sqlite:{self.db_path.resolve()}")

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            check_same_thread=False,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA_SQL)
        return conn

    def has_saved_session(self) -> bool:
        if not self.db_path.exists():
            return False
        with self._lock, contextlib.closing(self._connect()) as conn:
            row = conn.execute("SELECT 1 FROM session_meta WHERE key = 'template' LIMIT 1").fetchone()
            return row is not None

    def save(self, session: Session) -> None:
        """Persist the full review state atomically in a single WAL-protected SQLite transaction."""
        payload = _serialize_session(session)
        with self._lock, contextlib.closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                for tbl in (
                    "session_meta",
                    "extra_documents",
                    "reviewer_overlays",
                    "conflict_selections",
                    "exception_resolutions",
                    "narratives",
                    "reviewer_comments",
                    "audit_events",
                ):
                    conn.execute(f"DELETE FROM {tbl}")

                conn.executemany("INSERT INTO session_meta (key, value) VALUES (?, ?)", payload["meta"])
                conn.executemany(
                    "INSERT INTO extra_documents (seq, document_id, doc_json, records_json, file_path) VALUES (?, ?, ?, ?, ?)",
                    payload["extra_docs"],
                )
                conn.executemany(
                    "INSERT INTO reviewer_overlays (record_id, value_text, value_type, status, reviewer, rationale, version) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    payload["overlays"],
                )
                conn.executemany(
                    "INSERT INTO conflict_selections (field_name, period, record_id) VALUES (?, ?, ?)",
                    payload["selections"],
                )
                conn.executemany(
                    "INSERT INTO exception_resolutions (exception_id, selected_value, rationale, selected_source, resolved_by, resolved_at) VALUES (?, ?, ?, ?, ?, ?)",
                    payload["resolutions"],
                )
                conn.executemany(
                    "INSERT INTO narratives (section_name, narrative_text) VALUES (?, ?)",
                    payload["narratives"],
                )
                conn.executemany(
                    "INSERT INTO reviewer_comments (seq, comment_id, target_type, target_id, text, actor, role, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    payload["comments"],
                )
                conn.executemany(
                    """INSERT INTO audit_events
                       (seq, version, timestamp, user_or_system_action, actor, role, source_file,
                        page_or_section, before_value, after_value, reason, prev_hash, hash)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    payload["audit_events"],
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def load(self) -> Session:
        """Reconstruct a `Session` from SQLite, preserving immutable originals, overlays, comments, workflow, and hash chain."""
        with self._lock, contextlib.closing(self._connect()) as conn:
            data = {
                "meta": [(r["key"], r["value"]) for r in conn.execute("SELECT key, value FROM session_meta").fetchall()],
                "extra_docs": [
                    (r["seq"], r["document_id"], r["doc_json"], r["records_json"], r["file_path"])
                    for r in conn.execute("SELECT seq, document_id, doc_json, records_json, file_path FROM extra_documents ORDER BY seq ASC").fetchall()
                ],
                "overlays": [
                    (r["record_id"], r["value_text"], r["value_type"], r["status"], r["reviewer"], r["rationale"], r["version"])
                    for r in conn.execute("SELECT record_id, value_text, value_type, status, reviewer, rationale, version FROM reviewer_overlays").fetchall()
                ],
                "selections": [
                    (r["field_name"], r["period"], r["record_id"])
                    for r in conn.execute("SELECT field_name, period, record_id FROM conflict_selections").fetchall()
                ],
                "resolutions": [
                    (r["exception_id"], r["selected_value"], r["rationale"], r["selected_source"], r["resolved_by"], r["resolved_at"])
                    for r in conn.execute("SELECT exception_id, selected_value, rationale, selected_source, resolved_by, resolved_at FROM exception_resolutions").fetchall()
                ],
                "narratives": [
                    (r["section_name"], r["narrative_text"])
                    for r in conn.execute("SELECT section_name, narrative_text FROM narratives").fetchall()
                ],
                "comments": [
                    (r["seq"], r["comment_id"], r["target_type"], r["target_id"], r["text"], r["actor"], r["role"], r["timestamp"])
                    for r in conn.execute("SELECT seq, comment_id, target_type, target_id, text, actor, role, timestamp FROM reviewer_comments ORDER BY seq ASC").fetchall()
                ],
                "audit_events": [
                    (
                        r["seq"], r["version"], r["timestamp"], r["user_or_system_action"], r["actor"], r["role"],
                        r["source_file"], r["page_or_section"], r["before_value"], r["after_value"], r["reason"],
                        r["prev_hash"], r["hash"],
                    )
                    for r in conn.execute(
                        "SELECT seq, version, timestamp, user_or_system_action, actor, role, source_file, page_or_section, before_value, after_value, reason, prev_hash, hash FROM audit_events ORDER BY seq ASC"
                    ).fetchall()
                ],
            }
        return _deserialize_session(data, str(self.db_path))

    def load_or_create(self, factory=Session) -> Session:
        """Load persisted session if one exists in `db_path`, otherwise create via `factory()` and save it."""
        if self.has_saved_session():
            return self.load()
        session = factory()
        self.save(session)
        return session


def _default_pg_connect(dsn: str):
    try:
        import psycopg  # type: ignore
        return psycopg.connect(dsn)
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
        return psycopg2.connect(dsn)
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL persistence requested via DATABASE_URL, but neither psycopg nor psycopg2 is installed."
        ) from exc


class PostgresStateStore:
    """Optional PostgreSQL persistence backend enabled when `DATABASE_URL` points to postgres:// or postgresql://."""

    backend_name = "postgresql"

    def __init__(self, dsn: str, connector: Callable[[str], Any] | None = None):
        self.dsn = dsn
        self._connect_fn = connector or _default_pg_connect
        self._lock = _lock_for_key(f"pg:{hashlib.sha256(dsn.encode()).hexdigest()}")

    def _ensure_schema(self, cur) -> None:
        for stmt in PG_SCHEMA_STATEMENTS:
            cur.execute(stmt)

    def has_saved_session(self) -> bool:
        with self._lock, contextlib.closing(self._connect_fn(self.dsn)) as conn:
            cur = conn.cursor()
            self._ensure_schema(cur)
            cur.execute("SELECT 1 FROM session_meta WHERE key = 'template' LIMIT 1")
            row = cur.fetchone()
            conn.commit()
            return row is not None

    def save(self, session: Session) -> None:
        payload = _serialize_session(session)
        with self._lock, contextlib.closing(self._connect_fn(self.dsn)) as conn:
            cur = conn.cursor()
            try:
                self._ensure_schema(cur)
                for tbl in (
                    "session_meta",
                    "extra_documents",
                    "reviewer_overlays",
                    "conflict_selections",
                    "exception_resolutions",
                    "narratives",
                    "reviewer_comments",
                    "audit_events",
                ):
                    cur.execute(f"DELETE FROM {tbl}")

                if payload["meta"]:
                    cur.executemany("INSERT INTO session_meta (key, value) VALUES (%s, %s)", payload["meta"])
                if payload["extra_docs"]:
                    cur.executemany(
                        "INSERT INTO extra_documents (seq, document_id, doc_json, records_json, file_path) VALUES (%s, %s, %s, %s, %s)",
                        payload["extra_docs"],
                    )
                if payload["overlays"]:
                    cur.executemany(
                        "INSERT INTO reviewer_overlays (record_id, value_text, value_type, status, reviewer, rationale, version) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        payload["overlays"],
                    )
                if payload["selections"]:
                    cur.executemany(
                        "INSERT INTO conflict_selections (field_name, period, record_id) VALUES (%s, %s, %s)",
                        payload["selections"],
                    )
                if payload["resolutions"]:
                    cur.executemany(
                        "INSERT INTO exception_resolutions (exception_id, selected_value, rationale, selected_source, resolved_by, resolved_at) VALUES (%s, %s, %s, %s, %s, %s)",
                        payload["resolutions"],
                    )
                if payload["narratives"]:
                    cur.executemany(
                        "INSERT INTO narratives (section_name, narrative_text) VALUES (%s, %s)",
                        payload["narratives"],
                    )
                if payload["comments"]:
                    cur.executemany(
                        "INSERT INTO reviewer_comments (seq, comment_id, target_type, target_id, text, actor, role, timestamp) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                        payload["comments"],
                    )
                if payload["audit_events"]:
                    cur.executemany(
                        """INSERT INTO audit_events
                           (seq, version, timestamp, user_or_system_action, actor, role, source_file,
                            page_or_section, before_value, after_value, reason, prev_hash, hash)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        payload["audit_events"],
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def load(self) -> Session:
        with self._lock, contextlib.closing(self._connect_fn(self.dsn)) as conn:
            cur = conn.cursor()
            self._ensure_schema(cur)

            def _fetch(sql: str) -> list[tuple]:
                cur.execute(sql)
                return list(cur.fetchall())

            data = {
                "meta": _fetch("SELECT key, value FROM session_meta"),
                "extra_docs": _fetch("SELECT seq, document_id, doc_json, records_json, file_path FROM extra_documents ORDER BY seq ASC"),
                "overlays": _fetch("SELECT record_id, value_text, value_type, status, reviewer, rationale, version FROM reviewer_overlays"),
                "selections": _fetch("SELECT field_name, period, record_id FROM conflict_selections"),
                "resolutions": _fetch("SELECT exception_id, selected_value, rationale, selected_source, resolved_by, resolved_at FROM exception_resolutions"),
                "narratives": _fetch("SELECT section_name, narrative_text FROM narratives"),
                "comments": _fetch("SELECT seq, comment_id, target_type, target_id, text, actor, role, timestamp FROM reviewer_comments ORDER BY seq ASC"),
                "audit_events": _fetch(
                    "SELECT seq, version, timestamp, user_or_system_action, actor, role, source_file, page_or_section, before_value, after_value, reason, prev_hash, hash FROM audit_events ORDER BY seq ASC"
                ),
            }
            conn.commit()
        return _deserialize_session(data, "PostgreSQL DATABASE_URL")

    def load_or_create(self, factory=Session) -> Session:
        if self.has_saved_session():
            return self.load()
        session = factory()
        self.save(session)
        return session


def configured_state_store() -> tuple[SQLiteStateStore | PostgresStateStore | None, str, str | None]:
    """Return `(store, backend_name, state_key)` based on `DATABASE_URL` or `VERIDEAL_STATE_DB`."""
    url = configured_database_url()
    if url and url.lower().startswith(("postgres://", "postgresql://")):
        key = f"pg:{hashlib.sha256(url.encode()).hexdigest()[:12]}"
        return PostgresStateStore(url), "postgresql", key
    db_path = configured_db_path()
    if db_path is not None:
        return SQLiteStateStore(db_path), "sqlite", str(db_path.resolve())
    return None, "in_memory", None


def configured_store_info() -> dict[str, Any]:
    """Summary metadata for `/health` and the UI readiness strip."""
    store, backend, key = configured_state_store()
    if backend == "postgresql":
        return {"backend": "postgresql", "label": "PostgreSQL (DATABASE_URL)", "enabled": True, "db_path": key}
    if backend == "sqlite" and isinstance(store, SQLiteStateStore):
        return {"backend": "sqlite", "label": f"SQLite WAL ({store.db_path.name})", "enabled": True, "db_path": key}
    return {"backend": "in_memory", "label": "In-Memory (stateless)", "enabled": False, "db_path": None}
