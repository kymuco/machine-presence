from __future__ import annotations

import subprocess
import sys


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
