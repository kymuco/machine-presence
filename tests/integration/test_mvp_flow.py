from __future__ import annotations

from fastapi.testclient import TestClient

from machine_presence.runtime import MachinePresenceService
from machine_presence.server import create_app


def test_mvp_demo_flow_with_example_config(tmp_path) -> None:
    service = MachinePresenceService.from_config(
        "examples/machine_presence.toml",
        audit_log_path=tmp_path / "audit.jsonl",
        requested_by="integration-test",
    )
    client = TestClient(create_app(service, token="dev-token"))
    headers = {"Authorization": "Bearer dev-token"}

    machines = client.get("/api/machines", headers=headers)
    power_on = client.post("/api/machines/home_pc/power-on", headers=headers)
    audit = client.get("/api/audit", headers=headers)

    assert machines.status_code == 200
    assert [machine["id"] for machine in machines.json()] == ["home_pc", "mock_server"]
    assert power_on.status_code == 200
    assert power_on.json()["status"] == "success"
    assert power_on.json()["result"] == {"state": "booting"}
    assert audit.status_code == 200
    assert audit.json()[-1]["machine_id"] == "home_pc"
    assert audit.json()[-1]["action_type"] == "power_on"
    assert audit.json()[-1]["result_status"] == "success"
