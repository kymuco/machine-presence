from __future__ import annotations

from datetime import UTC, datetime

import pytest

from machine_presence.core import (
    DomainValidationError,
    MachinePresenceEvidence,
    MachinePresenceStatus,
    PresenceStatus,
)


def test_presence_status_serializes_evidence() -> None:
    checked_at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    evidence = MachinePresenceEvidence(
        source="health_probe",
        adapter_kind="mock",
        status=PresenceStatus.ONLINE,
        confidence=0.93,
        observed_at=checked_at,
        result_status="success",
        action_type="probe",
        summary="Health probe reached the machine.",
        data={"reachable": True},
    )

    presence = MachinePresenceStatus(
        machine_id="home_pc",
        status="online",
        confidence=0.93,
        summary="Machine is online.",
        checked_at=checked_at,
        last_seen=checked_at,
        evidence=(evidence,),
    )

    assert presence.to_dict() == {
        "machine_id": "home_pc",
        "status": "online",
        "confidence": 0.93,
        "summary": "Machine is online.",
        "checked_at": "2026-01-02T03:04:05+00:00",
        "last_seen": "2026-01-02T03:04:05+00:00",
        "evidence": [
            {
                "source": "health_probe",
                "status": "online",
                "summary": "Health probe reached the machine.",
                "confidence": 0.93,
                "observed_at": "2026-01-02T03:04:05+00:00",
                "data": {"reachable": True},
                "adapter_kind": "mock",
                "result_status": "success",
                "action_type": "probe",
            }
        ],
    }


def test_presence_rejects_invalid_confidence() -> None:
    with pytest.raises(DomainValidationError, match="between 0 and 1"):
        MachinePresenceEvidence(
            source="health_probe",
            status="online",
            confidence=1.5,
            observed_at=datetime.now(UTC),
            summary="Invalid confidence.",
        )


def test_presence_normalizes_naive_datetimes_to_utc() -> None:
    evidence = MachinePresenceEvidence(
        source="health_probe",
        status="online",
        confidence=1,
        observed_at=datetime(2026, 1, 2, 3, 4, 5),
        summary="Naive timestamp.",
    )

    assert evidence.observed_at.tzinfo is UTC
