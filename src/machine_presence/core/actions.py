from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, TypeVar
from uuid import uuid4

from machine_presence.core.errors import DomainValidationError

EnumT = TypeVar("EnumT", bound=StrEnum)


class ActionType(StrEnum):
    STATUS = "status"
    PROBE = "probe"
    TAILSCALE_STATUS = "tailscale_status"
    POWER_ON = "power_on"
    POWER_OFF = "power_off"
    REBOOT = "reboot"
    OPEN_REMOTE_SESSION = "open_remote_session"
    CAPTURE_SCREEN = "capture_screen"
    SEND_KEY = "send_key"
    SEND_MACRO = "send_macro"


class RiskLevel(StrEnum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ResultStatus(StrEnum):
    SUCCESS = "success"
    DENIED = "denied"
    FAILED = "failed"
    PENDING_CONFIRMATION = "pending_confirmation"
    UNSUPPORTED = "unsupported"


DANGEROUS_ACTION_TYPES = frozenset(
    {
        ActionType.POWER_OFF,
        ActionType.REBOOT,
        ActionType.SEND_KEY,
        ActionType.SEND_MACRO,
    }
)

DEFAULT_RISK_BY_ACTION_TYPE = {
    ActionType.STATUS: RiskLevel.NONE,
    ActionType.PROBE: RiskLevel.LOW,
    ActionType.TAILSCALE_STATUS: RiskLevel.LOW,
    ActionType.POWER_ON: RiskLevel.MEDIUM,
    ActionType.POWER_OFF: RiskLevel.HIGH,
    ActionType.REBOOT: RiskLevel.HIGH,
    ActionType.OPEN_REMOTE_SESSION: RiskLevel.MEDIUM,
    ActionType.CAPTURE_SCREEN: RiskLevel.MEDIUM,
    ActionType.SEND_KEY: RiskLevel.HIGH,
    ActionType.SEND_MACRO: RiskLevel.HIGH,
}


@dataclass(frozen=True, slots=True)
class MachineAction:
    machine_id: str
    action_type: ActionType | str
    id: str = field(default_factory=lambda: uuid4().hex)
    risk_level: RiskLevel | str | None = None
    requires_confirmation: bool | None = None
    status: ResultStatus | str = ResultStatus.PENDING_CONFIRMATION
    result: dict[str, Any] = field(default_factory=dict)
    summary: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _require_text("id", self.id))
        object.__setattr__(self, "machine_id", _require_text("machine_id", self.machine_id))

        action_type = _coerce_enum("action_type", self.action_type, ActionType)
        object.__setattr__(self, "action_type", action_type)

        risk_level = (
            DEFAULT_RISK_BY_ACTION_TYPE[action_type]
            if self.risk_level is None
            else _coerce_enum("risk_level", self.risk_level, RiskLevel)
        )
        object.__setattr__(self, "risk_level", risk_level)

        requires_confirmation = (
            action_type in DANGEROUS_ACTION_TYPES
            if self.requires_confirmation is None
            else self.requires_confirmation
        )
        if not isinstance(requires_confirmation, bool):
            raise DomainValidationError("requires_confirmation must be a boolean")
        object.__setattr__(self, "requires_confirmation", requires_confirmation)

        status = _coerce_enum("status", self.status, ResultStatus)
        object.__setattr__(self, "status", status)

        if not isinstance(self.result, dict):
            raise DomainValidationError("result must be a dictionary")
        if not isinstance(self.summary, str):
            raise DomainValidationError("summary must be a string")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MachineAction:
        required_fields = {"machine_id", "action_type"}
        missing_fields = required_fields - set(data)
        if missing_fields:
            fields = ", ".join(sorted(missing_fields))
            raise DomainValidationError(f"Missing action field(s): {fields}")

        return cls(
            id=data.get("id", uuid4().hex),
            machine_id=data["machine_id"],
            action_type=data["action_type"],
            risk_level=data.get("risk_level"),
            requires_confirmation=data.get("requires_confirmation"),
            status=data.get("status", ResultStatus.PENDING_CONFIRMATION),
            result=dict(data.get("result", {})),
            summary=data.get("summary", ""),
        )

    def with_result(
        self,
        status: ResultStatus | str,
        *,
        result: dict[str, Any] | None = None,
        summary: str | None = None,
    ) -> MachineAction:
        return MachineAction(
            id=self.id,
            machine_id=self.machine_id,
            action_type=self.action_type,
            risk_level=self.risk_level,
            requires_confirmation=self.requires_confirmation,
            status=status,
            result=self.result if result is None else result,
            summary=self.summary if summary is None else summary,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "machine_id": self.machine_id,
            "action_type": self.action_type.value,
            "risk_level": self.risk_level.value,
            "requires_confirmation": self.requires_confirmation,
            "status": self.status.value,
            "result": dict(self.result),
            "summary": self.summary,
        }


def _require_text(field_name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string")
    return value


def _coerce_enum(field_name: str, value: EnumT | str, enum_type: type[EnumT]) -> EnumT:
    if isinstance(value, enum_type):
        return value
    if isinstance(value, str):
        try:
            return enum_type(value)
        except ValueError as exc:
            raise DomainValidationError(f"Invalid {field_name}: {value}") from exc
    raise DomainValidationError(f"{field_name} must be a string or {enum_type.__name__}")
