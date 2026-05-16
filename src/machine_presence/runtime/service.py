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
    MachinePresenceEvidence,
    MachinePresenceStatus,
    MachineRegistry,
    MachineState,
    PresenceStatus,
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

    def get_presence(self, machine_id: str) -> MachinePresenceStatus:
        machine = self.get_machine(machine_id)
        checked_at = self._now()
        evidence: list[MachinePresenceEvidence] = []

        try:
            bundle = self._adapters.for_machine(machine_id)
        except Exception as exc:
            evidence.append(
                _exception_evidence(
                    source="adapter_registry",
                    adapter_kind=None,
                    exc=exc,
                    observed_at=checked_at,
                    summary=f"Adapters for {machine.name} could not be inspected.",
                )
            )
            return _presence_from_evidence(machine, evidence, checked_at)

        if machine.capabilities.power_control and bundle.power is not None:
            evidence.append(
                _action_evidence(
                    source="power_status",
                    adapter_kind=bundle.power_kind,
                    observed_at=checked_at,
                    action_factory=lambda: bundle.power.status(machine),
                )
            )

        if machine.capabilities.health_probe and bundle.health is not None:
            evidence.append(
                _action_evidence(
                    source="health_probe",
                    adapter_kind=bundle.health_kind,
                    observed_at=checked_at,
                    action_factory=lambda: bundle.health.probe(machine),
                )
            )

        if bundle.tailscale is not None:
            evidence.append(
                _action_evidence(
                    source="tailscale_status",
                    adapter_kind=bundle.tailscale_kind,
                    observed_at=checked_at,
                    action_factory=lambda: bundle.tailscale.status(machine),
                )
            )

        if machine.remote_profiles:
            evidence.append(_remote_profile_evidence(machine, checked_at))

        return _presence_from_evidence(machine, evidence, checked_at)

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


def _action_evidence(
    *,
    source: str,
    adapter_kind: str | None,
    observed_at: datetime,
    action_factory: Callable[[], MachineAction],
) -> MachinePresenceEvidence:
    try:
        action = action_factory()
    except Exception as exc:
        return _exception_evidence(
            source=source,
            adapter_kind=adapter_kind,
            exc=exc,
            observed_at=observed_at,
            summary=f"{source} check failed before returning an action.",
        )

    status = _presence_status_from_action(action)
    return MachinePresenceEvidence(
        source=source,
        adapter_kind=adapter_kind,
        status=status,
        confidence=_confidence_for_evidence(source, status, action),
        observed_at=observed_at,
        result_status=action.status.value,
        action_type=action.action_type.value,
        data=dict(action.result),
        summary=action.summary or f"{source} returned {action.status.value}.",
    )


def _exception_evidence(
    *,
    source: str,
    adapter_kind: str | None,
    exc: Exception,
    observed_at: datetime,
    summary: str,
) -> MachinePresenceEvidence:
    return MachinePresenceEvidence(
        source=source,
        adapter_kind=adapter_kind,
        status=PresenceStatus.DEGRADED,
        confidence=0.4,
        observed_at=observed_at,
        data={"error_type": type(exc).__name__, "error": str(exc)},
        summary=f"{summary} Error: {exc}",
    )


def _remote_profile_evidence(
    machine: MachineEndpoint,
    observed_at: datetime,
) -> MachinePresenceEvidence:
    profiles = [
        {
            "id": profile.id,
            "type": profile.type.value,
            "label": profile.label,
        }
        for profile in machine.remote_profiles
    ]
    return MachinePresenceEvidence(
        source="remote_profiles",
        status=PresenceStatus.UNKNOWN,
        confidence=0.1,
        observed_at=observed_at,
        data={"profile_count": len(profiles), "profiles": profiles},
        summary=(
            f"{machine.name} has {len(profiles)} remote session profile(s) configured; "
            "this is not proof that the machine is online."
        ),
    )


def _presence_from_evidence(
    machine: MachineEndpoint,
    evidence: list[MachinePresenceEvidence],
    checked_at: datetime,
) -> MachinePresenceStatus:
    if not evidence:
        return MachinePresenceStatus(
            machine_id=machine.id,
            status=PresenceStatus.UNKNOWN,
            confidence=0.0,
            checked_at=checked_at,
            summary=f"{machine.name} has no presence evidence configured.",
        )

    statuses = {item.status for item in evidence}
    online = [item for item in evidence if item.status is PresenceStatus.ONLINE]
    offline = [item for item in evidence if item.status is PresenceStatus.OFFLINE]
    degraded = [item for item in evidence if item.status is PresenceStatus.DEGRADED]

    if online and (offline or degraded):
        status = PresenceStatus.DEGRADED
        summary = f"{machine.name} has mixed presence evidence."
    elif online:
        status = PresenceStatus.ONLINE
        summary = f"{machine.name} appears online."
    elif offline:
        status = PresenceStatus.OFFLINE
        summary = f"{machine.name} appears offline."
    elif degraded:
        status = PresenceStatus.DEGRADED
        summary = f"{machine.name} presence is degraded."
    else:
        status = PresenceStatus.UNKNOWN
        summary = f"{machine.name} presence is unknown."

    confidence = _overall_confidence(status, evidence)
    last_seen = _last_seen_from_evidence(evidence)
    return MachinePresenceStatus(
        machine_id=machine.id,
        status=status,
        confidence=confidence,
        checked_at=checked_at,
        last_seen=last_seen,
        evidence=tuple(evidence),
        summary=_summary_with_evidence_count(summary, statuses, len(evidence)),
    )


