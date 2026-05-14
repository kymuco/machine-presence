from __future__ import annotations

from collections.abc import Iterable

from machine_presence.core.errors import DomainValidationError
from machine_presence.core.models import MachineEndpoint


class MachineRegistry:
    def __init__(self, machines: Iterable[MachineEndpoint]) -> None:
        self._machines_by_id = _index_machines(machines)

    def list_machines(self) -> list[MachineEndpoint]:
        return list(self._machines_by_id.values())

    def get(self, machine_id: str) -> MachineEndpoint:
        try:
            return self._machines_by_id[machine_id]
        except KeyError as exc:
            raise DomainValidationError(f"Unknown machine id: {machine_id}") from exc

    def get_or_none(self, machine_id: str) -> MachineEndpoint | None:
        return self._machines_by_id.get(machine_id)

    def __len__(self) -> int:
        return len(self._machines_by_id)


def _index_machines(machines: Iterable[MachineEndpoint]) -> dict[str, MachineEndpoint]:
    machines_by_id: dict[str, MachineEndpoint] = {}

    for machine in machines:
        if not isinstance(machine, MachineEndpoint):
            raise DomainValidationError("registry accepts only MachineEndpoint instances")
        if machine.id in machines_by_id:
            raise DomainValidationError(f"Duplicate machine id: {machine.id}")
        machines_by_id[machine.id] = machine

    return machines_by_id
