from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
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
from machine_presence.runtime.requests import (
    DEFAULT_ACTION_REQUEST_PATH,
    DEFAULT_ACTION_REQUEST_TTL_SECONDS,
    ActionRequest,
    ActionRequestStatus,
    InMemoryActionRequestStore,
    JsonActionRequestStore,
)


class MachinePresenceService:
    def __init__(
        self,
        machine_registry: MachineRegistry,
        adapter_registry: AdapterRegistry,
        *,
        confirmation_policy: ConfirmationPolicy | None = None,
        audit_sink: AuditSink | None = None,
        action_request_store: InMemoryActionRequestStore | JsonActionRequestStore | None = None,
        action_request_ttl_seconds: float = DEFAULT_ACTION_REQUEST_TTL_SECONDS,
        clock: Callable[[], datetime] | None = None,
        requested_by: str = "local",
    ) -> None:
        if action_request_ttl_seconds <= 0:
            raise DomainValidationError("action_request_ttl_seconds must be positive")
        self._machines = machine_registry
        self._adapters = adapter_registry
        self._confirmation_policy = confirmation_policy or ConfirmationPolicy()
        self._audit_sink = audit_sink or JsonlAuditSink()
        self._action_requests = action_request_store or InMemoryActionRequestStore()
        self._action_request_ttl_seconds = action_request_ttl_seconds
        self._clock = clock or (lambda: datetime.now(UTC))
        self._requested_by = requested_by

    @classmethod
    def from_config(
        cls,
        config_path: str | Path,
        *,
        audit_log_path: str | Path | None = None,
        action_store_path: str | Path | None = None,
        requested_by: str = "local",
    ) -> MachinePresenceService:
        audit_path = (
            Path(audit_log_path)
            if audit_log_path is not None
            else load_audit_log_path(config_path)
        )
        action_store = JsonActionRequestStore(
            Path(action_store_path)
            if action_store_path is not None
            else DEFAULT_ACTION_REQUEST_PATH
        )
        return cls(
            machine_registry=load_machine_registry(config_path),
            adapter_registry=load_adapter_registry(config_path),
            audit_sink=JsonlAuditSink(audit_path),
            action_request_store=action_store,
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
        if (
            bundle.power_kind == "wake_on_lan"
            and machine.capabilities.health_probe
            and bundle.health is not None
        ):
            return self._record_action(
                _status_from_probe(machine, bundle.health.probe(machine)),
                confirmed=False,
                adapter_kind=bundle.health_kind,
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

    def power_on(self, machine_id: str, *, confirmed: bool = False) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.power_control:
            return self._record_action(
                _unsupported(machine, ActionType.POWER_ON, "power_control"),
                confirmed=confirmed,
                adapter_kind=None,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.power is None:
            return self._record_action(
                _unsupported(machine, ActionType.POWER_ON, "power adapter"),
                confirmed=confirmed,
                adapter_kind=None,
            )
        if bundle.power_kind in {"http_power", "wake_on_lan"}:
            if not confirmed:
                return self._create_action_request(
                    machine=machine,
                    action_type=ActionType.POWER_ON,
                    adapter_kind=bundle.power_kind,
                    payload={},
                )
            return self._execute_power_action(
                machine_id,
                ActionType.POWER_ON,
                request_id=None,
            )
        return self._record_action(
            bundle.power.power_on(machine),
            confirmed=confirmed,
            adapter_kind=bundle.power_kind,
        )

    def power_off(self, machine_id: str, *, confirmed: bool = False) -> MachineAction:
        return self._request_power_action(machine_id, ActionType.POWER_OFF)

    def reboot(self, machine_id: str, *, confirmed: bool = False) -> MachineAction:
        return self._request_power_action(machine_id, ActionType.REBOOT)

    def list_pending_actions(self) -> list[ActionRequest]:
        self._expire_pending_requests()
        return [
            request
            for request in self._action_requests.list()
            if request.status is ActionRequestStatus.PENDING_CONFIRMATION
        ]

    def confirm_action(self, request_id: str) -> MachineAction:
        request = self._action_requests.get(request_id)
        expired_action = self._expire_request_if_needed(request)
        if expired_action is not None:
            return expired_action
        if request.status is ActionRequestStatus.EXPIRED:
            return self._expired_request_action(request)
        if request.status is not ActionRequestStatus.PENDING_CONFIRMATION:
            return self._request_not_pending_action(request)

        if request.action_type is ActionType.POWER_ON:
            action = self._execute_power_action(
                request.machine_id,
                ActionType.POWER_ON,
                request_id=request.request_id,
            )
        elif request.action_type is ActionType.POWER_OFF:
            action = self._execute_power_action(
                request.machine_id,
                ActionType.POWER_OFF,
                request_id=request.request_id,
            )
        elif request.action_type is ActionType.REBOOT:
            action = self._execute_power_action(
                request.machine_id,
                ActionType.REBOOT,
                request_id=request.request_id,
            )
        elif request.action_type is ActionType.SEND_KEY:
            action = self._execute_kvm_action(
                request.machine_id,
                ActionType.SEND_KEY,
                payload=request.payload,
                request_id=request.request_id,
            )
        elif request.action_type is ActionType.SEND_MACRO:
            action = self._execute_kvm_action(
                request.machine_id,
                ActionType.SEND_MACRO,
                payload=request.payload,
                request_id=request.request_id,
            )
        else:
            action = MachineAction(
                machine_id=request.machine_id,
                action_type=request.action_type,
            ).with_result(
                ResultStatus.UNSUPPORTED,
                result={"request_id": request.request_id},
                summary=f"Action request {request.request_id} cannot be confirmed.",
            )

        self._action_requests.save(request.with_status(ActionRequestStatus.EXECUTED))
        return action.with_result(
            action.status,
            result={**action.result, "request_id": request.request_id},
            summary=action.summary,
        )

    def deny_action(self, request_id: str) -> MachineAction:
        request = self._action_requests.get(request_id)
        expired_action = self._expire_request_if_needed(request)
        if expired_action is not None:
            return expired_action
        if request.status is ActionRequestStatus.EXPIRED:
            return self._expired_request_action(request)
        if request.status is not ActionRequestStatus.PENDING_CONFIRMATION:
            return self._request_not_pending_action(request)

        denied = request.with_status(ActionRequestStatus.DENIED)
        self._action_requests.save(denied)
        action = MachineAction(
            machine_id=request.machine_id,
            action_type=request.action_type,
            risk_level=request.risk_level,
            requires_confirmation=True,
        ).with_result(
            ResultStatus.DENIED,
            result={
                "request_id": request.request_id,
                "request_status": denied.status.value,
            },
            summary=f"Action request {request.request_id} was denied; no action executed.",
        )
        return self._record_action(
            action,
            confirmed=False,
            adapter_kind=None,
            request_id=request.request_id,
        )

    def _request_power_action(
        self,
        machine_id: str,
        action_type: ActionType,
    ) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.power_control:
            return self._record_action(
                _unsupported(machine, action_type, "power_control"),
                confirmed=False,
                adapter_kind=None,
                request_id=None,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.power is None:
            return self._record_action(
                _unsupported(machine, action_type, "power adapter"),
                confirmed=False,
                adapter_kind=None,
                request_id=None,
            )
        if bundle.power_kind == "wake_on_lan" and action_type in {
            ActionType.POWER_OFF,
            ActionType.REBOOT,
        }:
            action = (
                bundle.power.power_off(machine, confirmed=True)
                if action_type is ActionType.POWER_OFF
                else bundle.power.reboot(machine, confirmed=True)
            )
            return self._record_action(
                action,
                confirmed=False,
                adapter_kind=bundle.power_kind,
                request_id=None,
            )
        return self._create_action_request(
            machine=machine,
            action_type=action_type,
            adapter_kind=bundle.power_kind,
            payload={},
        )

    def _execute_power_action(
        self,
        machine_id: str,
        action_type: ActionType,
        *,
        request_id: str | None,
    ) -> MachineAction:
        def execute(bundle: AdapterBundle, machine: MachineEndpoint) -> MachineAction:
            if action_type is ActionType.POWER_ON:
                return bundle.power.power_on(machine)
            if action_type is ActionType.POWER_OFF:
                return bundle.power.power_off(machine, confirmed=True)
            return bundle.power.reboot(machine, confirmed=True)

        return self._confirmed_power_action(
            machine_id,
            action_type,
            execute,
            confirmed=True,
            request_id=request_id,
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
        return self._request_kvm_action(machine_id, ActionType.SEND_KEY, payload={"key": key})

    def send_macro(
        self,
        machine_id: str,
        keys: list[str],
        *,
        confirmed: bool = False,
    ) -> MachineAction:
        return self._request_kvm_action(
            machine_id,
            ActionType.SEND_MACRO,
            payload={"keys": list(keys)},
        )

    def _request_kvm_action(
        self,
        machine_id: str,
        action_type: ActionType,
        *,
        payload: dict[str, object],
    ) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.hid_input:
            return self._record_action(
                _unsupported(machine, action_type, "hid_input"),
                confirmed=False,
                adapter_kind=None,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.kvm is None:
            return self._record_action(
                _unsupported(machine, action_type, "kvm adapter"),
                confirmed=False,
                adapter_kind=None,
            )
        return self._create_action_request(
            machine=machine,
            action_type=action_type,
            adapter_kind=bundle.kvm_kind,
            payload=payload,
        )

    def _execute_kvm_action(
        self,
        machine_id: str,
        action_type: ActionType,
        *,
        payload: dict[str, object],
        request_id: str | None,
    ) -> MachineAction:
        if action_type is ActionType.SEND_KEY:
            key = payload.get("key")
            if not isinstance(key, str) or not key.strip():
                return MachineAction(machine_id=machine_id, action_type=action_type).with_result(
                    ResultStatus.FAILED,
                    result={"request_id": request_id},
                    summary="Action request is missing a key payload.",
                )
            return self._confirmed_kvm_action(
                machine_id,
                action_type,
                lambda bundle, machine: bundle.kvm.send_key(machine, key, confirmed=True),
                confirmed=True,
                request_id=request_id,
            )

        keys = payload.get("keys")
        if (
            action_type is not ActionType.SEND_MACRO
            or not isinstance(keys, list)
            or not all(isinstance(key, str) and key.strip() for key in keys)
        ):
            return MachineAction(machine_id=machine_id, action_type=action_type).with_result(
                ResultStatus.FAILED,
                result={"request_id": request_id},
                summary="Action request is missing a macro payload.",
            )
        return self._confirmed_kvm_action(
            machine_id,
            action_type,
            lambda bundle, machine: bundle.kvm.send_macro(machine, keys, confirmed=True),
            confirmed=True,
            request_id=request_id,
        )

    def _confirmed_power_action(
        self,
        machine_id: str,
        action_type: ActionType,
        execute: Callable[[AdapterBundle, MachineEndpoint], MachineAction],
        *,
        confirmed: bool,
        request_id: str | None = None,
    ) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.power_control:
            return self._record_action(
                _unsupported(machine, action_type, "power_control"),
                confirmed=confirmed,
                adapter_kind=None,
                request_id=request_id,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.power is None:
            return self._record_action(
                _unsupported(machine, action_type, "power adapter"),
                confirmed=confirmed,
                adapter_kind=None,
                request_id=request_id,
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
                request_id=request_id,
            )
        return self._record_action(
            execute(bundle, machine),
            confirmed=confirmed,
            adapter_kind=bundle.power_kind,
            request_id=request_id,
        )

    def _confirmed_kvm_action(
        self,
        machine_id: str,
        action_type: ActionType,
        execute: Callable[[AdapterBundle, MachineEndpoint], MachineAction],
        *,
        confirmed: bool,
        request_id: str | None = None,
    ) -> MachineAction:
        machine = self.get_machine(machine_id)
        if not machine.capabilities.hid_input:
            return self._record_action(
                _unsupported(machine, action_type, "hid_input"),
                confirmed=confirmed,
                adapter_kind=None,
                request_id=request_id,
            )
        bundle = self._adapters.for_machine(machine_id)
        if bundle.kvm is None:
            return self._record_action(
                _unsupported(machine, action_type, "kvm adapter"),
                confirmed=confirmed,
                adapter_kind=None,
                request_id=request_id,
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
                request_id=request_id,
            )
        return self._record_action(
            execute(bundle, machine),
            confirmed=confirmed,
            adapter_kind=bundle.kvm_kind,
            request_id=request_id,
        )

    def _create_action_request(
        self,
        *,
        machine: MachineEndpoint,
        action_type: ActionType,
        adapter_kind: str | None,
        payload: dict[str, object],
    ) -> MachineAction:
        request = ActionRequest.create(
            machine_id=machine.id,
            action_type=action_type,
            summary=f"{machine.name}: {action_type.value} requires explicit confirmation.",
            created_at=self._now(),
            ttl_seconds=self._action_request_ttl_seconds,
            payload=payload,
        )
        self._action_requests.save(request)
        return self._record_action(
            request.to_pending_action(),
            confirmed=False,
            adapter_kind=adapter_kind,
            request_id=request.request_id,
        )

    def _expire_pending_requests(self) -> None:
        for request in self._action_requests.list():
            if request.is_pending() and request.is_expired(self._now()):
                self._action_requests.save(request.with_status(ActionRequestStatus.EXPIRED))

    def _expire_request_if_needed(self, request: ActionRequest) -> MachineAction | None:
        if not request.is_pending() or not request.is_expired(self._now()):
            return None

        expired = request.with_status(ActionRequestStatus.EXPIRED)
        self._action_requests.save(expired)
        return self._expired_request_action(expired)

    def _expired_request_action(self, request: ActionRequest) -> MachineAction:
        action = MachineAction(
            machine_id=request.machine_id,
            action_type=request.action_type,
            risk_level=request.risk_level,
            requires_confirmation=True,
        ).with_result(
            ResultStatus.FAILED,
            result={
                "request_id": request.request_id,
                "request_status": ActionRequestStatus.EXPIRED.value,
            },
            summary=f"Action request {request.request_id} expired; no action executed.",
        )
        return self._record_action(
            action,
            confirmed=False,
            adapter_kind=None,
            request_id=request.request_id,
        )

    def _request_not_pending_action(self, request: ActionRequest) -> MachineAction:
        return MachineAction(
            machine_id=request.machine_id,
            action_type=request.action_type,
            risk_level=request.risk_level,
            requires_confirmation=True,
        ).with_result(
            ResultStatus.FAILED,
            result={
                "request_id": request.request_id,
                "request_status": request.status.value,
            },
            summary=f"Action request {request.request_id} is {request.status.value}.",
        )

    def recent_audit_events(self, limit: int = 20) -> list[AuditEvent]:
        return self._audit_sink.read_recent(limit)

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    def _record_action(
        self,
        action: MachineAction,
        *,
        confirmed: bool,
        adapter_kind: str | None,
        request_id: str | None = None,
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
            request_id=request_id,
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
