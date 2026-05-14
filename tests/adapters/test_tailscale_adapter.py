from __future__ import annotations

import json

from machine_presence.adapters import (
    TailscaleCommandResult,
    TailscaleCommandRunner,
    TailscaleStatusAdapter,
)
from machine_presence.core import MachineEndpoint, ResultStatus


def test_tailscale_status_reports_unsupported_when_cli_is_missing() -> None:
    adapter = TailscaleStatusAdapter(
        tailscale_name="home-pc",
        runner=lambda _command: _raise_file_not_found(),
    )

    action = adapter.status(MachineEndpoint(id="home_pc", name="Home PC"))

    assert action.status is ResultStatus.UNSUPPORTED
    assert action.result["tailscale_available"] is False
    assert action.result["state"] == "tailscale_not_installed"
    assert action.result["machine_found"] is False


def test_tailscale_status_finds_machine_and_returns_ip_and_dns_name() -> None:
    status_json = {
        "BackendState": "Running",
        "Peer": {
            "node-1": {
                "HostName": "home-pc",
                "DNSName": "home-pc.tailnet.example.ts.net.",
                "TailscaleIPs": ["192.0.2.10", "fd7a:115c:a1e0::10"],
                "Online": True,
            }
        },
    }
    adapter = TailscaleStatusAdapter(
        tailscale_name="home-pc",
        runner=_runner(status_json),
    )

    action = adapter.status(MachineEndpoint(id="home_pc", name="Home PC"))

    assert action.status is ResultStatus.SUCCESS
    assert action.result["tailscale_available"] is True
    assert action.result["machine_found"] is True
    assert action.result["state"] == "online"
    assert action.result["online"] is True
    assert action.result["tailscale_ip"] == "192.0.2.10"
    assert action.result["dns_name"] == "home-pc.tailnet.example.ts.net"


def test_tailscale_status_matches_dns_first_label() -> None:
    status_json = {
        "Peer": {
            "node-1": {
                "DNSName": "home-pc.tailnet.example.ts.net.",
                "TailscaleIPs": ["192.0.2.10"],
                "Online": False,
            }
        },
    }
    adapter = TailscaleStatusAdapter(
        tailscale_name="home-pc",
        runner=_runner(status_json),
    )

    action = adapter.status(MachineEndpoint(id="home_pc", name="Home PC"))

    assert action.status is ResultStatus.SUCCESS
    assert action.result["machine_found"] is True
    assert action.result["state"] == "offline"
    assert action.result["online"] is False


def test_tailscale_status_reports_machine_not_found() -> None:
    status_json = {
        "BackendState": "Running",
        "Peer": {
            "node-1": {
                "HostName": "other-pc",
                "TailscaleIPs": ["100.64.0.20"],
                "Online": True,
            }
        },
    }
    adapter = TailscaleStatusAdapter(
        tailscale_name="home-pc",
        runner=_runner(status_json),
    )

    action = adapter.status(MachineEndpoint(id="home_pc", name="Home PC"))

    assert action.status is ResultStatus.SUCCESS
    assert action.result["tailscale_available"] is True
    assert action.result["machine_found"] is False
    assert action.result["state"] == "machine_not_found"


def test_tailscale_status_reports_cli_error() -> None:
    adapter = TailscaleStatusAdapter(
        tailscale_name="home-pc",
        runner=lambda _command: TailscaleCommandResult(
            returncode=1,
            stdout="",
            stderr="not logged in",
        ),
    )

    action = adapter.status(MachineEndpoint(id="home_pc", name="Home PC"))

    assert action.status is ResultStatus.FAILED
    assert action.result["tailscale_available"] is True
    assert action.result["state"] == "tailscale_status_failed"
    assert action.result["stderr"] == "not logged in"


def _runner(status_json: dict) -> TailscaleCommandRunner:
    def run(command: list[str]) -> TailscaleCommandResult:
        assert command == ["tailscale", "status", "--json"]
        return TailscaleCommandResult(returncode=0, stdout=json.dumps(status_json), stderr="")

    return run


def _raise_file_not_found() -> TailscaleCommandResult:
    raise FileNotFoundError("tailscale")
