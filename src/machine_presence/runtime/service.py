from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from machine_presence.adapters import AdapterBundle, AdapterRegistry
from machine_presence.config import load_adapter_registry, load_machine_registry
from machine_presence.core import (
    ActionType,
    MachineAction,
    MachineEndpoint,
    MachineRegistry,
    ResultStatus,
)
from machine_presence.runtime.policy import ConfirmationPolicy


class MachinePresenceService:
    def __init__(
        self,
        machine_registry: MachineRegistry,
        adapter_registry: AdapterRegistry,
        *,
        confirmation_policy: ConfirmationPolicy | None = None,
    ) -> None:
        self._machines = machine_registry
        self._adapters = adapter_registry
        self._confirmation_policy = confirmation_policy or ConfirmationPolicy()

    @classmethod
    def from_config(cls, config_path: str | Path) -> MachinePresenceService:
        return cls(
            machine_registry=load_machine_registry(config_path),
            adapter_registry=load_adapter_registry(config_path),
        )

    def list_machines(self) -> list[MachineEndpoint]:
        return self._machines.list_machines()

    def get_machine(self, machine_id: str) -> MachineEndpoint:
        return self._machines.get(machine_id)

    def get_status(self, machine_id: str) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.power_control:
            return _unsupported(machine, ActionType.STATUS, "power_control")
        bundle = self._adapters.for_machine(machine_id)
        if bundle.power is None:
            return _unsupported(machine, ActionType.STATUS, "power adapter")
        return bundle.power.status(machine)

    def probe(self, machine_id: str) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.health_probe:
            return _unsupported(machine, ActionType.PROBE, "health_probe")
        bundle = self._adapters.for_machine(machine_id)
        if bundle.health is None:
            return _unsupported(machine, ActionType.PROBE, "health adapter")
        return bundle.health.probe(machine)

    def power_on(self, machine_id: str) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.power_control:
            return _unsupported(machine, ActionType.POWER_ON, "power_control")
        bundle = self._adapters.for_machine(machine_id)
        if bundle.power is None:
            return _unsupported(machine, ActionType.POWER_ON, "power adapter")
        return bundle.power.power_on(machine)

    def power_off(self, machine_id: str, *, confirmed: bool = False) -> MachineAction:
        return self._confirmed_power_action(
            machine_id,
            ActionType.POWER_OFF,
            lambda bundle, machine: bundle.power.power_off(machine, confirmed=confirmed),
            confirmed=confirmed,
        )

    def reboot(self, machine_id: str, *, confirmed: bool = False) -> MachineAction:
        return self._confirmed_power_action(
            machine_id,
            ActionType.REBOOT,
            lambda bundle, machine: bundle.power.reboot(machine, confirmed=confirmed),
            confirmed=confirmed,
        )

    def open_remote_session(self, machine_id: str) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.remote_session:
            return _unsupported(machine, ActionType.OPEN_REMOTE_SESSION, "remote_session")
        bundle = self._adapters.for_machine(machine_id)
        if bundle.remote is None:
            return _unsupported(machine, ActionType.OPEN_REMOTE_SESSION, "remote adapter")
        return bundle.remote.open_session(machine)

    def capture_screen(self, machine_id: str) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.kvm_view:
            return _unsupported(machine, ActionType.CAPTURE_SCREEN, "kvm_view")
        bundle = self._adapters.for_machine(machine_id)
        if bundle.kvm is None:
            return _unsupported(machine, ActionType.CAPTURE_SCREEN, "kvm adapter")
        return bundle.kvm.capture_screen(machine)

    def send_key(
        self,
        machine_id: str,
        key: str,
        *,
        confirmed: bool = False,
    ) -> MachineAction:
        return self._confirmed_kvm_action(
            machine_id,
            ActionType.SEND_KEY,
            lambda bundle, machine: bundle.kvm.send_key(machine, key, confirmed=confirmed),
            confirmed=confirmed,
        )

    def send_macro(
        self,
        machine_id: str,
        keys: list[str],
        *,
        confirmed: bool = False,
    ) -> MachineAction:
        return self._confirmed_kvm_action(
            machine_id,
            ActionType.SEND_MACRO,
            lambda bundle, machine: bundle.kvm.send_macro(machine, keys, confirmed=confirmed),
            confirmed=confirmed,
        )

    def _confirmed_power_action(
        self,
        machine_id: str,
        action_type: ActionType,
        execute: Callable[[AdapterBundle, MachineEndpoint], MachineAction],
        *,
        confirmed: bool,
    ) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.power_control:
            return _unsupported(machine, action_type, "power_control")
        bundle = self._adapters.for_machine(machine_id)
        if bundle.power is None:
            return _unsupported(machine, action_type, "power adapter")
        policy_result = self._confirmation_policy.apply(
            MachineAction(machine_id=machine.id, action_type=action_type),
            confirmed=confirmed,
        )
        if policy_result is not None:
            return policy_result
        return execute(bundle, machine)

    def _confirmed_kvm_action(
        self,
        machine_id: str,
        action_type: ActionType,
        execute: Callable[[AdapterBundle, MachineEndpoint], MachineAction],
        *,
        confirmed: bool,
    ) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.hid_input:
            return _unsupported(machine, action_type, "hid_input")
        bundle = self._adapters.for_machine(machine_id)
        if bundle.kvm is None:
            return _unsupported(machine, action_type, "kvm adapter")
        policy_result = self._confirmation_policy.apply(
            MachineAction(machine_id=machine.id, action_type=action_type),
            confirmed=confirmed,
        )
        if policy_result is not None:
            return policy_result
        return execute(bundle, machine)


def _unsupported(machine: MachineEndpoint, action_type: ActionType, missing: str) -> MachineAction:
    action = MachineAction(machine_id=machine.id, action_type=action_type)
    return action.with_result(
        ResultStatus.UNSUPPORTED,
        result={"missing": missing},
        summary=f"{machine.name} does not support {missing}.",
    )
