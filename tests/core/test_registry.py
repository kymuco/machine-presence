from __future__ import annotations

import pytest

from machine_presence.core import (
    Capabilities,
    DomainValidationError,
    MachineEndpoint,
    MachineRegistry,
)


def test_registry_lists_and_gets_machines_by_id() -> None:
    registry = MachineRegistry(
        [
            MachineEndpoint(
                id="home_pc",
                name="Home PC",
                capabilities=Capabilities(remote_session=True),
            ),
            MachineEndpoint(id="mock_server", name="Mock Server"),
        ]
    )

    assert [machine.id for machine in registry.list_machines()] == ["home_pc", "mock_server"]
    assert registry.get("home_pc").name == "Home PC"
    assert registry.get_or_none("missing") is None


def test_registry_rejects_duplicate_machine_ids() -> None:
    with pytest.raises(DomainValidationError, match="Duplicate machine id: home_pc"):
        MachineRegistry(
            [
                MachineEndpoint(id="home_pc", name="Home PC"),
                MachineEndpoint(id="home_pc", name="Duplicate Home PC"),
            ]
        )


def test_registry_reports_unknown_machine_id() -> None:
    registry = MachineRegistry([MachineEndpoint(id="home_pc", name="Home PC")])

    with pytest.raises(DomainValidationError, match="Unknown machine id: missing"):
        registry.get("missing")
