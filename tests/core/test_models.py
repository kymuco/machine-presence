from __future__ import annotations

import pytest

from machine_presence.core import Capabilities, DomainValidationError, MachineEndpoint, MachineState


def test_machine_endpoint_creation_and_serialization() -> None:
    machine = MachineEndpoint(
        id="lab-pc-1",
        name="Lab PC 1",
        tags=("lab", "windows"),
        capabilities=Capabilities(
            power_control=True,
            remote_session=True,
            health_probe=True,
            audit_log=True,
        ),
        metadata={"owner": "qa"},
    )

    assert machine.id == "lab-pc-1"
    assert machine.capabilities.power_control is True
    assert machine.to_dict() == {
        "id": "lab-pc-1",
        "name": "Lab PC 1",
        "tags": ["lab", "windows"],
        "capabilities": {
            "power_control": True,
            "remote_session": True,
            "health_probe": True,
            "kvm_view": False,
            "hid_input": False,
            "audit_log": True,
        },
        "metadata": {"owner": "qa"},
        "remote_profiles": [],
    }


def test_machine_endpoint_from_dict_validates_required_fields() -> None:
    with pytest.raises(DomainValidationError, match="Missing machine endpoint field"):
        MachineEndpoint.from_dict({"id": "lab-pc-1"})


def test_machine_endpoint_from_dict_roundtrip() -> None:
    data = {
        "id": "vm-1",
        "name": "VM 1",
        "tags": ["vm"],
        "capabilities": {"health_probe": True, "remote_session": True},
        "metadata": {"kind": "mock"},
    }

    machine = MachineEndpoint.from_dict(data)

    assert machine.tags == ("vm",)
    assert machine.capabilities.health_probe is True
    assert machine.to_dict()["capabilities"]["power_control"] is False


def test_capabilities_reject_unknown_or_non_boolean_fields() -> None:
    with pytest.raises(DomainValidationError, match="Unknown capability"):
        Capabilities.from_dict({"power_control": True, "unknown": True})

    with pytest.raises(DomainValidationError, match="must be a boolean"):
        Capabilities.from_dict({"power_control": "yes"})


def test_machine_state_values_are_serializable_strings() -> None:
    assert MachineState.OS_ONLINE.value == "os_online"
    assert {state.value for state in MachineState} >= {"unknown", "error", "kvm_online"}
