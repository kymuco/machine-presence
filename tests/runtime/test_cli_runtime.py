from __future__ import annotations

import subprocess
import sys


def test_module_cli_status_command() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "status",
            "home_pc",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "success\tstatus\tHome PC mock power state is power_off." in result.stdout
    assert '"state": "power_off"' in result.stdout


def test_console_cli_machines_command_with_global_config() -> None:
    result = subprocess.run(
        [
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "machines",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "home_pc\tHome PC" in result.stdout
    assert "mock_server\tMock Server" in result.stdout
