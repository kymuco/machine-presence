from __future__ import annotations

from pathlib import Path

import pytest

from machine_presence.config import ConfigError, load_machine_registry


def test_load_example_config() -> None:
    registry = load_machine_registry(Path("examples/machine_presence.toml"))

    machines = registry.list_machines()
    assert [machine.id for machine in machines] == ["home_pc", "mock_server"]
    assert registry.get("home_pc").name == "Home PC"
    assert registry.get("mock_server").capabilities.kvm_view is True
    assert [profile.id for profile in registry.get("home_pc").remote_profiles] == [
        "rustdesk",
        "rdp_tailscale",
        "browser",
    ]
    assert registry.get("home_pc").remote_profiles[1].type.value == "rdp"


def test_unknown_capability_reports_clear_error(tmp_path: Path) -> None:
    config_path = tmp_path / "machine_presence.toml"
    config_path.write_text(
        """
[machines.bad]
name = "Bad Machine"
capabilities = ["teleport"]
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="Unknown capability 'teleport'"):
        load_machine_registry(config_path)


def test_invalid_remote_profile_reports_clear_error(tmp_path: Path) -> None:
    config_path = tmp_path / "machine_presence.toml"
    config_path.write_text(
        """
[machines.home_pc]
name = "Home PC"

[machines.home_pc.remote_profiles.bad]
type = "rdp"
label = "Broken RDP"
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="requires 'host'"):
        load_machine_registry(config_path)


def test_missing_config_file_reports_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="Config file not found"):
        load_machine_registry(tmp_path / "missing.toml")


def test_invalid_toml_reports_clear_error(tmp_path: Path) -> None:
    config_path = tmp_path / "machine_presence.toml"
    config_path.write_text("[machines.bad", encoding="utf-8")

    with pytest.raises(ConfigError, match="Invalid TOML"):
        load_machine_registry(config_path)


def test_duplicate_machine_table_reports_config_error(tmp_path: Path) -> None:
    config_path = tmp_path / "machine_presence.toml"
    config_path.write_text(
        """
[machines.dup]
name = "First"

[machines.dup]
name = "Second"
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="Invalid TOML"):
        load_machine_registry(config_path)
