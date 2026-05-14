from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from machine_presence.core.capabilities import Capabilities
from machine_presence.core.errors import DomainValidationError


class MachineState(str, Enum):
    UNKNOWN = "unknown"
    OFFLINE = "offline"
    POWER_OFF = "power_off"
    BOOTING = "booting"
    OS_ONLINE = "os_online"
    REMOTE_ACCESS_READY = "remote_access_ready"
    KVM_ONLINE = "kvm_online"
    DEGRADED = "degraded"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class MachineEndpoint:
    id: str
    name: str
    tags: tuple[str, ...] = field(default_factory=tuple)
    capabilities: Capabilities = field(default_factory=Capabilities)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _require_text("id", self.id))
        object.__setattr__(self, "name", _require_text("name", self.name))
        object.__setattr__(self, "tags", _normalize_tags(self.tags))

        if not isinstance(self.capabilities, Capabilities):
            raise DomainValidationError("capabilities must be a Capabilities instance")
        if not isinstance(self.metadata, dict):
            raise DomainValidationError("metadata must be a dictionary")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MachineEndpoint:
        required_fields = {"id", "name"}
        missing_fields = required_fields - set(data)
        if missing_fields:
            fields = ", ".join(sorted(missing_fields))
            raise DomainValidationError(f"Missing machine endpoint field(s): {fields}")

        capabilities_data = data.get("capabilities", {})
        capabilities = (
            capabilities_data
            if isinstance(capabilities_data, Capabilities)
            else Capabilities.from_dict(capabilities_data)
        )

        return cls(
            id=data["id"],
            name=data["name"],
            tags=tuple(data.get("tags", ())),
            capabilities=capabilities,
            metadata=dict(data.get("metadata", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "tags": list(self.tags),
            "capabilities": self.capabilities.to_dict(),
            "metadata": dict(self.metadata),
        }


def _require_text(field_name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string")
    return value


def _normalize_tags(tags: Any) -> tuple[str, ...]:
    if isinstance(tags, str):
        raise DomainValidationError("tags must be an iterable of strings, not a string")

    try:
        normalized = tuple(tags)
    except TypeError as exc:
        raise DomainValidationError("tags must be an iterable of strings") from exc

    if any(not isinstance(tag, str) or not tag.strip() for tag in normalized):
        raise DomainValidationError("tags must contain only non-empty strings")

    return normalized
