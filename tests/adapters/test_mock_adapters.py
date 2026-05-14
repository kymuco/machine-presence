from __future__ import annotations

import pytest

from machine_presence.adapters import (
    AdapterConfigError,
    AdapterRegistry,
    MockHealthProbe,
    MockKVMController,
    MockPowerController,
    MockRemoteSessionProvider,
)
from machine_presence.config import load_adapter_registry, load_machine_registry
from machine_presence.core import (
    ActionType,
    Capabilities,
    MachineEndpoint,
    MachineState,
    ResultStatus,
)


def test_mock_power_controller_status_and_power_on_are_deterministic() -> None:
    machine = _machine()
    controller = MockPowerController(initial_state=MachineState.POWER_OFF)

    status = controller.status(machine)
    power_on = controller.power_on(machine)
    next_status = controller.status(machine)

    assert status.action_type is ActionType.STATUS
    assert status.status is ResultStatus.SUCCESS
    assert status.result == {"state": "power_off"}
    assert power_on.status is ResultStatus.SUCCESS
    assert power_on.result == {"state": "booting"}
    assert next_status.result == {"state": "booting"}


def test_mock_power_controller_dangerous_actions_wait_for_confirmation() -> None:
    machine = _machine()
    controller = MockPowerController(initial_state="os_online")

    power_off = controller.power_off(machine)
    reboot = controller.reboot(machine)

    assert power_off.requires_confirmation is True
    assert power_off.status is ResultStatus.PENDING_CONFIRMATION
    assert "no power action ran" in power_off.summary
    assert reboot.requires_confirmation is True
    assert reboot.status is ResultStatus.PENDING_CONFIRMATION
    assert controller.status(machine).result == {"state": "os_online"}


def test_mock_health_probe_reports_reachable_and_unreachable() -> None:
    machine = _machine()

    reachable = MockHealthProbe(reachable=True).probe(machine)
    unreachable = MockHealthProbe(reachable=False).probe(machine)

    assert reachable.status is ResultStatus.SUCCESS
    assert reachable.result == {"reachable": True, "state": "os_online"}
    assert unreachable.status is ResultStatus.FAILED
    assert unreachable.result == {"reachable": False, "state": "offline"}


def test_mock_remote_session_returns_configured_url() -> None:
    machine = _machine()
    provider = MockRemoteSessionProvider(url="https://example.invalid/session/home_pc")

    action = provider.open_session(machine)

    assert action.status is ResultStatus.SUCCESS
    assert action.result == {"url": "https://example.invalid/session/home_pc"}
    assert "Mock remote session" in action.summary


def test_mock_kvm_capture_and_input_do_not_send_real_input() -> None:
    machine = _machine()
    controller = MockKVMController(screen_text="screen")

    capture = controller.capture_screen(machine)
    key = controller.send_key(machine, "CTRL+ALT+DEL")
    macro = controller.send_macro(machine, ["CTRL", "ALT", "DEL"])

    assert capture.status is ResultStatus.SUCCESS
    assert capture.result == {"format": "text/plain", "content": "screen:home_pc"}
    assert key.requires_confirmation is True
    assert key.status is ResultStatus.PENDING_CONFIRMATION
    assert key.result == {"key": "CTRL+ALT+DEL", "sent": False}
    assert macro.requires_confirmation is True
    assert macro.status is ResultStatus.PENDING_CONFIRMATION
    assert macro.result == {"keys": ["CTRL", "ALT", "DEL"], "sent": False}


def test_adapter_registry_builds_mock_adapters_from_config() -> None:
    machines = load_machine_registry("examples/machine_presence.toml")
    adapters = load_adapter_registry("examples/machine_presence.toml")
    machine = machines.get("home_pc")
    bundle = adapters.for_machine("home_pc")

    assert bundle.power is not None
    assert bundle.health is not None
    assert bundle.remote is not None
    assert bundle.kvm is not None
    assert bundle.power.status(machine).result == {"state": "power_off"}
    assert bundle.health.probe(machine).status is ResultStatus.SUCCESS
    assert bundle.remote.open_session(machine).result["url"].endswith("/home_pc")
    assert bundle.kvm.capture_screen(machine).result["content"] == "mock-screen:home_pc"


def test_adapter_registry_rejects_unknown_adapter_kind() -> None:
    with pytest.raises(AdapterConfigError, match="unsupported power adapter kind 'wol'"):
        AdapterRegistry.from_config({"home_pc": {"power": {"kind": "wol"}}})


def test_adapter_registry_reports_missing_machine_adapters() -> None:
    registry = AdapterRegistry.from_config({})

    with pytest.raises(AdapterConfigError, match="No adapters configured"):
        registry.for_machine("missing")


def _machine() -> MachineEndpoint:
    return MachineEndpoint(
        id="home_pc",
        name="Home PC",
        capabilities=Capabilities(
            power_control=True,
            remote_session=True,
            health_probe=True,
            kvm_view=True,
            hid_input=True,
        ),
    )
