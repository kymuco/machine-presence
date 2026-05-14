"""Core domain model for Machine Presence SDK."""

from machine_presence.core.actions import ActionType, MachineAction, ResultStatus, RiskLevel
from machine_presence.core.capabilities import Capabilities
from machine_presence.core.errors import DomainValidationError
from machine_presence.core.models import MachineEndpoint, MachineState
from machine_presence.core.registry import MachineRegistry

__all__ = [
    "ActionType",
    "Capabilities",
    "DomainValidationError",
    "MachineAction",
    "MachineEndpoint",
    "MachineRegistry",
    "MachineState",
    "ResultStatus",
    "RiskLevel",
]
