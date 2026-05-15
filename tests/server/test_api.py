from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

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
)
from machine_presence.runtime import (
    HeartbeatPayload,
    HeartbeatRuntimeConfig,
    HeartbeatStatus,
    MachinePresenceService,
)
from machine_presence.server import create_app
from machine_presence.server.auth import FailedAuthRateLimiter


def test_health_endpoint_is_public_even_when_token_is_configured() -> None:
    client = TestClient(create_app(_service(), token="dev-token"))

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_security_status_endpoint_is_public_and_reports_open_bind() -> None:
    client = TestClient(create_app(_service(), token="dev-token", bind_host="0.0.0.0"))

    response = client.get("/api/security/status")

    assert response.status_code == 200
    assert response.json() == {
        "auth_enabled": True,
        "bind_host": "0.0.0.0",
        "public_bind": True,
        "token_required": True,
        "audit_enabled": True,
    }


def test_protected_endpoints_require_bearer_token_when_configured() -> None:
    client = TestClient(create_app(_service(), token="dev-token"))

    unauthorized = client.get("/api/machines")
    authorized = client.get("/api/machines", headers=_auth())

    assert unauthorized.status_code == 401
    assert authorized.status_code == 200
    assert authorized.json()[0]["id"] == "home_pc"


def test_failed_auth_attempts_are_rate_limited() -> None:
    now = 100.0

    def clock() -> float:
        return now

    limiter = FailedAuthRateLimiter(
        max_failures=2,
        window_seconds=60,
        lockout_seconds=30,
        clock=clock,
    )
    client = TestClient(
        create_app(_service(), token="dev-token", auth_rate_limiter=limiter)
    )

    first = client.get("/api/machines", headers={"Authorization": "Bearer wrong"})
    second = client.get("/api/machines", headers={"Authorization": "Bearer wrong"})
    limited = client.get("/api/machines", headers=_auth())

    assert first.status_code == 401
    assert second.status_code == 401
    assert limited.status_code == 429
    assert first.json() == {"detail": "Authentication failed."}
    assert limited.json() == {"detail": "Authentication failed."}

    now = 131.0
    recovered = client.get("/api/machines", headers=_auth())
    assert recovered.status_code == 200


def test_agent_heartbeat_endpoint_uses_auth_and_returns_status(tmp_path) -> None:
    status = HeartbeatStatus(
        status="online",
        path=str(tmp_path / "heartbeat.json"),
        summary="Local Machine Presence service heartbeat is fresh.",
        heartbeat=HeartbeatPayload(
            timestamp=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
            hostname="dev-host",
            process_id=1234,
            version="0.test",
            uptime_seconds=12.5,
            bind_host="127.0.0.1",
            port=8765,
        ),
        age_seconds=2.0,
    )
    client = TestClient(
        create_app(
            _service(),
            token="dev-token",
            heartbeat_status_reader=lambda: status,
        )
    )

    unauthorized = client.get("/api/agent/heartbeat")
    authorized = client.get("/api/agent/heartbeat", headers=_auth())

    assert unauthorized.status_code == 401
    assert authorized.status_code == 200
    assert authorized.json()["status"] == "online"
    assert authorized.json()["heartbeat"]["hostname"] == "dev-host"
    assert authorized.json()["heartbeat"]["bind_host"] == "127.0.0.1"


def test_endpoints_work_without_token_when_auth_is_not_configured() -> None:
    client = TestClient(create_app(_service()))

    response = client.get("/api/machines")

    assert response.status_code == 200
    assert response.json()[0]["id"] == "home_pc"


def test_server_startup_writes_heartbeat_marker(tmp_path) -> None:
    heartbeat_path = tmp_path / "heartbeat.json"
    app = create_app(
        _service(),
        heartbeat_config=HeartbeatRuntimeConfig(
            path=heartbeat_path,
            bind_host="127.0.0.1",
            port=8765,
            interval_seconds=60,
        ),
    )

    with TestClient(app) as client:
        response = client.get("/api/agent/heartbeat")

    assert response.status_code == 200
    assert heartbeat_path.exists()
    assert response.json()["status"] == "online"
    assert response.json()["heartbeat"]["bind_host"] == "127.0.0.1"
    assert response.json()["heartbeat"]["port"] == 8765


