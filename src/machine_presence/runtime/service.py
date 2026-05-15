from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from machine_presence.adapters import AdapterBundle, AdapterRegistry
from machine_presence.audit import AuditEvent, AuditSink, AuditWriteError, JsonlAuditSink
from machine_presence.config import (
    load_adapter_registry,
    load_audit_log_path,
    load_machine_registry,
)
from machine_presence.core import (
    ActionType,
    DomainValidationError,
    MachineAction,
    MachineEndpoint,
    MachineRegistry,
    RemoteSessionProfile,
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
        audit_sink: AuditSink | None = None,
        requested_by: str = "local",
    ) -> None:
        self._machines = machine_registry
        self._adapters = adapter_registry
        self._confirmation_policy = confirmation_policy or ConfirmationPolicy()
        self._audit_sink = audit_sink or JsonlAuditSink()
        self._requested_by = requested_by

    @classmethod
    def from_config(
        cls,
        config_path: str | Path,
        *,
        audit_log_path: str | Path | None = None,
        requested_by: str = "local",
    ) -> MachinePresenceService:
        audit_path = (
            Path(audit_log_path)
            if audit_log_path is not None
            else load_audit_log_path(config_path)
        )
        return cls(
            machine_registry=load_machine_registry(config_path),
            adapter_registry=load_adapter_registry(config_path),
            audit_sink=JsonlAuditSink(audit_path),
            requested_by=requested_by,
        )

    def list_machines(self) -> list[MachineEndpoint]:
        return self._machines.list_machines()

    @property
    def audit_enabled(self) -> bool:
        return self._audit_sink is not None

    def get_machine(self, machine_id: str) -> MachineEndpoint:
        return self._machines.get(machine_id)

    def get_status(self, machine_id: str) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.power_control:
            if machine.capabilities.health_probe:
                bundle = self._adapters.for_machine(machine_id)
                if bundle.health is not None:
                    return self._record_action(
                        _status_from_probe(machine, bundle.health.probe(machine)),
                        confirmed=False,
                        adapter_kind=bundle.health_kind,
                    )
            return self._record_action(
                _unsupported(machine, ActionType.STATUS, "power_control"),
                confirmed=False,
                adapter_kind=None,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.power is None:
            return self._record_action(
                _unsupported(machine, ActionType.STATUS, "power adapter"),
                confirmed=False,
                adapter_kind=None,
            )
        return self._record_action(
            bundle.power.status(machine),
            confirmed=False,
            adapter_kind=bundle.power_kind,
        )

    def probe(self, machine_id: str) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.health_probe:
            return self._record_action(
                _unsupported(machine, ActionType.PROBE, "health_probe"),
                confirmed=False,
                adapter_kind=None,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.health is None:
            return self._record_action(
                _unsupported(machine, ActionType.PROBE, "health adapter"),
                confirmed=False,
                adapter_kind=None,
            )
        return self._record_action(
            bundle.health.probe(machine),
            confirmed=False,
            adapter_kind=bundle.health_kind,
        )

    def list_remote_sessions(self, machine_id: str) -> list[RemoteSessionProfile]:
        machine = self.get_machine(machine_id)
        return list(machine.remote_profiles)

    def tailscale_status(self, machine_id: str) -> MachineAction:
        machine = self.get_machine(machine_id)
        bundle = self._adapters.for_machine(machine_id)
        if bundle.tailscale is None:
            return self._record_action(
                _unsupported(machine, ActionType.TAILSCALE_STATUS, "tailscale adapter"),
                confirmed=False,
                adapter_kind=None,
            )
        return self._record_action(
            bundle.tailscale.status(machine),
            confirmed=False,
            adapter_kind=bundle.tailscale_kind,
        )

    def power_on(self, machine_id: str) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.power_control:
            return self._record_action(
                _unsupported(machine, ActionType.POWER_ON, "power_control"),
                confirmed=False,
                adapter_kind=None,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.power is None:
            return self._record_action(
                _unsupported(machine, ActionType.POWER_ON, "power adapter"),
                confirmed=False,
                adapter_kind=None,
            )
        return self._record_action(
            bundle.power.power_on(machine),
            confirmed=False,
            adapter_kind=bundle.power_kind,
        )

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

    def open_remote_session(
        self,
        machine_id: str,
        *,
        profile_id: str | None = None,
    ) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.remote_session:
            return self._record_action(
                _unsupported(machine, ActionType.OPEN_REMOTE_SESSION, "remote_session"),
                confirmed=False,
                adapter_kind=None,
            )
        if profile_id is not None:
            profile = _get_remote_profile(machine, profile_id)
            return self._record_action(
                profile.open_action(machine.id),
                confirmed=False,
                adapter_kind=f"remote_profile:{profile.type.value}",
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.remote is None:
            return self._record_action(
                _unsupported(machine, ActionType.OPEN_REMOTE_SESSION, "remote adapter"),
                confirmed=False,
                adapter_kind=None,
            )
        return self._record_action(
            bundle.remote.open_session(machine),
            confirmed=False,
            adapter_kind=bundle.remote_kind,
        )

    def capture_screen(self, machine_id: str) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.kvm_view:
            return self._record_action(
                _unsupported(machine, ActionType.CAPTURE_SCREEN, "kvm_view"),
                confirmed=False,
                adapter_kind=None,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.kvm is None:
            return self._record_action(
                _unsupported(machine, ActionType.CAPTURE_SCREEN, "kvm adapter"),
                confirmed=False,
                adapter_kind=None,
            )
        return self._record_action(
            bundle.kvm.capture_screen(machine),
            confirmed=False,
            adapter_kind=bundle.kvm_kind,
        )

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
            return self._record_action(
                _unsupported(machine, action_type, "power_control"),
                confirmed=confirmed,
                adapter_kind=None,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.power is None:
            return self._record_action(
                _unsupported(machine, action_type, "power adapter"),
                confirmed=confirmed,
                adapter_kind=None,
            )
        policy_result = self._confirmation_policy.apply(
            MachineAction(machine_id=machine.id, action_type=action_type),
            confirmed=confirmed,
        )
        if policy_result is not None:
            return self._record_action(
                policy_result,
                confirmed=confirmed,
                adapter_kind=bundle.power_kind,
            )
        return self._record_action(
            execute(bundle, machine),
            confirmed=confirmed,
            adapter_kind=bundle.power_kind,
        )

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
            return self._record_action(
                _unsupported(machine, action_type, "hid_input"),
                confirmed=confirmed,
                adapter_kind=None,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.kvm is None:
            return self._record_action(
                _unsupported(machine, action_type, "kvm adapter"),
                confirmed=confirmed,
                adapter_kind=None,
            )
        policy_result = self._confirmation_policy.apply(
            MachineAction(machine_id=machine.id, action_type=action_type),
            confirmed=confirmed,
        )
        if policy_result is not None:
            return self._record_action(
                policy_result,
                confirmed=confirmed,
                adapter_kind=bundle.kvm_kind,
            )
        return self._record_action(
            execute(bundle, machine),
            confirmed=confirmed,
            adapter_kind=bundle.kvm_kind,
        )

    def recent_audit_events(self, limit: int = 20) -> list[AuditEvent]:
        return self._audit_sink.read_recent(limit)

    def _record_action(
        self,
        action: MachineAction,
        *,
        confirmed: bool,
        adapter_kind: str | None,
    ) -> MachineAction:
        event = AuditEvent(
            machine_id=action.machine_id,
            action_type=action.action_type,
            requested_by=self._requested_by,
            risk_level=action.risk_level,
            requires_confirmation=action.requires_confirmation,
            confirmed=confirmed,
            result_status=action.status,
            summary=action.summary,
            adapter_kind=adapter_kind,
            message=_event_message(action),
        )
        try:
            self._audit_sink.write(event)
        except AuditWriteError as exc:
            return action.with_result(
                ResultStatus.FAILED,
                result={"audit_error": str(exc)},
                summary=f"Audit log write failed: {exc}",
            )
        return action


def _unsupported(machine: MachineEndpoint, action_type: ActionType, missing: str) -> MachineAction:
    action = MachineAction(machine_id=machine.id, action_type=action_type)
    return action.with_result(
        ResultStatus.UNSUPPORTED,
        result={"missing": missing},
        summary=f"{machine.name} does not support {missing}.",
    )


def _status_from_probe(machine: MachineEndpoint, probe_action: MachineAction) -> MachineAction:
    return MachineAction(machine_id=machine.id, action_type=ActionType.STATUS).with_result(
        probe_action.status,
        result=probe_action.result,
        summary=f"{machine.name} software status from health probe: {probe_action.summary}",
    )


def _get_remote_profile(machine: MachineEndpoint, profile_id: str) -> RemoteSessionProfile:
    for profile in machine.remote_profiles:
        if profile.id == profile_id:
            return profile
    raise DomainValidationError(
        f"Unknown remote session profile '{profile_id}' for machine '{machine.id}'"
    )


def _event_message(action: MachineAction) -> str | None:
    if "audit_error" in action.result:
        return str(action.result["audit_error"])
    if "missing" in action.result:
        return f"Missing {action.result['missing']}"
    return None
