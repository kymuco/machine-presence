from __future__ import annotations

from pathlib import Path

import machine_presence.cli as cli
from machine_presence.autostart import (
    AutostartOperationResult,
    AutostartSpec,
    CommandRunResult,
    install_systemd_autostart,
    install_windows_autostart,
    render_systemd_uninstall_commands,
    render_systemd_user_service,
    render_windows_autostart,
    render_windows_uninstall,
    systemd_autostart_status,
    uninstall_systemd_autostart,
    uninstall_windows_autostart,
    windows_autostart_status,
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


def test_windows_uninstall_renderer_scopes_task_name() -> None:
    script = render_windows_uninstall(task_name="Machine Presence SDK")

    assert "Unregister-ScheduledTask" in script
    assert "$TaskName = 'Machine Presence SDK'" in script
    assert "-Confirm:$false" in script


def test_systemd_uninstall_renderer_scopes_service_name() -> None:
    script = render_systemd_uninstall_commands(service_name="machine-presence.service")

    assert "systemctl --user disable --now machine-presence.service" in script
    assert "machine-presence.service" in script
    assert "daemon-reload" in script


def test_windows_install_is_dry_run_without_confirm(tmp_path) -> None:
    spec = AutostartSpec(config_path=tmp_path / "current_pc.toml")

    result = install_windows_autostart(spec, confirm=False)

    assert result.changed is False
    assert result.status == "dry_run"
    assert "Register-ScheduledTask" in result.output


def test_windows_install_runs_only_with_confirm(tmp_path) -> None:
    calls: list[list[str]] = []

    def runner(command: list[str], stdin: str | None = None) -> CommandRunResult:
        calls.append(command)
        return CommandRunResult(returncode=0, stdout="registered")

    spec = AutostartSpec(config_path=tmp_path / "current_pc.toml")

    result = install_windows_autostart(spec, confirm=True, runner=runner)

    assert result.changed is True
    assert result.status == "installed"
    assert calls
    assert calls[0][0] == "powershell"
    assert "Register-ScheduledTask" in calls[0][-1]


def test_windows_uninstall_is_dry_run_without_confirm() -> None:
    result = uninstall_windows_autostart(confirm=False)

    assert result.changed is False
    assert result.status == "dry_run"
    assert "Unregister-ScheduledTask" in result.output


def test_windows_status_reports_installed_from_runner() -> None:
    def runner(command: list[str], stdin: str | None = None) -> CommandRunResult:
        assert "Get-ScheduledTask" in command[-1]
        return CommandRunResult(returncode=0, stdout="Machine Presence SDK\n")

    result = windows_autostart_status(runner=runner)

    assert result.status == "installed"
    assert result.changed is False


def test_systemd_install_is_dry_run_without_confirm(tmp_path) -> None:
    spec = AutostartSpec(config_path=tmp_path / "current_pc.toml")

    result = install_systemd_autostart(spec, confirm=False)

    assert result.changed is False
    assert result.status == "dry_run"
    assert "systemctl --user enable --now machine-presence.service" in result.output
    assert "[Service]" in result.output


def test_systemd_install_confirm_writes_user_service(tmp_path) -> None:
    calls: list[list[str]] = []

    def runner(command: list[str], stdin: str | None = None) -> CommandRunResult:
        calls.append(command)
        return CommandRunResult(returncode=0)

    spec = AutostartSpec(config_path=tmp_path / "current_pc.toml")

    result = install_systemd_autostart(
        spec,
        confirm=True,
        runner=runner,
        user_service_dir=tmp_path / "systemd-user",
    )

    unit_path = tmp_path / "systemd-user" / "machine-presence.service"
    assert result.status == "installed"
    assert unit_path.exists()
    assert "ExecStart=/usr/bin/env machine_presence serve" in unit_path.read_text(
        encoding="utf-8"
    )
    assert calls == [
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", "machine-presence.service"],
    ]


def test_systemd_uninstall_confirm_removes_user_service(tmp_path) -> None:
    calls: list[list[str]] = []
    service_dir = tmp_path / "systemd-user"
    service_dir.mkdir()
    unit_path = service_dir / "machine-presence.service"
    unit_path.write_text("[Unit]\n", encoding="utf-8")

    def runner(command: list[str], stdin: str | None = None) -> CommandRunResult:
        calls.append(command)
        return CommandRunResult(returncode=0)

    result = uninstall_systemd_autostart(
        confirm=True,
        runner=runner,
        user_service_dir=service_dir,
    )

    assert result.status == "uninstalled"
    assert not unit_path.exists()
    assert calls == [
        ["systemctl", "--user", "disable", "--now", "machine-presence.service"],
        ["systemctl", "--user", "daemon-reload"],
    ]


def test_systemd_status_uses_systemctl_runner() -> None:
    def runner(command: list[str], stdin: str | None = None) -> CommandRunResult:
        assert command == ["systemctl", "--user", "is-enabled", "machine-presence.service"]
        return CommandRunResult(returncode=0, stdout="enabled\n")

    result = systemd_autostart_status(runner=runner)

    assert result.status == "installed"
    assert result.output == "enabled"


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


def test_cli_install_windows_dry_run_does_not_modify_system(capsys) -> None:
    exit_code = cli.main(
        [
            "autostart",
            "install-windows",
            "--config",
            "examples/current_pc.toml",
            "--port",
            "8765",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "dry_run\tautostart" in captured.out
    assert "Register-ScheduledTask" in captured.out


def test_cli_uninstall_systemd_dry_run_does_not_modify_system(capsys) -> None:
    exit_code = cli.main(["autostart", "uninstall-systemd"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "dry_run\tautostart" in captured.out
    assert "systemctl --user disable --now machine-presence.service" in captured.out


def test_cli_status_can_show_expected_serve_command(monkeypatch, capsys) -> None:
    def fake_status(**kwargs) -> AutostartOperationResult:
        assert kwargs["platform_name"] == "windows"
        return AutostartOperationResult(
            changed=False,
            status="not_installed",
            summary="not installed",
        )

    monkeypatch.setattr(cli, "autostart_status", fake_status)

    exit_code = cli.main(
        [
            "autostart",
            "status",
            "--platform",
            "windows",
            "--config",
            "examples/current_pc_mobile.toml",
            "--host",
            "127.0.0.1",
            "--port",
            "8765",
            "--token-file",
            ".machine_presence/control-token.txt",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "not_installed\tautostart\tnot installed" in captured.out
    assert "Expected serve command:" in captured.out
    assert "machine_presence serve --config" in captured.out
    assert "--token-file" in captured.out
