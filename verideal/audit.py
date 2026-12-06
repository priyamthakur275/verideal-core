"""Tamper-evident audit trail (SHA-256 hash chain) and maker-checker workflow (Task 6)."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from .models import AuditEvent, now_utc

ROLES = {"MAKER", "CHECKER", "SYSTEM"}


class AuditLog:
    def __init__(self):
        self.events: list[AuditEvent] = []
        self.version = 0

    @staticmethod
    def _digest(payload: dict) -> str:
        return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()

    def record(self, action: str, actor: str, role: str, reason: str, before=None, after=None,
               source_file=None, page_or_section=None, bump_version=False) -> AuditEvent:
        if role not in ROLES:
            raise PermissionError(f"unknown role {role}")
        if bump_version:
            self.version += 1
        prev = self.events[-1].hash if self.events else "GENESIS"
        body = dict(user_or_system_action=action, timestamp=now_utc(), before_value=None if before is None else str(before),
                    after_value=None if after is None else str(after), reason=reason, version=self.version, actor=actor,
                    role=role, source_file=source_file, page_or_section=page_or_section, prev_hash=prev)
        ev = AuditEvent(**body, hash=self._digest(body))
        self.events.append(ev)
        return ev

    def verify(self) -> bool:
        prev = "GENESIS"
        for e in self.events:
            body = e.model_dump(exclude={"hash"})
            if e.prev_hash != prev or self._digest(body) != e.hash:
                return False
            prev = e.hash
        return True

    def export_csv(self, path: str | Path) -> None:
        cols = ["version", "timestamp", "user_or_system_action", "actor", "role", "source_file", "page_or_section",
                "before_value", "after_value", "reason", "prev_hash", "hash"]
        with open(path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            for e in self.events:
                w.writerow({c: getattr(e, c) for c in cols})


class Workflow:
    """Maker prepares; a different person with the CHECKER role approves. Nobody approves their own work."""

    def __init__(self, log: AuditLog):
        self.log = log
        self.prepared_by: str | None = None
        self.approved_by: str | None = None

    def prepare(self, maker: str):
        self.prepared_by = maker
        self.approved_by = None
        self.log.record("PREPARE_PACKAGE", maker, "MAKER", "Draft IPO Working and IC note generated", bump_version=True)

    def approve(self, checker: str, role: str, reason: str):
        if self.prepared_by is None:
            raise PermissionError("nothing prepared")
        if role != "CHECKER":
            raise PermissionError("only CHECKER role may approve")
        if checker == self.prepared_by:
            raise PermissionError("maker cannot approve own work")
        if not reason.strip():
            raise ValueError("approval needs a reason")
        self.approved_by = checker
        self.log.record("APPROVE_PACKAGE", checker, "CHECKER", reason)
