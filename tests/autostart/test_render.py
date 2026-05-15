from __future__ import annotations

from pathlib import Path

import machine_presence.cli as cli
from machine_presence.autostart import (
    AutostartSpec,
    render_systemd_user_service,
    render_windows_autostart,
)


def test_windows_renderer_quotes_config_path_for_scheduled_task(tmp_path) -> None:
    config_path = tmp_path / "Machine Presence" / "O'Connor config.toml"
    spec = AutostartSpec(config_path=config_path, port=8765)

    script = render_windows_autostart(spec)

    assert "$Executable = 'machine_presence'" in script
    assert "Register-ScheduledTask" in script
    assert "serve --config" in script
    assert '--config "' in script
    assert "O''Connor config.toml" in script
    assert "--port 8765" in script
    assert "m" + "p " not in script


def test_systemd_renderer_quotes_paths_and_uses_user_service(tmp_path) -> None:
    config_path = tmp_path / "Machine Presence" / "current_pc.toml"
    spec = AutostartSpec(config_path=config_path, host="127.0.0.1", port=8765)

    unit = render_systemd_user_service(spec)

    assert "[Service]" in unit
    assert "ExecStart=/usr/bin/env machine_presence serve --config " in unit
    escaped_path = str(Path(config_path).resolve(strict=False)).replace("\\", "\\\\")
    assert f'"{escaped_path}"' in unit
    assert "--host 127.0.0.1 --port 8765" in unit
    assert "WantedBy=default.target" in unit
    assert "m" + "p " not in unit


def test_autostart_renderers_can_include_token_file(tmp_path) -> None:
    config_path = tmp_path / "current_pc.toml"
    token_path = tmp_path / ".machine_presence" / "control-token.txt"
    spec = AutostartSpec(
        config_path=config_path,
        host="192.0.2.10",
        port=8765,
        token_file_path=token_path,
    )

    windows_script = render_windows_autostart(spec)
    systemd_unit = render_systemd_user_service(spec)

    assert "--token-file" in windows_script
    assert "control-token.txt" in windows_script
    assert "--token-file" in systemd_unit
    assert "control-token.txt" in systemd_unit


def test_cli_renders_windows_autostart_script(capsys) -> None:
    exit_code = cli.main(
        [
            "autostart",
            "render-windows",
            "--config",
            "examples/current_pc.toml",
            "--port",
            "8765",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Register-ScheduledTask" in captured.out
    assert "machine_presence" in captured.out
    assert "examples" in captured.out
    assert captured.err == ""


def test_cli_renders_systemd_user_service(capsys) -> None:
    exit_code = cli.main(
        [
            "autostart",
            "render-systemd",
            "--config",
            "examples/current_pc.toml",
            "--port",
            "8765",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "[Unit]" in captured.out
    assert "ExecStart=/usr/bin/env machine_presence serve" in captured.out
    assert "--port 8765" in captured.out
    assert captured.err == ""
