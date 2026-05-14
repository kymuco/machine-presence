from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from machine_presence.core.errors import DomainValidationError


@dataclass(frozen=True, slots=True)
class Capabilities:
    power_control: bool = False
    remote_session: bool = False
    health_probe: bool = False
    kvm_view: bool = False
    hid_input: bool = False
    audit_log: bool = False

    @classmethod
    def all_disabled(cls) -> Capabilities:
        return cls()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Capabilities:
        unknown_fields = set(data) - set(cls.__dataclass_fields__)
        if unknown_fields:
            fields = ", ".join(sorted(unknown_fields))
            raise DomainValidationError(f"Unknown capability field(s): {fields}")

        return cls(**{key: _as_bool(key, value) for key, value in data.items()})

    def to_dict(self) -> dict[str, bool]:
        return asdict(self)

    def supports_any(self) -> bool:
        return any(self.to_dict().values())


def _as_bool(field_name: str, value: Any) -> bool:
    if isinstance(value, bool):
        return value
    raise DomainValidationError(f"Capability '{field_name}' must be a boolean")
