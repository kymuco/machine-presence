from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from machine_presence.audit.events import AuditEvent

DEFAULT_AUDIT_LOG_PATH = Path(".machine_presence") / "audit.jsonl"


class AuditWriteError(RuntimeError):
    """Raised when an audit sink cannot persist an event."""


class AuditSink(Protocol):
    def write(self, event: AuditEvent) -> None: ...

    def read_recent(self, limit: int = 20) -> list[AuditEvent]: ...


class JsonlAuditSink:
    def __init__(self, path: str | Path = DEFAULT_AUDIT_LOG_PATH) -> None:
        self.path = Path(path)

    def write(self, event: AuditEvent) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as audit_file:
                audit_file.write(json.dumps(event.to_dict(), sort_keys=True) + "\n")
        except OSError as exc:
            raise AuditWriteError(f"Could not write audit log {self.path}: {exc}") from exc

    def read_recent(self, limit: int = 20) -> list[AuditEvent]:
        if limit <= 0:
            return []
        if not self.path.exists():
            return []

        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise AuditWriteError(f"Could not read audit log {self.path}: {exc}") from exc

        events: list[AuditEvent] = []
        for line in lines[-limit:]:
            if line.strip():
                events.append(AuditEvent.from_dict(json.loads(line)))
        return events


class InMemoryAuditSink:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    def write(self, event: AuditEvent) -> None:
        self.events.append(event)

    def read_recent(self, limit: int = 20) -> list[AuditEvent]:
        if limit <= 0:
            return []
        return self.events[-limit:]
