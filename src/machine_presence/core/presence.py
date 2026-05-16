from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from machine_presence.core.errors import DomainValidationError


class PresenceStatus(StrEnum):
    UNKNOWN = "unknown"
    ONLINE = "online"
    OFFLINE = "offline"
    DEGRADED = "degraded"


@dataclass(frozen=True, slots=True)
class MachinePresenceEvidence:
    source: str
    status: PresenceStatus | str
    summary: str
    confidence: float
    observed_at: datetime
    adapter_kind: str | None = None
    result_status: str | None = None
    action_type: str | None = None
    data: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "source", _require_text("source", self.source))
        object.__setattr__(self, "summary", _require_text("summary", self.summary))
        object.__setattr__(self, "status", _coerce_presence_status(self.status))
        object.__setattr__(self, "confidence", _normalize_confidence(self.confidence))
        object.__setattr__(self, "observed_at", _normalize_datetime(self.observed_at))
        if self.adapter_kind is not None:
            object.__setattr__(
                self,
                "adapter_kind",
                _require_text("adapter_kind", self.adapter_kind),
            )
        if self.result_status is not None:
            object.__setattr__(
                self,
                "result_status",
                _require_text("result_status", self.result_status),
            )
        if self.action_type is not None:
            object.__setattr__(self, "action_type", _require_text("action_type", self.action_type))
        if not isinstance(self.data, dict):
            raise DomainValidationError("presence evidence data must be a dictionary")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "source": self.source,
            "status": self.status.value,
            "summary": self.summary,
            "confidence": self.confidence,
            "observed_at": self.observed_at.isoformat(),
            "data": dict(self.data),
        }
        if self.adapter_kind is not None:
            result["adapter_kind"] = self.adapter_kind
        if self.result_status is not None:
            result["result_status"] = self.result_status
        if self.action_type is not None:
            result["action_type"] = self.action_type
        return result


@dataclass(frozen=True, slots=True)
class MachinePresenceStatus:
    machine_id: str
    status: PresenceStatus | str
    confidence: float
    summary: str
    checked_at: datetime
    last_seen: datetime | None = None
    evidence: tuple[MachinePresenceEvidence, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        object.__setattr__(self, "machine_id", _require_text("machine_id", self.machine_id))
        object.__setattr__(self, "status", _coerce_presence_status(self.status))
        object.__setattr__(self, "confidence", _normalize_confidence(self.confidence))
        object.__setattr__(self, "summary", _require_text("summary", self.summary))
        object.__setattr__(self, "checked_at", _normalize_datetime(self.checked_at))
        if self.last_seen is not None:
            object.__setattr__(self, "last_seen", _normalize_datetime(self.last_seen))

        try:
            evidence = tuple(self.evidence)
        except TypeError as exc:
            raise DomainValidationError("presence evidence must be iterable") from exc
        if any(not isinstance(item, MachinePresenceEvidence) for item in evidence):
            raise DomainValidationError(
                "presence evidence must contain only MachinePresenceEvidence values"
            )
        object.__setattr__(self, "evidence", evidence)

    def to_dict(self) -> dict[str, Any]:
        return {
            "machine_id": self.machine_id,
            "status": self.status.value,
            "confidence": self.confidence,
            "summary": self.summary,
            "checked_at": self.checked_at.isoformat(),
            "last_seen": self.last_seen.isoformat() if self.last_seen is not None else None,
            "evidence": [item.to_dict() for item in self.evidence],
        }


def _require_text(field_name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string")
    return value.strip()


def _coerce_presence_status(value: PresenceStatus | str) -> PresenceStatus:
    if isinstance(value, PresenceStatus):
        return value
    if isinstance(value, str):
        try:
            return PresenceStatus(value)
        except ValueError as exc:
            raise DomainValidationError(f"Invalid presence status: {value}") from exc
    raise DomainValidationError("presence status must be a string or PresenceStatus")


def _normalize_confidence(value: float) -> float:
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise DomainValidationError("presence confidence must be a number")
    if value < 0 or value > 1:
        raise DomainValidationError("presence confidence must be between 0 and 1")
    return round(float(value), 3)


def _normalize_datetime(value: datetime) -> datetime:
    if not isinstance(value, datetime):
        raise DomainValidationError("presence timestamps must be datetime values")
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
