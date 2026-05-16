"""Core domain model for Machine Presence SDK."""

from machine_presence.core.actions import ActionType, MachineAction, ResultStatus, RiskLevel
from machine_presence.core.capabilities import Capabilities
from machine_presence.core.errors import DomainValidationError
from machine_presence.core.models import MachineEndpoint, MachineState
from machine_presence.core.presence import (
    MachinePresenceEvidence,
    MachinePresenceStatus,
    PresenceStatus,
)
from machine_presence.core.registry import MachineRegistry
from machine_presence.core.sessions import RemoteSessionProfile, RemoteSessionType

__all__ = [
    "ActionType",
    "Capabilities",
    "DomainValidationError",
    "MachineAction",
    "MachineEndpoint",
    "MachinePresenceEvidence",
    "MachinePresenceStatus",
    "MachineRegistry",
    "MachineState",
    "PresenceStatus",
    "RemoteSessionProfile",
    "RemoteSessionType",
    "ResultStatus",
    "RiskLevel",
]
