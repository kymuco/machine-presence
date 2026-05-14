from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from machine_presence.adapters.registry import AdapterConfigError, AdapterRegistry
from machine_presence.audit.sinks import DEFAULT_AUDIT_LOG_PATH
from machine_presence.config.schema import MachineConfig
from machine_presence.core import DomainValidationError, RemoteSessionProfile
from machine_presence.core.registry import MachineRegistry


class ConfigError(ValueError):
    """Raised when machine_presence.toml cannot be loaded as a valid config."""


def load_machine_registry(config_path: str | Path) -> MachineRegistry:
    path = Path(config_path)
    data = _load_toml(path)
    machine_configs = _parse_machine_configs(data)

    try:
        return MachineRegistry(config.to_endpoint() for config in machine_configs)
    except DomainValidationError as exc:
        raise ConfigError(str(exc)) from exc


def load_adapter_registry(config_path: str | Path) -> AdapterRegistry:
    path = Path(config_path)
    data = _load_toml(path)
    adapter_configs = _parse_adapter_configs(data)

    try:
        return AdapterRegistry.from_config(adapter_configs)
    except (AdapterConfigError, ValueError) as exc:
        raise ConfigError(str(exc)) from exc


def load_audit_log_path(config_path: str | Path) -> Path:
    path = Path(config_path)
    data = _load_toml(path)
    audit_data = data.get("audit", {})
    if not isinstance(audit_data, dict):
        raise ConfigError("'audit' must be a TOML table")

    audit_path = audit_data.get("path", DEFAULT_AUDIT_LOG_PATH)
    if not isinstance(audit_path, (str, Path)) or not str(audit_path).strip():
        raise ConfigError("'audit.path' must be a non-empty string")
    return Path(audit_path)


def _load_toml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")
    if not path.is_file():
        raise ConfigError(f"Config path is not a file: {path}")

    try:
        with path.open("rb") as config_file:
            return tomllib.load(config_file)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Invalid TOML in {path}: {exc}") from exc
    except OSError as exc:
        raise ConfigError(f"Could not read config file {path}: {exc}") from exc


def _parse_machine_configs(data: dict[str, Any]) -> list[MachineConfig]:
    machines_data = data.get("machines", {})
    if not isinstance(machines_data, dict):
        raise ConfigError("'machines' must be a TOML table")

    machine_configs: list[MachineConfig] = []
    for machine_id, machine_data in machines_data.items():
        if not isinstance(machine_data, dict):
            raise ConfigError(f"Machine '{machine_id}' must be a TOML table")
        machine_configs.append(_parse_machine_config(machine_id, machine_data))

    return machine_configs


def _parse_adapter_configs(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    machines_data = data.get("machines", {})
    if not isinstance(machines_data, dict):
        raise ConfigError("'machines' must be a TOML table")

    adapter_configs: dict[str, dict[str, Any]] = {}
    for machine_id, machine_data in machines_data.items():
        if not isinstance(machine_data, dict):
            raise ConfigError(f"Machine '{machine_id}' must be a TOML table")
        adapters = machine_data.get("adapters", {})
        if not isinstance(adapters, dict):
            raise ConfigError(f"Machine '{machine_id}': 'adapters' must be a TOML table")
        adapter_configs[machine_id] = adapters

    return adapter_configs


def _parse_machine_config(machine_id: str, data: dict[str, Any]) -> MachineConfig:
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError(f"Machine '{machine_id}': 'name' must be a non-empty string")

    tags = data.get("tags", [])
    if not _is_string_list(tags):
        raise ConfigError(f"Machine '{machine_id}': 'tags' must be a list of strings")

    capabilities = data.get("capabilities", [])
    if not _is_string_list(capabilities):
        raise ConfigError(
            f"Machine '{machine_id}': 'capabilities' must be a list of capability names"
        )

    metadata = data.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ConfigError(f"Machine '{machine_id}': 'metadata' must be a TOML table")

    remote_profiles = _parse_remote_profiles(machine_id, data.get("remote_profiles", {}))

    return MachineConfig(
        id=machine_id,
        name=name,
        tags=tuple(tags),
        capabilities=tuple(capabilities),
        metadata=dict(metadata),
        remote_profiles=remote_profiles,
    )


def _is_string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _parse_remote_profiles(
    machine_id: str,
    remote_profiles_data: Any,
) -> tuple[RemoteSessionProfile, ...]:
    if remote_profiles_data is None:
        return ()
    if not isinstance(remote_profiles_data, dict):
        raise ConfigError(f"Machine '{machine_id}': 'remote_profiles' must be a TOML table")

    profiles: list[RemoteSessionProfile] = []
    for profile_id, profile_data in remote_profiles_data.items():
        if not isinstance(profile_data, dict):
            raise ConfigError(
                f"Machine '{machine_id}': remote profile '{profile_id}' must be a TOML table"
            )
        try:
            profiles.append(RemoteSessionProfile.from_dict({"id": profile_id, **profile_data}))
        except DomainValidationError as exc:
            raise ConfigError(f"Machine '{machine_id}': {exc}") from exc
    return tuple(profiles)