def _presence_status_from_action(action: MachineAction) -> PresenceStatus:
    state_status = _presence_status_from_state(action.result.get("state"))
    if state_status is not None:
        return state_status

    tailscale_status = _presence_status_from_tailscale_result(action.result)
    if tailscale_status is not None:
        return tailscale_status

    reachable = action.result.get("reachable")
    if reachable is True:
        return PresenceStatus.ONLINE
    if reachable is False:
        if action.status is ResultStatus.FAILED:
            return PresenceStatus.OFFLINE
        return PresenceStatus.DEGRADED

    if action.status is ResultStatus.SUCCESS:
        return PresenceStatus.UNKNOWN
    if action.status is ResultStatus.UNSUPPORTED:
        return PresenceStatus.UNKNOWN
    if action.status is ResultStatus.PENDING_CONFIRMATION:
        return PresenceStatus.UNKNOWN
    return PresenceStatus.DEGRADED


def _presence_status_from_state(value: object) -> PresenceStatus | None:
    if not isinstance(value, str):
        return None
    try:
        state = MachineState(value)
    except ValueError:
        return None

    if state in {
        MachineState.OS_ONLINE,
        MachineState.REMOTE_ACCESS_READY,
        MachineState.KVM_ONLINE,
    }:
        return PresenceStatus.ONLINE
    if state in {MachineState.OFFLINE, MachineState.POWER_OFF}:
        return PresenceStatus.OFFLINE
    if state in {MachineState.BOOTING, MachineState.DEGRADED, MachineState.ERROR}:
        return PresenceStatus.DEGRADED
    return PresenceStatus.UNKNOWN


def _presence_status_from_tailscale_result(result: dict[str, object]) -> PresenceStatus | None:
    state = result.get("state")
    if state == "online":
        return PresenceStatus.ONLINE
    if state == "offline":
        return PresenceStatus.OFFLINE
    if state in {
        "machine_not_found",
        "tailscale_status_failed",
        "tailscale_status_invalid_json",
    }:
        return PresenceStatus.DEGRADED
    if state == "tailscale_not_installed":
        return PresenceStatus.UNKNOWN

    if result.get("machine_found") is True:
        return PresenceStatus.DEGRADED
    return None


def _confidence_for_evidence(
    source: str,
    status: PresenceStatus,
    action: MachineAction,
) -> float:
    if action.status is ResultStatus.UNSUPPORTED:
        return 0.0
    if source == "health_probe":
        return {
            PresenceStatus.ONLINE: 0.9,
            PresenceStatus.OFFLINE: 0.85,
            PresenceStatus.DEGRADED: 0.65,
            PresenceStatus.UNKNOWN: 0.2,
        }[status]
    if source == "power_status":
        return {
            PresenceStatus.ONLINE: 0.7,
            PresenceStatus.OFFLINE: 0.95,
            PresenceStatus.DEGRADED: 0.6,
            PresenceStatus.UNKNOWN: 0.1,
        }[status]
    if source == "tailscale_status":
        return {
            PresenceStatus.ONLINE: 0.75,
            PresenceStatus.OFFLINE: 0.75,
            PresenceStatus.DEGRADED: 0.5,
            PresenceStatus.UNKNOWN: 0.1,
        }[status]
    return 0.2


def _overall_confidence(
    status: PresenceStatus,
    evidence: list[MachinePresenceEvidence],
) -> float:
    if status is PresenceStatus.DEGRADED:
        decisive_statuses = {
            PresenceStatus.ONLINE,
            PresenceStatus.OFFLINE,
            PresenceStatus.DEGRADED,
        }
        decisive = [
            item.confidence
            for item in evidence
            if item.status in decisive_statuses
        ]
        return max(decisive, default=0.0)
    matching = [item.confidence for item in evidence if item.status is status]
    if matching:
        return max(matching)
    return 0.0


def _last_seen_from_evidence(
    evidence: list[MachinePresenceEvidence],
) -> datetime | None:
    seen = [
        item.observed_at
        for item in evidence
        if item.status is PresenceStatus.ONLINE
        or (item.status is PresenceStatus.DEGRADED and _has_seen_signal(item.data))
    ]
    if not seen:
        return None
    return max(seen)


def _has_seen_signal(data: dict[str, object]) -> bool:
    return data.get("reachable") is True or data.get("machine_found") is True


def _summary_with_evidence_count(
    summary: str,
    statuses: set[PresenceStatus],
    evidence_count: int,
) -> str:
    status_list = ", ".join(sorted(status.value for status in statuses))
    return f"{summary} Evidence: {evidence_count} source(s): {status_list}."
