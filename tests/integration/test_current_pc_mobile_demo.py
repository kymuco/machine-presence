from __future__ import annotations

from fastapi.testclient import TestClient

from machine_presence.adapters.tailscale import TailscaleStatusAdapter
from machine_presence.config import load_adapter_registry, load_machine_registry
from machine_presence.core import ActionType, MachineAction, ResultStatus
from machine_presence.diagnostics import NetworkInfo, PortCheck, run_connectivity_doctor
from machine_presence.runtime import MachinePresenceService
from machine_presence.server import create_app


def test_current_pc_mobile_demo_flow_runs_without_hardware(tmp_path, monkeypatch) -> None:
    def fake_tailscale_status(self, machine):
        return MachineAction(
            machine_id=machine.id,
            action_type=ActionType.TAILSCALE_STATUS,
        ).with_result(
            ResultStatus.SUCCESS,
            result={
                "tailscale_available": True,
                "state": "online",
                "machine_found": True,
                "tailscale_name": self.tailscale_name,
                "tailscale_ip": "192.0.2.10",
                "dns_name": "home-pc.tailnet.example.ts.net",
            },
            summary="Tailscale machine 'home-pc' was found and is online.",
        )

    monkeypatch.setattr(TailscaleStatusAdapter, "status", fake_tailscale_status)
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
        "/api/machines/current_pc/sessions/chrome_remote_desktop/open",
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
        "chrome_remote_desktop",
    ]
    assert opened.status_code == 200
    assert opened.json()["status"] == "success"
    assert "Chrome Remote Desktop" in opened.json()["result"]["instruction"]
    assert tailscale.status_code == 200
    assert tailscale.json()["status"] == "success"
    assert tailscale.json()["result"]["tailscale_name"] == "home-pc"
    assert tailscale.json()["result"]["tailscale_ip"] == "192.0.2.10"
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


def test_current_pc_mobile_config_matches_real_phone_flow() -> None:
    machines = load_machine_registry("examples/current_pc_mobile.toml")
    adapters = load_adapter_registry("examples/current_pc_mobile.toml")

    machine = machines.get("current_pc")
    profiles = {profile.id: profile for profile in machine.remote_profiles}
    bundle = adapters.for_machine("current_pc")

    assert machine.name == "Home PC"
    assert machine.metadata["hostname"] == "home-pc"
    assert machine.capabilities.health_probe is True
    assert machine.capabilities.remote_session is True
    assert machine.capabilities.power_control is False
    assert profiles["chrome_remote_desktop"].type.value == "instruction"
    assert "Chrome Remote Desktop" in profiles["chrome_remote_desktop"].instruction
    assert profiles["web_ui"].url == "http://home-pc:8765"
    assert bundle.health_kind == "local"
    assert bundle.remote_kind == "local_configured"
    assert bundle.tailscale_kind == "tailscale_status"


def test_current_pc_mobile_doctor_accepts_profile_config(tmp_path) -> None:
    token_path = tmp_path / "control-token.txt"
    token_path.write_text("secret-token\n", encoding="utf-8")

    report = run_connectivity_doctor(
        config_path="examples/current_pc_mobile.toml",
        host="192.0.2.10",
        port=8765,
        token_file=token_path,
        audit_log_path=tmp_path / "audit.jsonl",
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.9",),
            tailscale_ipv4=("192.0.2.10",),
            tailscale_available=True,
        ),
        port_checker=lambda host, port: PortCheck(True),
    )

    checks = {check.name: check for check in report.checks}
    assert report.status == "warning"
    assert checks["config"].status == "ok"
    assert checks["remote_profiles"].status == "ok"
    assert checks["phone_control_profile"].status == "ok"
    assert checks["phone_control_profile"].details["found_profiles"] == {
        "current_pc": ["chrome_remote_desktop"]
    }
    assert checks["security"].status == "ok"
    assert checks["tailscale"].status == "ok"
