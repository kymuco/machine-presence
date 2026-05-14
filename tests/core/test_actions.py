from __future__ import annotations

import pytest

from machine_presence.core import (
    ActionType,
    DomainValidationError,
    MachineAction,
    ResultStatus,
    RiskLevel,
)


def test_action_creation_defaults_safe_status_and_risk() -> None:
    action = MachineAction(machine_id="lab-pc-1", action_type=ActionType.STATUS)

    assert action.machine_id == "lab-pc-1"
    assert action.action_type is ActionType.STATUS
    assert action.risk_level is RiskLevel.NONE
    assert action.requires_confirmation is False
    assert action.status is ResultStatus.PENDING_CONFIRMATION
    assert action.id


def test_action_serialization_and_from_dict_accept_string_enums() -> None:
    action = MachineAction.from_dict(
        {
            "id": "action-1",
            "machine_id": "lab-pc-1",
            "action_type": "probe",
            "status": "success",
            "summary": "Machine responded to mock probe.",
        }
    )

    assert action.action_type is ActionType.PROBE
    assert action.risk_level is RiskLevel.LOW
    assert action.status is ResultStatus.SUCCESS
    assert action.to_dict() == {
        "id": "action-1",
        "machine_id": "lab-pc-1",
        "action_type": "probe",
        "risk_level": "low",
        "requires_confirmation": False,
        "status": "success",
        "result": {},
        "summary": "Machine responded to mock probe.",
    }


@pytest.mark.parametrize(
    "action_type",
    [
        ActionType.POWER_OFF,
        ActionType.REBOOT,
        ActionType.SEND_KEY,
        ActionType.SEND_MACRO,
    ],
)
def test_dangerous_actions_require_confirmation_by_default(action_type: ActionType) -> None:
    action = MachineAction(machine_id="lab-pc-1", action_type=action_type)

    assert action.requires_confirmation is True
    assert action.risk_level is RiskLevel.HIGH


def test_action_requires_machine_id_and_action_type() -> None:
    with pytest.raises(TypeError):
        MachineAction(action_type=ActionType.PROBE)

    with pytest.raises(TypeError):
        MachineAction(machine_id="lab-pc-1")

    with pytest.raises(DomainValidationError, match="machine_id"):
        MachineAction(machine_id="", action_type=ActionType.PROBE)

    with pytest.raises(DomainValidationError, match="Missing action field"):
        MachineAction.from_dict({"machine_id": "lab-pc-1"})


def test_action_rejects_unknown_action_type() -> None:
    with pytest.raises(DomainValidationError, match="Invalid action_type"):
        MachineAction(machine_id="lab-pc-1", action_type="format_disk")


def test_action_with_result_returns_updated_action() -> None:
    action = MachineAction(machine_id="lab-pc-1", action_type=ActionType.CAPTURE_SCREEN)
    completed = action.with_result(
        ResultStatus.UNSUPPORTED,
        result={"adapter": "mock"},
        summary="Screen capture is not supported by this mock endpoint.",
    )

    assert completed.id == action.id
    assert completed.status is ResultStatus.UNSUPPORTED
    assert completed.result == {"adapter": "mock"}
    assert completed.summary == "Screen capture is not supported by this mock endpoint."
