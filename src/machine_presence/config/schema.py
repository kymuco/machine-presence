from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from machine_presence.core import Capabilities, DomainValidationError, MachineEndpoint


@dataclass(frozen=True, slots=True)
class MachineConfig:
    id: str
    name: str
    tags: tuple[str, ...] = field(default_factory=tuple)
    capabilities: tuple[str, ...] = field(default_factory=tuple)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_endpoint(self) -> MachineEndpoint:
        try:
            capabilities = Capabilities.from_names(self.capabilities)
            return MachineEndpoint(
                id=self.id,
                name=self.name,
                tags=self.tags,
                capabilities=capabilities,
                metadata=self.metadata,
            )
        except DomainValidationError as exc:
            raise DomainValidationError(f"Machine '{self.id}': {exc}") from exc
