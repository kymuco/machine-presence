from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from machine_presence.core import ActionType, ResultStatus, RiskLevel
from machine_presence.security import redact_secrets


@dataclass(frozen=True, slots=True)
class AuditEvent:
    machine_id: str
    action_type: ActionType | str
    requested_by: str
    risk_level: RiskLevel | str
    requires_confirmation: bool
    confirmed: bool
    result_status: ResultStatus | str
    summary: str
    adapter_kind: str | None = None
    message: str | None = None
    request_id: str | None = None
    event_id: str = field(default_factory=lambda: uuid4().hex)
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        object.__setattr__(self, "action_type", _coerce_enum(self.action_type, ActionType))
        object.__setattr__(self, "risk_level", _coerce_enum(self.risk_level, RiskLevel))
        object.__setattr__(self, "result_status", _coerce_enum(self.result_status, ResultStatus))
        object.__setattr__(self, "requested_by", redact_secrets(self.requested_by) or "")
        object.__setattr__(self, "summary", redact_secrets(self.summary) or "")
        object.__setattr__(self, "adapter_kind", redact_secrets(self.adapter_kind))
        object.__setattr__(self, "message", redact_secrets(self.message))
        object.__setattr__(self, "request_id", redact_secrets(self.request_id))

        if self.timestamp.tzinfo is None:
            object.__setattr__(self, "timestamp", self.timestamp.replace(tzinfo=UTC))
        else:
            object.__setattr__(self, "timestamp", self.timestamp.astimezone(UTC))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuditEvent:
        return cls(
            event_id=data["event_id"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            machine_id=data["machine_id"],
            action_type=data["action_type"],
            requested_by=data["requested_by"],
            risk_level=data["risk_level"],
            requires_confirmation=data["requires_confirmation"],
            confirmed=data["confirmed"],
            result_status=data["result_status"],
            summary=data["summary"],
            adapter_kind=data.get("adapter_kind"),
            message=data.get("message"),
            request_id=data.get("request_id"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp.isoformat().replace("+00:00", "Z"),
            "machine_id": self.machine_id,
            "action_type": self.action_type.value,
            "requested_by": self.requested_by,
            "risk_level": self.risk_level.value,
            "requires_confirmation": self.requires_confirmation,
            "confirmed": self.confirmed,
            "result_status": self.result_status.value,
            "summary": self.summary,
            "adapter_kind": self.adapter_kind,
            "message": self.message,
            "request_id": self.request_id,
        }


def _coerce_enum(value: ActionType | RiskLevel | ResultStatus | str, enum_type: type[Any]) -> Any:
    if isinstance(value, enum_type):
        return value
    return enum_type(value)
