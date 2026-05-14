from __future__ import annotations

import platform
import socket
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from machine_presence.core import (
    ActionType,
    MachineAction,
    MachineEndpoint,
    MachineState,
    ResultStatus,
)

ReaderT = TypeVar("ReaderT")


@dataclass(frozen=True, slots=True)
class LocalHealthProbe:
    hostname_reader: Callable[[], str] = socket.gethostname
    platform_reader: Callable[[], str] = platform.platform
    python_version_reader: Callable[[], str] = field(default=lambda: sys.version.split()[0])
    uptime_reader: Callable[[], float | None] = field(default=lambda: _safe_uptime_seconds())

    def probe(self, machine: MachineEndpoint) -> MachineAction:
        info: dict[str, Any] = {
            "reachable": True,
            "hostname": _safe_read(self.hostname_reader),
            "platform": _safe_read(self.platform_reader),
            "python_version": _safe_read(self.python_version_reader),
        }
        unavailable: list[str] = [key for key, value in info.items() if value is None]

        uptime_seconds = _safe_read(self.uptime_reader)
        if uptime_seconds is None:
            unavailable.append("uptime_seconds")
        else:
            info["uptime_seconds"] = uptime_seconds

        partial = bool(unavailable)
        info["partial"] = partial
        info["unavailable"] = unavailable
        info["state"] = MachineState.DEGRADED.value if partial else MachineState.OS_ONLINE.value

        summary = (
            f"{machine.name} local software probe returned partial information."
            if partial
            else f"{machine.name} local software probe succeeded."
        )
        return MachineAction(
            machine_id=machine.id,
            action_type=ActionType.PROBE,
        ).with_result(ResultStatus.SUCCESS, result=info, summary=summary)


@dataclass(frozen=True, slots=True)
class LocalRemoteSessionProvider:
    target: str

    def open_session(self, machine: MachineEndpoint) -> MachineAction:
        return MachineAction(
            machine_id=machine.id,
            action_type=ActionType.OPEN_REMOTE_SESSION,
        ).with_result(
            ResultStatus.SUCCESS,
            result={"url": self.target},
            summary=f"Configured local remote session target for {machine.name}: {self.target}",
        )


def _safe_read(reader: Callable[[], ReaderT]) -> ReaderT | None:
    try:
        return reader()
    except Exception:
        return None


def _safe_uptime_seconds() -> float | None:
    system = platform.system().lower()
    if system == "windows":
        return _windows_uptime_seconds()
    if system == "linux":
        return _linux_uptime_seconds()
    return None


def _windows_uptime_seconds() -> float | None:
    try:
        import ctypes

        return ctypes.windll.kernel32.GetTickCount64() / 1000.0
    except Exception:
        return None


def _linux_uptime_seconds() -> float | None:
    try:
        uptime_text = open("/proc/uptime", encoding="utf-8").read().split()[0]
        return float(uptime_text)
    except Exception:
        return None