def test_machine_status_probe_remote_and_screenshot_endpoints() -> None:
    client = TestClient(create_app(_service(), token="dev-token"))

    status_response = client.get("/api/machines/home_pc/status", headers=_auth())
    probe_response = client.post("/api/machines/home_pc/probe", headers=_auth())
    tailscale_response = client.post("/api/machines/home_pc/tailscale-status", headers=_auth())
    remote_response = client.post("/api/machines/home_pc/remote-session", headers=_auth())
    screenshot_response = client.post("/api/machines/home_pc/screenshot", headers=_auth())

    assert status_response.json()["status"] == "success"
    assert status_response.json()["result"] == {"state": "power_off"}
    assert probe_response.json()["result"] == {"reachable": True, "state": "os_online"}
    assert tailscale_response.json()["status"] == "unsupported"
    assert tailscale_response.json()["result"] == {"missing": "tailscale adapter"}
    assert remote_response.json()["result"]["url"].endswith("/home_pc")
    assert screenshot_response.json()["result"]["content"] == "mock-screen:home_pc"


def test_remote_session_profile_endpoints_return_structured_info() -> None:
    client = TestClient(create_app(_service(), token="dev-token"))

    sessions = client.get("/api/machines/home_pc/sessions", headers=_auth())
    opened = client.post(
        "/api/machines/home_pc/sessions/rdp_tailscale/open",
        headers=_auth(),
    )

    assert sessions.status_code == 200
    assert [profile["id"] for profile in sessions.json()] == ["rustdesk", "rdp_tailscale"]
    assert opened.status_code == 200
    assert opened.json()["status"] == "success"
    assert opened.json()["result"]["session"]["type"] == "rdp"
    assert opened.json()["result"]["session"]["host"] == "home-pc.tailnet-name.ts.net"
    assert "RDP client" in opened.json()["result"]["instruction"]


def test_power_actions_and_audit_endpoint() -> None:
    audit_sink = InMemoryAuditSink()
    client = TestClient(create_app(_service(audit_sink=audit_sink), token="dev-token"))

    power_on = client.post("/api/machines/home_pc/power-on", headers=_auth())
    reboot_pending = client.post("/api/machines/home_pc/reboot", headers=_auth())
    pending = client.get("/api/actions/pending", headers=_auth())
    request_id = reboot_pending.json()["result"]["request_id"]
    reboot_confirmed = client.post(f"/api/actions/{request_id}/confirm", headers=_auth())
    audit = client.get("/api/audit", headers=_auth())

    assert power_on.json()["result"] == {"state": "booting"}
    assert reboot_pending.json()["status"] == "pending_confirmation"
    assert pending.json()[0]["request_id"] == request_id
    assert reboot_confirmed.json()["status"] == "success"
    assert len(audit.json()) == 3
    assert audit.json()[-1]["action_type"] == "reboot"
    assert audit.json()[-1]["request_id"] == request_id


def test_deny_pending_action_endpoint_writes_audit() -> None:
    audit_sink = InMemoryAuditSink()
    client = TestClient(create_app(_service(audit_sink=audit_sink), token="dev-token"))

    pending = client.post("/api/machines/home_pc/reboot", headers=_auth())
    request_id = pending.json()["result"]["request_id"]
    denied = client.post(f"/api/actions/{request_id}/deny", headers=_auth())
    pending_after = client.get("/api/actions/pending", headers=_auth())
    audit = client.get("/api/audit", headers=_auth())

    assert denied.status_code == 200
    assert denied.json()["status"] == "denied"
    assert denied.json()["result"]["request_id"] == request_id
    assert pending_after.json() == []
    assert audit.json()[-1]["result_status"] == "denied"
    assert audit.json()[-1]["request_id"] == request_id


def test_unknown_machine_returns_404() -> None:
    client = TestClient(create_app(_service(), token="dev-token"))

    response = client.get("/api/machines/missing", headers=_auth())

    assert response.status_code == 404


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer dev-token"}


def _service(audit_sink: InMemoryAuditSink | None = None) -> MachinePresenceService:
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
        ),
    )
    return MachinePresenceService(
        MachineRegistry([machine]),
        AdapterRegistry(
            {
                "home_pc": AdapterBundle(
                    power=MockPowerController(initial_state="power_off"),
                    health=MockHealthProbe(reachable=True),
                    remote=MockRemoteSessionProvider(
                        url="https://example.invalid/session/home_pc"
                    ),
                    kvm=MockKVMController(),
                    power_kind="mock",
                    health_kind="mock",
                    remote_kind="mock",
                    kvm_kind="mock",
                )
            }
        ),
        audit_sink=audit_sink or InMemoryAuditSink(),
    )
