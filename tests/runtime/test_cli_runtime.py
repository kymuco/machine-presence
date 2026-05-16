from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import machine_presence.cli as cli
from machine_presence.diagnostics import DiagnosticCheck, DiagnosticReport, NetworkInfo
from machine_presence.runtime import HeartbeatStatus


def test_module_cli_status_command(tmp_path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "--audit-log",
            str(tmp_path / "audit.jsonl"),
            "status",
            "home_pc",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "success\tstatus\tHome PC mock power state is power_off." in result.stdout
    assert '"state": "power_off"' in result.stdout


def test_console_cli_machines_command_with_global_config(tmp_path) -> None:
    result = subprocess.run(
        [
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "--audit-log",
            str(tmp_path / "audit.jsonl"),
            "machines",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "home_pc\tHome PC" in result.stdout
    assert "mock_server\tMock Server" in result.stdout


def test_console_cli_lists_and_opens_remote_session_profiles(tmp_path) -> None:
    sessions = subprocess.run(
        [
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "--audit-log",
            str(tmp_path / "audit.jsonl"),
            "sessions",
            "home_pc",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    opened = subprocess.run(
        [
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "--audit-log",
            str(tmp_path / "audit.jsonl"),
            "open",
            "home_pc",
            "--profile",
            "rustdesk",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "rustdesk\tRustDesk\ttype=rustdesk\ttarget=123456789" in sessions.stdout
    assert "success\topen_remote_session\tRemote session profile 'rustdesk' is ready." in (
        opened.stdout
    )
    assert '"deep_link": "rustdesk://123456789"' in opened.stdout


def test_console_cli_power_on_accepts_confirm_flag(tmp_path) -> None:
    result = subprocess.run(
        [
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "--audit-log",
            str(tmp_path / "audit.jsonl"),
            "power-on",
            "home_pc",
            "--confirm",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "success\tpower_on\tHome PC mock power-on accepted; state is booting." in (
        result.stdout
    )
    assert '"state": "booting"' in result.stdout


def test_console_cli_creates_and_confirms_pending_action_request(tmp_path) -> None:
    audit_path = tmp_path / "audit.jsonl"
    action_store = tmp_path / "actions.json"
    requested = subprocess.run(
        [
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "--audit-log",
            str(audit_path),
            "--action-store",
            str(action_store),
            "reboot",
            "home_pc",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    request_result = json.loads(requested.stdout.splitlines()[1])
    request_id = request_result["request_id"]
    confirmed = subprocess.run(
        [
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "--audit-log",
            str(audit_path),
            "--action-store",
            str(action_store),
            "confirm",
            request_id,
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "pending_confirmation\treboot\tHome PC: reboot requires explicit confirmation." in (
        requested.stdout
    )
    assert request_id
    assert "success\treboot\tHome PC mock reboot completed; state is booting." in confirmed.stdout
    assert f'"request_id": "{request_id}"' in confirmed.stdout


def test_cli_token_generate_prints_token(capsys) -> None:
    exit_code = cli.main(["token", "generate", "--bytes", "16"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert len(captured.out.strip()) >= 16
    assert captured.err == ""


def test_cli_token_generate_writes_token_file_without_printing_secret(tmp_path, capsys) -> None:
    token_path = tmp_path / "control-token.txt"

    exit_code = cli.main(["token", "generate", "--output", str(token_path)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert token_path.exists()
    token = token_path.read_text(encoding="utf-8").strip()
    assert len(token) >= 32
    assert "Control token written to" in captured.out
    assert token not in captured.out
    assert captured.err == ""


def test_cli_token_generate_rejects_existing_file(tmp_path, capsys) -> None:
    token_path = tmp_path / "control-token.txt"
    token_path.write_text("existing-token\n", encoding="utf-8")

    exit_code = cli.main(["token", "generate", "--output", str(token_path)])
    captured = capsys.readouterr()

    assert exit_code == 2
    assert "already exists" in captured.err
    assert token_path.read_text(encoding="utf-8") == "existing-token\n"


def test_cli_token_rotate_writes_backup_without_printing_secret(tmp_path, capsys) -> None:
    token_path = tmp_path / "control-token.txt"
    token_path.write_text("old-token\n", encoding="utf-8")

    exit_code = cli.main(["token", "rotate", "--token-file", str(token_path)])
    captured = capsys.readouterr()
    backup_path = Path(f"{token_path}.bak")
    new_token = token_path.read_text(encoding="utf-8").strip()

    assert exit_code == 0
    assert backup_path.read_text(encoding="utf-8") == "old-token\n"
    assert new_token != "old-token"
    assert len(new_token) >= 32
    assert "Control token rotated at" in captured.out
    assert "Previous token backup written to" in captured.out
    assert "Restart any running machine_presence serve process" in captured.out
    assert "old-token" not in captured.out
    assert new_token not in captured.out
    assert captured.err == ""


def test_cli_token_rotate_rejects_existing_backup_without_force(tmp_path, capsys) -> None:
    token_path = tmp_path / "control-token.txt"
    backup_path = Path(f"{token_path}.bak")
    token_path.write_text("old-token\n", encoding="utf-8")
    backup_path.write_text("existing-backup\n", encoding="utf-8")

    exit_code = cli.main(["token", "rotate", "--token-file", str(token_path)])
    captured = capsys.readouterr()

    assert exit_code == 2
    assert "backup already exists" in captured.err
    assert "--force-backup" in captured.err
    assert token_path.read_text(encoding="utf-8") == "old-token\n"
    assert backup_path.read_text(encoding="utf-8") == "existing-backup\n"


def test_cli_agent_status_reports_heartbeat_status(tmp_path, monkeypatch, capsys) -> None:
    heartbeat_path = tmp_path / "heartbeat.json"

    def fake_read_heartbeat_status(
        path: str,
        *,
        stale_after_seconds: float,
        offline_after_seconds: float,
    ) -> HeartbeatStatus:
        assert Path(path) == heartbeat_path
        assert stale_after_seconds == 10.0
        assert offline_after_seconds == 30.0
        return HeartbeatStatus(
            status="online",
            path=str(path),
            summary="Local Machine Presence service heartbeat is fresh.",
        )

    monkeypatch.setattr(cli, "read_heartbeat_status", fake_read_heartbeat_status)

    exit_code = cli.main(
        [
            "agent-status",
            "--heartbeat-path",
            str(heartbeat_path),
            "--stale-after",
            "10",
            "--offline-after",
            "30",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "online\tagent_heartbeat\tLocal Machine Presence service heartbeat is fresh." in (
        captured.out
    )
    assert '"status": "online"' in captured.out


def test_cli_network_info_prints_recommended_command(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        cli,
        "collect_network_info",
        lambda: NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=("192.0.2.10",),
            tailscale_available=True,
        ),
    )

    exit_code = cli.main(
        [
            "network-info",
            "--config",
            "examples/current_pc_mobile.toml",
            "--port",
            "8765",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Hostname:\thome-pc" in captured.out
    assert "Tailscale IPv4:\t192.0.2.10" in captured.out
    assert "--host 192.0.2.10" in captured.out
    assert "machine_presence serve" in captured.out


def test_cli_presence_prints_unified_status_without_audit_write(tmp_path, capsys) -> None:
    config_path = tmp_path / "machine_presence.toml"
    audit_path = tmp_path / "audit.jsonl"
    config_path.write_text(
        f"""
[audit]
path = "{audit_path.as_posix()}"

[machines.home_pc]
name = "Home PC"
tags = ["test"]
capabilities = ["power_control", "health_probe"]

[machines.home_pc.adapters.power]
kind = "mock"
initial_state = "os_online"

[machines.home_pc.adapters.health]
kind = "mock"
reachable = true
""".strip(),
        encoding="utf-8",
    )

    exit_code = cli.main(["--config", str(config_path), "presence", "home_pc"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "online\tpresence\thome_pc\tconfidence=0.90" in captured.out
    assert "evidence\thealth_probe\tonline" in captured.out
    assert '"status": "online"' in captured.out
    assert not audit_path.exists()


def test_cli_doctor_returns_nonzero_for_failed_report(monkeypatch, capsys) -> None:
    def fake_doctor(**kwargs) -> DiagnosticReport:
        assert kwargs["config_path"] == "examples/current_pc_mobile.toml"
        assert kwargs["host"] == "0.0.0.0"
        return DiagnosticReport(
            status="failed",
            summary="Connectivity doctor found blocking problems.",
            network=NetworkInfo(
                hostname="home-pc",
                lan_ipv4=("192.168.1.10",),
                tailscale_ipv4=(),
                tailscale_available=False,
            ),
            checks=(
                DiagnosticCheck(
                    name="security",
                    status="failed",
                    summary="Control token is required.",
                    recommendations=(
                        "machine_presence token generate --output "
                        ".machine_presence/control-token.txt",
                    ),
                ),
            ),
        )

    monkeypatch.setattr(cli, "run_connectivity_doctor", fake_doctor)

    exit_code = cli.main(
        [
            "doctor",
            "--config",
            "examples/current_pc_mobile.toml",
            "--host",
            "0.0.0.0",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "failed\tdoctor\tConnectivity doctor found blocking problems." in captured.out
    assert "failed\tsecurity\tControl token is required." in captured.out
    assert "fix\tsecurity\tmachine_presence token generate" in captured.out
