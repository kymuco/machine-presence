from __future__ import annotations

from datetime import UTC, datetime, timedelta

from machine_presence.adapters import (
    AdapterBundle,
    AdapterRegistry,
    MockKVMController,
    MockPowerController,
)
from machine_presence.audit import InMemoryAuditSink
from machine_presence.core import Capabilities, MachineEndpoint, MachineRegistry, ResultStatus
from machine_presence.runtime import ActionRequest, ActionRequestStatus, MachinePresenceService


def test_dangerous_action_creates_pending_request_without_execution() -> None:
    audit_sink = InMemoryAuditSink()
    service = _service(audit_sink=audit_sink)

    request_action = service.reboot("home_pc")
    status = service.get_status("home_pc")
    pending = service.list_pending_actions()

    assert request_action.status is ResultStatus.PENDING_CONFIRMATION
    assert request_action.result["request_id"] == pending[0].request_id
    assert pending[0].status is ActionRequestStatus.PENDING_CONFIRMATION
    assert pending[0].action_type.value == "reboot"
    assert status.result == {"state": "os_online"}
    assert audit_sink.events[0].request_id == pending[0].request_id
    assert audit_sink.events[0].result_status is ResultStatus.PENDING_CONFIRMATION


def test_confirm_pending_action_executes_and_links_audit() -> None:
    audit_sink = InMemoryAuditSink()
    service = _service(audit_sink=audit_sink)
    request_action = service.reboot("home_pc")
    request_id = request_action.result["request_id"]

    executed = service.confirm_action(request_id)
    status = service.get_status("home_pc")

    assert executed.status is ResultStatus.SUCCESS
    assert executed.result["state"] == "booting"
    assert executed.result["request_id"] == request_id
    assert status.result == {"state": "booting"}
    assert service.list_pending_actions() == []
    assert any(
        event.request_id == request_id and event.result_status is ResultStatus.SUCCESS
        for event in audit_sink.events
    )


def test_deny_pending_action_writes_audit_without_execution() -> None:
    audit_sink = InMemoryAuditSink()
    service = _service(audit_sink=audit_sink)
    request_action = service.power_off("home_pc")
    request_id = request_action.result["request_id"]

    denied = service.deny_action(request_id)
    status = service.get_status("home_pc")

    assert denied.status is ResultStatus.DENIED
    assert denied.result["request_id"] == request_id
    assert status.result == {"state": "os_online"}
    assert service.list_pending_actions() == []
    assert any(
        event.request_id == request_id and event.result_status is ResultStatus.DENIED
        for event in audit_sink.events
    )


def test_pending_action_expires_before_confirmation() -> None:
    now = [datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)]
    audit_sink = InMemoryAuditSink()
    service = _service(
        audit_sink=audit_sink,
        clock=lambda: now[0],
        action_request_ttl_seconds=5,
    )
    request_action = service.reboot("home_pc")
    request_id = request_action.result["request_id"]

    now[0] = now[0] + timedelta(seconds=6)
    pending = service.list_pending_actions()
    expired = service.confirm_action(request_id)
    status = service.get_status("home_pc")

    assert pending == []
    assert expired.status is ResultStatus.FAILED
    assert expired.result == {"request_id": request_id, "request_status": "expired"}
    assert status.result == {"state": "os_online"}
    assert any(
        event.request_id == request_id and event.result_status is ResultStatus.FAILED
        for event in audit_sink.events
    )


def test_action_request_serializes_round_trip() -> None:
    created_at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    request = ActionRequest.create(
        machine_id="home_pc",
        action_type="reboot",
        summary="Home PC: reboot requires explicit confirmation.",
        created_at=created_at,
        ttl_seconds=60,
    )

    restored = ActionRequest.from_dict(request.to_dict())

    assert restored == request
    assert restored.to_pending_action().result["request_id"] == request.request_id


def _service(
    *,
    audit_sink: InMemoryAuditSink,
    clock=None,
    action_request_ttl_seconds: float = 300,
) -> MachinePresenceService:
    machine = MachineEndpoint(
        id="home_pc",
        name="Home PC",
        capabilities=Capabilities(power_control=True, hid_input=True),
    )
    return MachinePresenceService(
        MachineRegistry([machine]),
        AdapterRegistry(
            {
                "home_pc": AdapterBundle(
                    power=MockPowerController(initial_state="os_online"),
                    kvm=MockKVMController(),
                    power_kind="mock",
                    kvm_kind="mock",
                )
            }
        ),
        audit_sink=audit_sink,
        clock=clock,
        action_request_ttl_seconds=action_request_ttl_seconds,
    )
