from __future__ import annotations

import pytest

from machine_presence.adapters import (
    AdapterRegistry,
    WakeOnLanPowerController,
    build_magic_packet,
)
from machine_presence.config import load_adapter_registry
from machine_presence.core import ActionType, Capabilities, MachineEndpoint, ResultStatus


class FakeWakeOnLanSender:
    def __init__(self) -> None:
        self.calls: list[tuple[bytes, str, int]] = []

    def send(self, packet: bytes, *, broadcast: str, port: int) -> None:
        self.calls.append((packet, broadcast, port))


class FailingWakeOnLanSender:
    def send(self, packet: bytes, *, broadcast: str, port: int) -> None:
        raise OSError("network unavailable")


def test_magic_packet_is_built_from_mac_address() -> None:
    packet = build_magic_packet("AA:BB:CC:DD:EE:FF")

    assert len(packet) == 102
    assert packet[:6] == b"\xff" * 6
    assert packet[6:] == bytes.fromhex("AABBCCDDEEFF") * 16


def test_magic_packet_accepts_common_mac_formats() -> None:
    expected = build_magic_packet("AA:BB:CC:DD:EE:FF")

    assert build_magic_packet("AA-BB-CC-DD-EE-FF") == expected
    assert build_magic_packet("AABBCCDDEEFF") == expected


def test_invalid_mac_address_is_rejected() -> None:
    with pytest.raises(ValueError, match="12 hexadecimal digits"):
        build_magic_packet("AA:BB:CC")


def test_wake_on_lan_power_on_uses_sender_without_other_side_effects() -> None:
    machine = _machine()
    sender = FakeWakeOnLanSender()
    controller = WakeOnLanPowerController(
        mac="aa:bb:cc:dd:ee:ff",
        broadcast="192.168.1.255",
        port=7,
        sender=sender,
    )

    action = controller.power_on(machine)

    assert action.action_type is ActionType.POWER_ON
    assert action.status is ResultStatus.SUCCESS
    assert action.result == {
        "mac": "AA:BB:CC:DD:EE:FF",
        "broadcast": "192.168.1.255",
        "port": 7,
        "sent": True,
    }
    assert sender.calls == [
        (build_magic_packet("AA:BB:CC:DD:EE:FF"), "192.168.1.255", 7)
    ]


def test_wake_on_lan_send_failure_returns_failed_action() -> None:
    action = WakeOnLanPowerController(
        mac="AA:BB:CC:DD:EE:FF",
        sender=FailingWakeOnLanSender(),
    ).power_on(_machine())

    assert action.status is ResultStatus.FAILED
    assert action.result["sent"] is False
    assert "network unavailable" in action.summary


def test_wake_on_lan_unsupported_actions_do_not_send_packets() -> None:
    machine = _machine()
    sender = FakeWakeOnLanSender()
    controller = WakeOnLanPowerController(mac="AA:BB:CC:DD:EE:FF", sender=sender)

    status = controller.status(machine)
    power_off = controller.power_off(machine, confirmed=True)
    reboot = controller.reboot(machine, confirmed=True)

    assert status.status is ResultStatus.UNSUPPORTED
    assert status.result == {"reason": "wake_on_lan_status_unavailable"}
    assert power_off.status is ResultStatus.UNSUPPORTED
    assert power_off.result == {"reason": "wake_on_lan_power_off_unsupported"}
    assert reboot.status is ResultStatus.UNSUPPORTED
    assert reboot.result == {"reason": "wake_on_lan_reboot_unsupported"}
    assert sender.calls == []


def test_adapter_registry_builds_wake_on_lan_power_adapter() -> None:
    registry = AdapterRegistry.from_config(
        {
            "home_pc": {
                "power": {
                    "kind": "wake_on_lan",
                    "mac": "AA:BB:CC:DD:EE:FF",
                    "broadcast": "192.168.1.255",
                    "port": 9,
                }
            }
        }
    )

    bundle = registry.for_machine("home_pc")

    assert isinstance(bundle.power, WakeOnLanPowerController)
    assert bundle.power_kind == "wake_on_lan"


def test_wake_on_lan_example_config_loads_adapter() -> None:
    bundle = load_adapter_registry("examples/wake_on_lan.toml").for_machine("wol_pc")

    assert isinstance(bundle.power, WakeOnLanPowerController)
    assert bundle.power_kind == "wake_on_lan"


def _machine() -> MachineEndpoint:
    return MachineEndpoint(
        id="home_pc",
        name="Home PC",
        capabilities=Capabilities(power_control=True),
    )
