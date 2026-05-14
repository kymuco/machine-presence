from __future__ import annotations

from typing import Protocol

from machine_presence.core import MachineAction, MachineEndpoint


class PowerController(Protocol):
    def status(self, machine: MachineEndpoint) -> MachineAction: ...

    def power_on(self, machine: MachineEndpoint) -> MachineAction: ...

    def power_off(self, machine: MachineEndpoint, *, confirmed: bool = False) -> MachineAction: ...

    def reboot(self, machine: MachineEndpoint, *, confirmed: bool = False) -> MachineAction: ...


class HealthProbe(Protocol):
    def probe(self, machine: MachineEndpoint) -> MachineAction: ...


class RemoteSessionProvider(Protocol):
    def open_session(self, machine: MachineEndpoint) -> MachineAction: ...


class TailscaleStatusProvider(Protocol):
    def status(self, machine: MachineEndpoint) -> MachineAction: ...


class KVMController(Protocol):
    def capture_screen(self, machine: MachineEndpoint) -> MachineAction: ...

    def send_key(
        self,
        machine: MachineEndpoint,
        key: str,
        *,
        confirmed: bool = False,
    ) -> MachineAction: ...

    def send_macro(
        self,
        machine: MachineEndpoint,
        keys: list[str],
        *,
        confirmed: bool = False,
    ) -> MachineAction: ...
