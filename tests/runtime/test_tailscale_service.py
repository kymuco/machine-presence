from __future__ import annotations

import json
import subprocess

from machine_presence import cli
from machine_presence.adapters import (
    AdapterBundle,
    AdapterRegistry,
    TailscaleCommandResult,
    TailscaleStatusAdapter,
)
from machine_presence.audit import InMemoryAuditSink
from machine_presence.core import MachineEndpoint, MachineRegistry, ResultStatus
from machine_presence.runtime import MachinePresenceService


def test_service_records_tailscale_status_action() -> None:
    audit_sink = InMemoryAuditSink()
    service = MachinePresenceService(
        MachineRegistry([MachineEndpoint(id="home_pc", name="Home PC")]),
        AdapterRegistry(
            {
                "home_pc": AdapterBundle(
                    tailscale=TailscaleStatusAdapter(
                        tailscale_name="home-pc",
                        runner=lambda _command: TailscaleCommandResult(
                            returncode=0,
                            stdout=json.dumps(
                                {
                                    "Peer": {
                                        "node-1": {
                                            "HostName": "home-pc",
                                            "TailscaleIPs": ["192.0.2.10"],
                                            "Online": True,
                                        }
                                    }
                                }
                            ),
                            stderr="",
                        ),
                    ),
                    tailscale_kind="tailscale_status",
                )
            }
        ),
        audit_sink=audit_sink,
    )

    action = service.tailscale_status("home_pc")

    assert action.status is ResultStatus.SUCCESS
    assert action.result["tailscale_ip"] == "192.0.2.10"
    assert audit_sink.events[0].action_type.value == "tailscale_status"
    assert audit_sink.events[0].adapter_kind == "tailscale_status"


def test_service_returns_unsupported_when_tailscale_adapter_is_missing() -> None:
    service = MachinePresenceService(
        MachineRegistry([MachineEndpoint(id="home_pc", name="Home PC")]),
        AdapterRegistry({"home_pc": AdapterBundle()}),
        audit_sink=InMemoryAuditSink(),
    )

    action = service.tailscale_status("home_pc")

    assert action.status is ResultStatus.UNSUPPORTED
    assert action.result == {"missing": "tailscale adapter"}


def test_cli_tailscale_status_uses_configured_adapter(tmp_path, monkeypatch, capsys) -> None:
    config_path = tmp_path / "machine_presence.toml"
    audit_path = tmp_path / "audit.jsonl"
    config_path.write_text(
        """
[machines.home_pc]
name = "Home PC"

[machines.home_pc.adapters.tailscale]
kind = "tailscale_status"
tailscale_name = "home-pc"
""".strip(),
        encoding="utf-8",
    )

    def fake_run(command, **_kwargs):
        assert command == ["tailscale", "status", "--json"]
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=json.dumps(
                {
                    "Peer": {
                        "node-1": {
                            "HostName": "home-pc",
                            "TailscaleIPs": ["192.0.2.10"],
                            "Online": True,
                        }
                    }
                }
            ),
            stderr="",
        )

    monkeypatch.setattr("machine_presence.adapters.tailscale.subprocess.run", fake_run)

    exit_code = cli.main(
        [
            "--config",
            str(config_path),
            "--audit-log",
            str(audit_path),
            "tailscale-status",
            "home_pc",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "success\ttailscale_status\tTailscale machine 'home-pc' was found and is online." in (
        captured.out
    )
    assert '"tailscale_ip": "192.0.2.10"' in captured.out
