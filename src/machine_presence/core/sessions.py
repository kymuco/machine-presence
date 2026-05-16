from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, TypeVar

from machine_presence.core.actions import ActionType, MachineAction, ResultStatus
from machine_presence.core.errors import DomainValidationError

EnumT = TypeVar("EnumT", bound=StrEnum)


class RemoteSessionType(StrEnum):
    URL = "url"
    RUSTDESK = "rustdesk"
    RDP = "rdp"
    VNC = "vnc"
    SSH = "ssh"
    INSTRUCTION = "instruction"


@dataclass(frozen=True, slots=True)
class RemoteSessionProfile:
    id: str
    type: RemoteSessionType | str
    label: str
    target: str | None = None
    url: str | None = None
    host: str | None = None
    port: int | None = None
    username: str | None = None
    instruction: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _require_text("id", self.id))
        object.__setattr__(self, "type", _coerce_enum("type", self.type, RemoteSessionType))
        object.__setattr__(self, "label", _require_text("label", self.label))

        for field_name in ("target", "url", "host", "username", "instruction"):
            value = getattr(self, field_name)
            if value is not None:
                object.__setattr__(self, field_name, _require_text(field_name, value))

        if self.port is not None:
            object.__setattr__(self, "port", _validate_port(self.port))
        if not isinstance(self.metadata, dict):
            raise DomainValidationError("metadata must be a dictionary")

        _validate_profile_shape(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RemoteSessionProfile:
        unknown_fields = set(data) - {
            "id",
            "type",
            "label",
            "target",
            "url",
            "host",
            "port",
            "username",
            "instruction",
            "metadata",
        }
        if unknown_fields:
            fields = ", ".join(sorted(unknown_fields))
            raise DomainValidationError(f"Unknown remote session profile field(s): {fields}")

        required_fields = {"id", "type", "label"}
        missing_fields = required_fields - set(data)
        if missing_fields:
            fields = ", ".join(sorted(missing_fields))
            raise DomainValidationError(f"Missing remote session profile field(s): {fields}")

        return cls(
            id=data["id"],
            type=data["type"],
            label=data["label"],
            target=data.get("target"),
            url=data.get("url"),
            host=data.get("host"),
            port=data.get("port"),
            username=data.get("username"),
            instruction=data.get("instruction"),
            metadata=dict(data.get("metadata", {})),
        )

    def open_action(self, machine_id: str) -> MachineAction:
        return MachineAction(
            machine_id=machine_id,
            action_type=ActionType.OPEN_REMOTE_SESSION,
        ).with_result(
            ResultStatus.SUCCESS,
            result=self.open_result(),
            summary=f"Remote session profile '{self.id}' is ready.",
        )

    def open_result(self) -> dict[str, Any]:
        result = {
            "profile_id": self.id,
            "session": self.to_dict(),
            "instruction": self._instruction_text(),
        }
        deep_link = self._deep_link()
        if deep_link is not None:
            result["deep_link"] = deep_link
        if self.type is RemoteSessionType.URL and self.url is not None:
            result["url"] = self.url
        return result

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "type": self.type.value,
            "label": self.label,
        }
        for key in ("target", "url", "host", "port", "username", "instruction"):
            value = getattr(self, key)
            if value is not None:
                data[key] = value
        if self.metadata:
            data["metadata"] = dict(self.metadata)
        return data

    def _deep_link(self) -> str | None:
        if self.type is RemoteSessionType.URL:
            return self.url
        if self.type is RemoteSessionType.RUSTDESK and self.target is not None:
            return f"rustdesk://{self.target}"
        if self.type is RemoteSessionType.VNC and self.host is not None:
            return f"vnc://{self.host}:{self._port_or_default(5900)}"
        if self.type is RemoteSessionType.SSH and self.host is not None:
            user_prefix = f"{self.username}@" if self.username else ""
            return f"ssh://{user_prefix}{self.host}:{self._port_or_default(22)}"
        return None

    def _instruction_text(self) -> str:
        if self.instruction is not None:
            return self.instruction
        if self.type is RemoteSessionType.URL:
            return f"Open {self.url} in a browser."
        if self.type is RemoteSessionType.RUSTDESK:
            return f"Open RustDesk and connect to ID {self.target}."
        if self.type is RemoteSessionType.RDP:
            return f"Open an RDP client and connect to {self.host}:{self._port_or_default(3389)}."
        if self.type is RemoteSessionType.VNC:
            return f"Open a VNC client and connect to {self.host}:{self._port_or_default(5900)}."
        if self.type is RemoteSessionType.SSH:
            target = f"{self.username}@{self.host}" if self.username else str(self.host)
            return f"Open an SSH client and connect to {target}:{self._port_or_default(22)}."
        return "Follow the configured remote session instruction."

    def _port_or_default(self, default: int) -> int:
        return self.port if self.port is not None else default


def _validate_profile_shape(profile: RemoteSessionProfile) -> None:
    if profile.type is RemoteSessionType.URL:
        _require_present(profile, "url")
    elif profile.type is RemoteSessionType.RUSTDESK:
        _require_present(profile, "target")
    elif profile.type in {RemoteSessionType.RDP, RemoteSessionType.VNC, RemoteSessionType.SSH}:
        _require_present(profile, "host")
    elif profile.type is RemoteSessionType.INSTRUCTION:
        _require_present(profile, "instruction")


def _require_present(profile: RemoteSessionProfile, field_name: str) -> None:
    if getattr(profile, field_name) is None:
        raise DomainValidationError(
            f"Remote session profile '{profile.id}' of type '{profile.type.value}' "
            f"requires '{field_name}'"
        )


def _require_text(field_name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string")
    return value


def _validate_port(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DomainValidationError("port must be an integer")
    if value < 1 or value > 65535:
        raise DomainValidationError("port must be between 1 and 65535")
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
