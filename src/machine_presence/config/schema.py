from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from machine_presence.core import (
    Capabilities,
    DomainValidationError,
    MachineEndpoint,
    RemoteSessionProfile,
)


@dataclass(frozen=True, slots=True)
class MachineConfig:
    id: str
    name: str
    tags: tuple[str, ...] = field(default_factory=tuple)
    capabilities: tuple[str, ...] = field(default_factory=tuple)
    metadata: dict[str, Any] = field(default_factory=dict)
    remote_profiles: tuple[RemoteSessionProfile, ...] = field(default_factory=tuple)

    def to_endpoint(self) -> MachineEndpoint:
        try:
            capabilities = Capabilities.from_names(self.capabilities)
            return MachineEndpoint(
                id=self.id,
                name=self.name,
                tags=self.tags,
                capabilities=capabilities,
                metadata=self.metadata,
                remote_profiles=self.remote_profiles,
            )
        except DomainValidationError as exc:
            raise DomainValidationError(f"Machine '{self.id}': {exc}") from exc
