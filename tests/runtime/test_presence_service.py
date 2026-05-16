from __future__ import annotations

from datetime import UTC, datetime

from machine_presence.adapters import (
    AdapterBundle,
    AdapterRegistry,
    MockHealthProbe,
    MockPowerController,
)
from machine_presence.audit import InMemoryAuditSink
from machine_presence.core import (
    ActionType,
    Capabilities,
    MachineAction,
    MachineEndpoint,
    MachineRegistry,
    PresenceStatus,
    RemoteSessionProfile,
    ResultStatus,
)
from machine_presence.runtime import MachinePresenceService


def test_presence_reports_online_with_health_power_and_profiles() -> None:
    service, audit_sink = _service(
        power=MockPowerController(initial_state="os_online"),
        health=MockHealthProbe(reachable=True),
        remote_profiles=(
            RemoteSessionProfile(
                id="browser",
                type="url",
                label="Web UI",
                url="http://home-pc:8765",
            ),
        ),
    )

    presence = service.get_presence("home_pc")

    assert presence.status is PresenceStatus.ONLINE
    assert presence.confidence == 0.9
    assert presence.last_seen == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert [item.source for item in presence.evidence] == [
        "power_status",
        "health_probe",
        "remote_profiles",
    ]
    assert presence.evidence[0].status is PresenceStatus.ONLINE
    assert presence.evidence[1].status is PresenceStatus.ONLINE
    assert presence.evidence[2].status is PresenceStatus.UNKNOWN
    assert audit_sink.events == []


def test_presence_reports_offline_when_health_probe_is_unreachable() -> None:
    service, _ = _service(
        capabilities=Capabilities(health_probe=True),
        health=MockHealthProbe(reachable=False),
    )

    presence = service.get_presence("home_pc")

    assert presence.status is PresenceStatus.OFFLINE
    assert presence.confidence == 0.85
    assert presence.last_seen is None
    assert presence.evidence[0].source == "health_probe"
    assert presence.evidence[0].status is PresenceStatus.OFFLINE


def test_presence_reports_degraded_for_mixed_evidence() -> None:
    service, _ = _service(
        power=MockPowerController(initial_state="power_off"),
        health=MockHealthProbe(reachable=True),
        tailscale=DegradedTailscaleStatus(),
    )

    presence = service.get_presence("home_pc")

    assert presence.status is PresenceStatus.DEGRADED
    assert presence.confidence == 0.95
    assert "mixed presence evidence" in presence.summary
    assert [item.source for item in presence.evidence] == [
        "power_status",
        "health_probe",
        "tailscale_status",
    ]


def test_presence_reports_unknown_without_presence_sources() -> None:
    service, _ = _service(capabilities=Capabilities())

    presence = service.get_presence("home_pc")

    assert presence.status is PresenceStatus.UNKNOWN
    assert presence.confidence == 0.0
    assert presence.evidence == ()
    assert "no presence evidence" in presence.summary


def test_presence_captures_adapter_exceptions_as_degraded_evidence() -> None:
    service, _ = _service(
        capabilities=Capabilities(health_probe=True),
        health=BrokenHealthProbe(),
    )

    presence = service.get_presence("home_pc")

    assert presence.status is PresenceStatus.DEGRADED
    assert presence.evidence[0].source == "health_probe"
    assert presence.evidence[0].data["error_type"] == "RuntimeError"


class BrokenHealthProbe:
    def probe(self, machine: MachineEndpoint) -> MachineAction:
        raise RuntimeError(f"{machine.id} probe exploded")


class DegradedTailscaleStatus:
    def status(self, machine: MachineEndpoint) -> MachineAction:
        return MachineAction(
            machine_id=machine.id,
            action_type=ActionType.TAILSCALE_STATUS,
        ).with_result(
            ResultStatus.SUCCESS,
            result={
                "tailscale_available": True,
                "state": "machine_not_found",
                "machine_found": False,
            },
            summary="Tailscale machine was not found.",
        )


def _service(
    *,
    capabilities: Capabilities | None = None,
    power=None,
    health=None,
    tailscale=None,
    remote_profiles: tuple[RemoteSessionProfile, ...] = (),
) -> tuple[MachinePresenceService, InMemoryAuditSink]:
    if capabilities is None:
        capabilities = Capabilities(
            power_control=power is not None,
            health_probe=health is not None,
            remote_session=bool(remote_profiles),
        )
    machine = MachineEndpoint(
        id="home_pc",
        name="Home PC",
        capabilities=capabilities,
        remote_profiles=remote_profiles,
    )
    audit_sink = InMemoryAuditSink()
    return (
        MachinePresenceService(
            MachineRegistry([machine]),
            AdapterRegistry(
                {
                    "home_pc": AdapterBundle(
                        power=power,
                        health=health,
                        tailscale=tailscale,
                        power_kind="mock" if power is not None else None,
                        health_kind="mock" if health is not None else None,
                        tailscale_kind="tailscale_status" if tailscale is not None else None,
                    )
                }
            ),
            audit_sink=audit_sink,
            clock=lambda: datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        ),
        audit_sink,
    )
