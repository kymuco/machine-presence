from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from machine_presence.core import ActionType, MachineAction, ResultStatus, RiskLevel
from machine_presence.core.actions import DEFAULT_RISK_BY_ACTION_TYPE
from machine_presence.core.errors import DomainValidationError

DEFAULT_ACTION_REQUEST_PATH = Path(".machine_presence") / "action_requests.json"
DEFAULT_ACTION_REQUEST_TTL_SECONDS = 300.0


class ActionRequestStatus(StrEnum):
    PENDING_CONFIRMATION = "pending_confirmation"
    EXECUTED = "executed"
    DENIED = "denied"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class ActionRequest:
    machine_id: str
    action_type: ActionType | str
    summary: str
    request_id: str = field(default_factory=lambda: uuid4().hex)
    risk_level: RiskLevel | str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    status: ActionRequestStatus | str = ActionRequestStatus.PENDING_CONFIRMATION
    payload: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "request_id", _require_text("request_id", self.request_id))
        object.__setattr__(self, "machine_id", _require_text("machine_id", self.machine_id))
        action_type = _coerce_enum("action_type", self.action_type, ActionType)
        object.__setattr__(self, "action_type", action_type)
        risk_level = (
            DEFAULT_RISK_BY_ACTION_TYPE[action_type]
            if self.risk_level is None
            else _coerce_enum("risk_level", self.risk_level, RiskLevel)
        )
        object.__setattr__(self, "risk_level", risk_level)
        object.__setattr__(self, "created_at", _coerce_datetime(self.created_at))
        expires_at = (
            self.created_at + timedelta(seconds=DEFAULT_ACTION_REQUEST_TTL_SECONDS)
            if self.expires_at is None
            else _coerce_datetime(self.expires_at)
        )
        object.__setattr__(self, "expires_at", expires_at)
        status = _coerce_enum("status", self.status, ActionRequestStatus)
        object.__setattr__(self, "status", status)
        if not isinstance(self.summary, str) or not self.summary.strip():
            raise DomainValidationError("summary must be a non-empty string")
        if not isinstance(self.payload, dict):
            raise DomainValidationError("payload must be a dictionary")
        object.__setattr__(self, "payload", dict(self.payload))

    @classmethod
    def create(
        cls,
        *,
        machine_id: str,
        action_type: ActionType,
        summary: str,
        created_at: datetime,
        ttl_seconds: float = DEFAULT_ACTION_REQUEST_TTL_SECONDS,
        payload: dict[str, Any] | None = None,
    ) -> ActionRequest:
        if ttl_seconds <= 0:
            raise DomainValidationError("ttl_seconds must be positive")
        created_at = _coerce_datetime(created_at)
        return cls(
            machine_id=machine_id,
            action_type=action_type,
            summary=summary,
            created_at=created_at,
            expires_at=created_at + timedelta(seconds=ttl_seconds),
            payload=payload or {},
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ActionRequest:
        return cls(
            request_id=data["request_id"],
            machine_id=data["machine_id"],
            action_type=data["action_type"],
            risk_level=data.get("risk_level"),
            summary=data["summary"],
            created_at=_parse_datetime(data["created_at"]),
            expires_at=_parse_datetime(data["expires_at"]),
            status=data.get("status", ActionRequestStatus.PENDING_CONFIRMATION),
            payload=dict(data.get("payload", {})),
        )

    def is_pending(self) -> bool:
        return self.status is ActionRequestStatus.PENDING_CONFIRMATION

    def is_expired(self, now: datetime) -> bool:
        return _coerce_datetime(now) >= self.expires_at

    def with_status(self, status: ActionRequestStatus | str) -> ActionRequest:
        return ActionRequest(
            request_id=self.request_id,
            machine_id=self.machine_id,
            action_type=self.action_type,
            risk_level=self.risk_level,
            summary=self.summary,
            created_at=self.created_at,
            expires_at=self.expires_at,
            status=status,
            payload=self.payload,
        )

    def to_pending_action(self) -> MachineAction:
        return MachineAction(
            machine_id=self.machine_id,
            action_type=self.action_type,
            risk_level=self.risk_level,
            requires_confirmation=True,
        ).with_result(
            ResultStatus.PENDING_CONFIRMATION,
            result={
                "request_id": self.request_id,
                "expires_at": _format_datetime(self.expires_at),
                "request_status": self.status.value,
            },
            summary=self.summary,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "machine_id": self.machine_id,
            "action_type": self.action_type.value,
            "risk_level": self.risk_level.value,
            "summary": self.summary,
            "created_at": _format_datetime(self.created_at),
            "expires_at": _format_datetime(self.expires_at),
            "status": self.status.value,
            "payload": dict(self.payload),
        }


class ActionRequestStore(Protocol):
    def save(self, request: ActionRequest) -> None: ...

    def get(self, request_id: str) -> ActionRequest: ...

    def list(self) -> list[ActionRequest]: ...


class ActionRequestNotFound(DomainValidationError):
    pass


class InMemoryActionRequestStore:
    def __init__(self) -> None:
        self._requests: dict[str, ActionRequest] = {}

    def save(self, request: ActionRequest) -> None:
        self._requests[request.request_id] = request

    def get(self, request_id: str) -> ActionRequest:
        try:
            return self._requests[request_id]
        except KeyError as exc:
            raise ActionRequestNotFound(f"Unknown action request: {request_id}") from exc

    def list(self) -> list[ActionRequest]:
        return list(self._requests.values())


@dataclass(slots=True)
class JsonActionRequestStore:
    path: Path = DEFAULT_ACTION_REQUEST_PATH

    def __post_init__(self) -> None:
        self.path = Path(self.path)

    def save(self, request: ActionRequest) -> None:
        requests = {existing.request_id: existing for existing in self.list()}
        requests[request.request_id] = request
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_name(f"{self.path.name}.tmp")
        payload = [item.to_dict() for item in requests.values()]
        tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        tmp_path.replace(self.path)

    def get(self, request_id: str) -> ActionRequest:
        for request in self.list():
            if request.request_id == request_id:
                return request
        raise ActionRequestNotFound(f"Unknown action request: {request_id}")

    def list(self) -> list[ActionRequest]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError("action request store root must be a list")
            return [ActionRequest.from_dict(item) for item in data if isinstance(item, dict)]
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise DomainValidationError(
                f"Could not read action request store {self.path}: {exc}"
            ) from exc


def _coerce_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _parse_datetime(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError("datetime value must be a non-empty string")
    return _coerce_datetime(datetime.fromisoformat(value.replace("Z", "+00:00")))


def _format_datetime(value: datetime) -> str:
    return _coerce_datetime(value).isoformat().replace("+00:00", "Z")


def _require_text(field_name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string")
    return value


def _coerce_enum(field_name: str, value: Any, enum_type: type[StrEnum]) -> Any:
    if isinstance(value, enum_type):
        return value
    if isinstance(value, str):
        try:
            return enum_type(value)
        except ValueError as exc:
            raise DomainValidationError(f"Invalid {field_name}: {value}") from exc
    raise DomainValidationError(f"{field_name} must be a string or {enum_type.__name__}")
