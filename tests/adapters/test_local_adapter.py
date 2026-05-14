from __future__ import annotations

from machine_presence.adapters import LocalHealthProbe, LocalRemoteSessionProvider
from machine_presence.audit import InMemoryAuditSink
from machine_presence.config import load_adapter_registry, load_machine_registry
from machine_presence.core import MachineEndpoint, ResultStatus
from machine_presence.runtime import MachinePresenceService


def test_local_health_probe_returns_software_status_without_os_assumptions() -> None:
    machine = MachineEndpoint(id="current_pc", name="Current PC")
    probe = LocalHealthProbe(
        hostname_reader=lambda: "dev-host",
        platform_reader=lambda: "TestOS",
        python_version_reader=lambda: "3.11.0",
        uptime_reader=lambda: 123.5,
    )

    action = probe.probe(machine)

    assert action.status is ResultStatus.SUCCESS
    assert action.result["reachable"] is True
    assert action.result["hostname"] == "dev-host"
    assert action.result["platform"] == "TestOS"
    assert action.result["python_version"] == "3.11.0"
    assert action.result["uptime_seconds"] == 123.5
    assert action.result["partial"] is False


def test_local_health_probe_degrades_when_metric_is_unavailable() -> None:
    machine = MachineEndpoint(id="current_pc", name="Current PC")
    probe = LocalHealthProbe(
        hostname_reader=lambda: "dev-host",
        platform_reader=lambda: "TestOS",
        python_version_reader=lambda: "3.11.0",
        uptime_reader=lambda: None,
    )

    action = probe.probe(machine)

    assert action.status is ResultStatus.SUCCESS
    assert action.result["partial"] is True
    assert action.result["state"] == "degraded"
    assert "uptime_seconds" in action.result["unavailable"]


def test_local_remote_session_provider_returns_configured_target() -> None:
    machine = MachineEndpoint(id="current_pc", name="Current PC")
    provider = LocalRemoteSessionProvider(target="rustdesk://example-current-pc")

    action = provider.open_session(machine)

    assert action.status is ResultStatus.SUCCESS
    assert action.result == {"url": "rustdesk://example-current-pc"}


def test_current_pc_example_config_loads_local_adapters() -> None:
    machines = load_machine_registry("examples/current_pc.toml")
    adapters = load_adapter_registry("examples/current_pc.toml")
    service = MachinePresenceService(
        machines,
        adapters,
        audit_sink=InMemoryAuditSink(),
    )

    status = service.get_status("current_pc")
    opened = service.open_remote_session("current_pc")

    assert machines.get("current_pc").capabilities.power_control is False
    assert status.status is ResultStatus.SUCCESS
    assert status.action_type.value == "status"
    assert status.result["reachable"] is True
    assert opened.result == {"url": "rustdesk://example-current-pc"}
