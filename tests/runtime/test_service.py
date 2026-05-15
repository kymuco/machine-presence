from __future__ import annotations

from machine_presence.adapters import (
    AdapterBundle,
    AdapterRegistry,
    MockHealthProbe,
    MockKVMController,
    MockPowerController,
    MockRemoteSessionProvider,
)
from machine_presence.audit import InMemoryAuditSink
from machine_presence.core import (
    Capabilities,
    MachineEndpoint,
    MachineRegistry,
    RemoteSessionProfile,
    ResultStatus,
)
from machine_presence.runtime import MachinePresenceService


def test_service_loads_from_config_and_runs_mock_actions(tmp_path) -> None:
    service = MachinePresenceService.from_config(
        "examples/machine_presence.toml",
        audit_log_path=tmp_path / "audit.jsonl",
    )

    machines = service.list_machines()
    status = service.get_status("home_pc")
    probe = service.probe("home_pc")
    session = service.open_remote_session("home_pc")
    capture = service.capture_screen("home_pc")

    assert [machine.id for machine in machines] == ["home_pc", "mock_server"]
    assert status.status is ResultStatus.SUCCESS
    assert status.result == {"state": "power_off"}
    assert probe.result == {"reachable": True, "state": "os_online"}
    assert session.result["url"] == "https://example.invalid/session/home_pc"
    assert capture.result == {"format": "text/plain", "content": "mock-screen:home_pc"}


def test_power_on_changes_mock_power_state() -> None:
    service = _service()

    power_on = service.power_on("home_pc")
    status = service.get_status("home_pc")

    assert power_on.status is ResultStatus.SUCCESS
    assert power_on.result == {"state": "booting"}
    assert status.result == {"state": "booting"}


def test_reboot_without_confirmation_returns_pending_confirmation() -> None:
    service = _service()

    reboot = service.reboot("home_pc")
    status = service.get_status("home_pc")

    assert reboot.status is ResultStatus.PENDING_CONFIRMATION
    assert reboot.requires_confirmation is True
    assert status.result == {"state": "os_online"}


def test_reboot_with_confirmation_changes_mock_state() -> None:
    service = _service()

    request = service.reboot("home_pc")
    reboot = service.confirm_action(request.result["request_id"])
    status = service.get_status("home_pc")

    assert reboot.status is ResultStatus.SUCCESS
    assert reboot.result["state"] == "booting"
    assert reboot.result["request_id"] == request.result["request_id"]
    assert status.result == {"state": "booting"}


def test_power_off_with_confirmation_changes_mock_state() -> None:
    service = _service()

    request = service.power_off("home_pc")
    power_off = service.confirm_action(request.result["request_id"])
    status = service.get_status("home_pc")

    assert power_off.status is ResultStatus.SUCCESS
    assert power_off.result["state"] == "power_off"
    assert power_off.result["request_id"] == request.result["request_id"]
    assert status.result == {"state": "power_off"}


def test_missing_capability_returns_unsupported_without_traceback() -> None:
    machine = MachineEndpoint(
        id="limited",
        name="Limited Machine",
        capabilities=Capabilities(health_probe=True),
    )
    service = MachinePresenceService(
        MachineRegistry([machine]),
        AdapterRegistry(
            {
                "limited": AdapterBundle(
                    power=MockPowerController(initial_state="os_online"),
                    health=MockHealthProbe(reachable=True),
                )
            }
        ),
        audit_sink=InMemoryAuditSink(),
    )

    action = service.open_remote_session("limited")

    assert action.status is ResultStatus.UNSUPPORTED
    assert action.result == {"missing": "remote_session"}
    assert "does not support remote_session" in action.summary


def test_remote_session_profiles_can_be_listed_and_opened() -> None:
    service = _service()

    profiles = service.list_remote_sessions("home_pc")
    action = service.open_remote_session("home_pc", profile_id="rustdesk")

    assert [profile.id for profile in profiles] == ["rustdesk", "rdp_tailscale", "browser"]
    assert action.status is ResultStatus.SUCCESS
    assert action.result["profile_id"] == "rustdesk"
    assert action.result["deep_link"] == "rustdesk://123456789"


def test_send_key_and_macro_require_confirmation_and_never_send_real_input() -> None:
    service = _service()

    key = service.send_key("home_pc", "CTRL+ALT+DEL")
    confirmed_key = service.confirm_action(key.result["request_id"])
    macro = service.send_macro("home_pc", ["CTRL", "ALT", "DEL"])

    assert key.status is ResultStatus.PENDING_CONFIRMATION
    assert "request_id" in key.result
    assert confirmed_key.status is ResultStatus.SUCCESS
    assert confirmed_key.result["key"] == "CTRL+ALT+DEL"
    assert confirmed_key.result["sent"] is False
    assert macro.status is ResultStatus.PENDING_CONFIRMATION


def _service() -> MachinePresenceService:
    machine = MachineEndpoint(
        id="home_pc",
        name="Home PC",
        capabilities=Capabilities(
            power_control=True,
            remote_session=True,
            health_probe=True,
            kvm_view=True,
            hid_input=True,
        ),
        remote_profiles=(
            RemoteSessionProfile(
                id="rustdesk",
                type="rustdesk",
                label="RustDesk",
                target="123456789",
            ),
            RemoteSessionProfile(
                id="rdp_tailscale",
                type="rdp",
                label="RDP via Tailscale",
                host="home-pc.tailnet-name.ts.net",
                port=3389,
            ),
            RemoteSessionProfile(
                id="browser",
                type="url",
                label="Web dashboard",
                url="http://home-pc:8765",
            ),
        ),
    )
    return MachinePresenceService(
        MachineRegistry([machine]),
        AdapterRegistry(
            {
                "home_pc": AdapterBundle(
                    power=MockPowerController(initial_state="os_online"),
                    health=MockHealthProbe(reachable=True),
                    remote=MockRemoteSessionProvider(
                        url="https://example.invalid/session/home_pc"
                    ),
                    kvm=MockKVMController(),
                )
            }
        ),
        audit_sink=InMemoryAuditSink(),
    )
