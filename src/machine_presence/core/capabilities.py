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

    @classmethod
    def from_names(cls, names: list[str] | tuple[str, ...]) -> Capabilities:
        if isinstance(names, str):
            raise DomainValidationError("capabilities must be a list of capability names")

        known_fields = set(cls.__dataclass_fields__)
        values = dict.fromkeys(known_fields, False)

        for name in names:
            if not isinstance(name, str) or not name.strip():
                raise DomainValidationError("capabilities must contain only non-empty strings")
            if name not in known_fields:
                known = ", ".join(sorted(known_fields))
                raise DomainValidationError(
                    f"Unknown capability '{name}'. Known capabilities: {known}"
                )
            values[name] = True

        return cls(**values)

    def to_names(self) -> list[str]:
        return [name for name, enabled in self.to_dict().items() if enabled]

    def to_dict(self) -> dict[str, bool]:
        return asdict(self)

    def supports_any(self) -> bool:
        return any(self.to_dict().values())


def _as_bool(field_name: str, value: Any) -> bool:
    if isinstance(value, bool):
        return value
    raise DomainValidationError(f"Capability '{field_name}' must be a boolean")
