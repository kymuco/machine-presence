from __future__ import annotations

from fastapi.testclient import TestClient

from machine_presence.runtime import MachinePresenceService
from machine_presence.server import create_app


def test_current_pc_mobile_demo_flow_runs_without_hardware(tmp_path) -> None:
    service = MachinePresenceService.from_config(
        "examples/current_pc_mobile.toml",
        audit_log_path=tmp_path / "audit.jsonl",
        requested_by="mobile-demo-test",
    )
    client = TestClient(create_app(service, token="dev-token", bind_host="0.0.0.0"))
    headers = {"Authorization": "Bearer dev-token"}

    machines = client.get("/api/machines", headers=headers)
    status = client.get("/api/machines/current_pc/status", headers=headers)
    sessions = client.get("/api/machines/current_pc/sessions", headers=headers)
    opened = client.post(
        "/api/machines/current_pc/sessions/remote_desktop_note/open",
        headers=headers,
    )
    tailscale = client.post("/api/machines/current_pc/tailscale-status", headers=headers)
    audit = client.get("/api/audit", headers=headers)

    assert machines.status_code == 200
    assert [machine["id"] for machine in machines.json()] == ["current_pc"]
    assert machines.json()[0]["capabilities"]["power_control"] is False
    assert status.status_code == 200
    assert status.json()["status"] == "success"
    assert status.json()["result"]["reachable"] is True
    assert "hostname" in status.json()["result"]
    assert sessions.status_code == 200
    assert [profile["id"] for profile in sessions.json()] == [
        "web_ui",
        "remote_desktop_note",
    ]
    assert opened.status_code == 200
    assert opened.json()["status"] == "success"
    assert "Replace this profile" in opened.json()["result"]["instruction"]
    assert tailscale.status_code == 200
    assert tailscale.json()["status"] == "unsupported"
    assert tailscale.json()["result"] == {"missing": "tailscale adapter"}
    assert audit.status_code == 200
    assert len(audit.json()) >= 3


def test_current_pc_mobile_demo_power_actions_are_disabled_by_default(tmp_path) -> None:
    service = MachinePresenceService.from_config(
        "examples/current_pc_mobile.toml",
        audit_log_path=tmp_path / "audit.jsonl",
    )
    client = TestClient(create_app(service, token="dev-token"))
    headers = {"Authorization": "Bearer dev-token"}

    response = client.post("/api/machines/current_pc/power-on", headers=headers)

    assert response.status_code == 200
    assert response.json()["status"] == "unsupported"
    assert response.json()["result"] == {"missing": "power_control"}
