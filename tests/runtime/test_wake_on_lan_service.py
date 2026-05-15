from __future__ import annotations

from machine_presence.adapters import (
    AdapterBundle,
    AdapterRegistry,
    MockHealthProbe,
    WakeOnLanPowerController,
    build_magic_packet,
)
from machine_presence.audit import InMemoryAuditSink
from machine_presence.core import (
    ActionType,
    Capabilities,
    MachineEndpoint,
    MachineRegistry,
    ResultStatus,
)
from machine_presence.runtime import MachinePresenceService


class FakeWakeOnLanSender:
    def __init__(self) -> None:
        self.calls: list[tuple[bytes, str, int]] = []

    def send(self, packet: bytes, *, broadcast: str, port: int) -> None:
        self.calls.append((packet, broadcast, port))


def test_wake_on_lan_power_on_requires_confirmation_and_logs_execution() -> None:
    sender = FakeWakeOnLanSender()
    audit_sink = InMemoryAuditSink()
    service = _service(sender=sender, audit_sink=audit_sink)

    pending = service.power_on("home_pc")
    request_id = pending.result["request_id"]
    assert sender.calls == []

    executed = service.confirm_action(request_id)

    assert pending.status is ResultStatus.PENDING_CONFIRMATION
    assert pending.requires_confirmation is True
    assert sender.calls == [
        (build_magic_packet("AA:BB:CC:DD:EE:FF"), "192.168.1.255", 9)
    ]
    assert executed.status is ResultStatus.SUCCESS
    assert executed.result["sent"] is True
    assert executed.result["request_id"] == request_id
    assert audit_sink.events[0].action_type is ActionType.POWER_ON
    assert audit_sink.events[0].result_status is ResultStatus.PENDING_CONFIRMATION
    assert audit_sink.events[1].request_id == request_id
    assert audit_sink.events[1].result_status is ResultStatus.SUCCESS


def test_wake_on_lan_power_on_with_explicit_confirmation_sends_immediately() -> None:
    sender = FakeWakeOnLanSender()
    service = _service(sender=sender)

    action = service.power_on("home_pc", confirmed=True)

    assert action.status is ResultStatus.SUCCESS
    assert action.result["sent"] is True
    assert sender.calls == [
        (build_magic_packet("AA:BB:CC:DD:EE:FF"), "192.168.1.255", 9)
    ]


def test_wake_on_lan_power_off_and_reboot_are_unsupported_without_pending_request() -> None:
    sender = FakeWakeOnLanSender()
    service = _service(sender=sender)

    power_off = service.power_off("home_pc")
    reboot = service.reboot("home_pc")

    assert power_off.status is ResultStatus.UNSUPPORTED
    assert reboot.status is ResultStatus.UNSUPPORTED
    assert service.list_pending_actions() == []
    assert sender.calls == []


def test_wake_on_lan_status_uses_health_probe_when_configured() -> None:
    service = _service(sender=FakeWakeOnLanSender())

    status = service.get_status("home_pc")

    assert status.status is ResultStatus.SUCCESS
    assert status.result == {"reachable": True, "state": "os_online"}
    assert "software status from health probe" in status.summary


def _service(
    *,
    sender: FakeWakeOnLanSender,
    audit_sink: InMemoryAuditSink | None = None,
) -> MachinePresenceService:
    machine = MachineEndpoint(
        id="home_pc",
        name="Home PC",
        capabilities=Capabilities(power_control=True, health_probe=True),
    )
    return MachinePresenceService(
        MachineRegistry([machine]),
        AdapterRegistry(
            {
                "home_pc": AdapterBundle(
                    power=WakeOnLanPowerController(
                        mac="AA:BB:CC:DD:EE:FF",
                        broadcast="192.168.1.255",
                        port=9,
                        sender=sender,
                    ),
                    health=MockHealthProbe(reachable=True),
                    power_kind="wake_on_lan",
                    health_kind="mock",
                )
            }
        ),
        audit_sink=audit_sink or InMemoryAuditSink(),
    )
