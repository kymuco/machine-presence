from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from machine_presence.core.capabilities import Capabilities
from machine_presence.core.errors import DomainValidationError
from machine_presence.core.sessions import RemoteSessionProfile


class MachineState(StrEnum):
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
    remote_profiles: tuple[RemoteSessionProfile, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _require_text("id", self.id))
        object.__setattr__(self, "name", _require_text("name", self.name))
        object.__setattr__(self, "tags", _normalize_tags(self.tags))

        if not isinstance(self.capabilities, Capabilities):
            raise DomainValidationError("capabilities must be a Capabilities instance")
        if not isinstance(self.metadata, dict):
            raise DomainValidationError("metadata must be a dictionary")
        object.__setattr__(
            self,
            "remote_profiles",
            _normalize_remote_profiles(self.remote_profiles),
        )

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
            remote_profiles=_profiles_from_data(data.get("remote_profiles", ())),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "tags": list(self.tags),
            "capabilities": self.capabilities.to_dict(),
            "metadata": dict(self.metadata),
            "remote_profiles": [profile.to_dict() for profile in self.remote_profiles],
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


def _normalize_remote_profiles(profiles: Any) -> tuple[RemoteSessionProfile, ...]:
    if isinstance(profiles, dict):
        return _profiles_from_data(profiles)

    try:
        normalized = tuple(profiles)
    except TypeError as exc:
        raise DomainValidationError("remote_profiles must be an iterable") from exc

    if any(not isinstance(profile, RemoteSessionProfile) for profile in normalized):
        raise DomainValidationError("remote_profiles must contain only RemoteSessionProfile values")
    return normalized


def _profiles_from_data(data: Any) -> tuple[RemoteSessionProfile, ...]:
    if isinstance(data, dict):
        return tuple(
            RemoteSessionProfile.from_dict({"id": profile_id, **profile_data})
            for profile_id, profile_data in data.items()
            if _is_profile_table(profile_id, profile_data)
        )
    if isinstance(data, list):
        profiles: list[RemoteSessionProfile] = []
        for profile in data:
            if not isinstance(profile, dict):
                raise DomainValidationError("remote_profiles list must contain dictionaries")
            profiles.append(RemoteSessionProfile.from_dict(profile))
        return tuple(profiles)
    if isinstance(data, tuple):
        return _normalize_remote_profiles(data)
    raise DomainValidationError("remote_profiles must be a list or dictionary")


def _is_profile_table(profile_id: Any, profile_data: Any) -> bool:
    if not isinstance(profile_id, str) or not profile_id.strip():
        raise DomainValidationError("remote profile id must be a non-empty string")
    if not isinstance(profile_data, dict):
        raise DomainValidationError(f"Remote profile '{profile_id}' must be a dictionary")
    return True
