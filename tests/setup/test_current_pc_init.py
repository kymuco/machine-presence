from __future__ import annotations

import pytest

import machine_presence.cli as cli
import machine_presence.setup_wizard as setup_wizard
from machine_presence.config import load_machine_registry
from machine_presence.diagnostics import NetworkInfo
from machine_presence.setup_wizard import CurrentPcInitOptions, init_current_pc


def test_init_current_pc_writes_safe_config_and_token(tmp_path) -> None:
    config_path = tmp_path / "current_pc.toml"
    token_path = tmp_path / "control-token.txt"

    result = init_current_pc(
        CurrentPcInitOptions(config_path=config_path, token_file_path=token_path),
        network_info=_network_info(),
        token_factory=lambda: "fixed-secret-token",
    )

    config_text = config_path.read_text(encoding="utf-8")
    registry = load_machine_registry(config_path)
    machine = registry.get("current_pc")

    assert result.token_file_status == "created"
    assert token_path.read_text(encoding="utf-8") == "fixed-secret-token\n"
    assert "fixed-secret-token" not in config_text
    assert "kind = \"local\"" in config_text
    assert "kind = \"tailscale_status\"" in config_text
    assert "http://192.0.2.10:8765" in config_text
    assert machine.name == "home-pc"
    assert machine.capabilities.health_probe is True
    assert machine.capabilities.remote_session is True
    assert machine.capabilities.audit_log is True
    assert [profile.id for profile in machine.remote_profiles] == [
        "web_ui",
        "chrome_remote_desktop",
    ]
    assert result.serve_command == (
        "machine_presence",
        "serve",
        "--config",
        str(config_path),
        "--host",
        "192.0.2.10",
        "--port",
        "8765",
        "--token-file",
        str(token_path),
    )


def test_init_current_pc_reuses_existing_token_without_printing_or_overwriting(tmp_path) -> None:
    config_path = tmp_path / "current_pc.toml"
    token_path = tmp_path / "control-token.txt"
    token_path.write_text("existing-secret\n", encoding="utf-8")

    result = init_current_pc(
        CurrentPcInitOptions(config_path=config_path, token_file_path=token_path),
        network_info=_network_info(),
        token_factory=_unexpected_token_factory,
    )

    assert result.token_file_status == "reused"
    assert token_path.read_text(encoding="utf-8") == "existing-secret\n"


def test_init_current_pc_rejects_existing_config_without_force(tmp_path) -> None:
    config_path = tmp_path / "current_pc.toml"
    config_path.write_text("existing\n", encoding="utf-8")

    with pytest.raises(ValueError, match="already exists"):
        init_current_pc(
            CurrentPcInitOptions(
                config_path=config_path,
                token_file_path=tmp_path / "control-token.txt",
            ),
            network_info=_network_info(),
            token_factory=lambda: "fixed-secret-token",
        )


def test_cli_init_current_pc_prints_next_commands_without_raw_token(
    tmp_path,
    monkeypatch,
    capsys,
) -> None:
    config_path = tmp_path / "current_pc.toml"
    token_path = tmp_path / "control-token.txt"
    monkeypatch.setattr(setup_wizard, "collect_network_info", lambda: _network_info())

    exit_code = cli.main(
        [
            "init",
            "current-pc",
            "--output",
            str(config_path),
            "--token-file",
            str(token_path),
        ]
    )
    captured = capsys.readouterr()
    token = token_path.read_text(encoding="utf-8").strip()

    assert exit_code == 0
    assert "created\tcurrent_pc_init\tCurrent PC phone-control profile is ready." in (
        captured.out
    )
    assert "machine_presence serve" in captured.out
    assert "--host 192.0.2.10" in captured.out
    assert "Phone URL:\thttp://192.0.2.10:8765" in captured.out
    assert token not in captured.out
    assert captured.err == ""


def test_init_current_pc_can_omit_tailscale_adapter(tmp_path) -> None:
    config_path = tmp_path / "current_pc.toml"

    init_current_pc(
        CurrentPcInitOptions(
            config_path=config_path,
            token_file_path=tmp_path / "control-token.txt",
            include_tailscale=False,
        ),
        network_info=_network_info(),
        token_factory=lambda: "fixed-secret-token",
    )

    config_text = config_path.read_text(encoding="utf-8")

    assert "tailscale_status" not in config_text
    assert "chrome_remote_desktop" in config_text


def _network_info() -> NetworkInfo:
    return NetworkInfo(
        hostname="home-pc",
        lan_ipv4=("192.168.1.10",),
        tailscale_ipv4=("192.0.2.10",),
        tailscale_available=True,
    )


def _unexpected_token_factory() -> str:
    raise AssertionError("token factory should not be called when token file exists")
