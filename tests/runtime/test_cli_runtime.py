from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import machine_presence.cli as cli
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
