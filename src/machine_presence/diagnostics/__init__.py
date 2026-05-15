"""Connectivity diagnostics for Machine Presence SDK."""

from machine_presence.diagnostics.doctor import (
    DiagnosticCheck,
    DiagnosticReport,
    PortCheck,
    run_connectivity_doctor,
)
from machine_presence.diagnostics.network import (
    CommandResult,
    NetworkInfo,
    NetworkInspector,
    collect_network_info,
)

__all__ = [
    "CommandResult",
    "DiagnosticCheck",
    "DiagnosticReport",
    "NetworkInfo",
    "NetworkInspector",
    "PortCheck",
    "collect_network_info",
    "run_connectivity_doctor",
]
