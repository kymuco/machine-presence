from __future__ import annotations

import asyncio
import json
import os
import socket
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from machine_presence import __version__

DEFAULT_HEARTBEAT_PATH = Path(".machine_presence") / "heartbeat.json"
DEFAULT_HEARTBEAT_INTERVAL_SECONDS = 5.0
DEFAULT_STALE_AFTER_SECONDS = 15.0
DEFAULT_OFFLINE_AFTER_SECONDS = 60.0


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class HeartbeatRuntimeConfig:
    path: Path = DEFAULT_HEARTBEAT_PATH
    bind_host: str = "127.0.0.1"
    port: int = 8765
    interval_seconds: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", Path(self.path))
        if not isinstance(self.bind_host, str) or not self.bind_host.strip():
            raise ValueError("heartbeat bind_host must be a non-empty string")
        if isinstance(self.port, bool) or not isinstance(self.port, int):
            raise ValueError("heartbeat port must be an integer")
        if self.port < 1 or self.port > 65535:
            raise ValueError("heartbeat port must be between 1 and 65535")
        if self.interval_seconds <= 0:
            raise ValueError("heartbeat interval_seconds must be positive")


@dataclass(frozen=True, slots=True)
class HeartbeatPayload:
    timestamp: datetime
    hostname: str
    process_id: int
    version: str
    uptime_seconds: float
    bind_host: str
    port: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HeartbeatPayload:
        return cls(
            timestamp=_parse_timestamp(data["timestamp"]),
            hostname=_require_text("hostname", data["hostname"]),
            process_id=_require_int("process_id", data["process_id"]),
            version=_require_text("version", data["version"]),
            uptime_seconds=_require_number("uptime_seconds", data["uptime_seconds"]),
            bind_host=_require_text("bind_host", data["bind_host"]),
            port=_require_int("port", data["port"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": _format_timestamp(self.timestamp),
            "hostname": self.hostname,
            "process_id": self.process_id,
            "version": self.version,
            "uptime_seconds": self.uptime_seconds,
            "bind_host": self.bind_host,
            "port": self.port,
        }


@dataclass(frozen=True, slots=True)
class HeartbeatStatus:
    status: str
    path: str
    summary: str
    heartbeat: HeartbeatPayload | None = None
    age_seconds: float | None = None
    message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "status": self.status,
            "path": self.path,
            "summary": self.summary,
            "age_seconds": self.age_seconds,
            "heartbeat": self.heartbeat.to_dict() if self.heartbeat is not None else None,
        }
        if self.message:
            data["message"] = self.message
        return data


@dataclass(slots=True)
class HeartbeatWriter:
    path: Path = DEFAULT_HEARTBEAT_PATH
    bind_host: str = "127.0.0.1"
    port: int = 8765
    clock: Any = _utc_now
    monotonic_clock: Any = time.monotonic
    hostname_reader: Any = socket.gethostname
    process_id_reader: Any = os.getpid
    version: str = __version__
    _start_monotonic: float = field(init=False)

    def __post_init__(self) -> None:
        self.path = Path(self.path)
        self._start_monotonic = float(self.monotonic_clock())

    def write(self) -> HeartbeatPayload:
        payload = HeartbeatPayload(
            timestamp=self.clock(),
            hostname=_safe_text(self.hostname_reader(), fallback="unknown"),
            process_id=int(self.process_id_reader()),
            version=self.version,
            uptime_seconds=max(0.0, float(self.monotonic_clock()) - self._start_monotonic),
            bind_host=self.bind_host,
            port=self.port,
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_name(f"{self.path.name}.tmp")
        tmp_path.write_text(json.dumps(payload.to_dict(), sort_keys=True), encoding="utf-8")
        tmp_path.replace(self.path)
        return payload


class HeartbeatSupervisor:
    def __init__(
        self,
        writer: HeartbeatWriter,
        *,
        interval_seconds: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("heartbeat interval_seconds must be positive")
        self.writer = writer
        self.interval_seconds = interval_seconds
        self.last_error: str | None = None
        self._stop_event: asyncio.Event | None = None
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stop_event = asyncio.Event()
        self._write_once()
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is None or self._stop_event is None:
            return
        self._stop_event.set()
        await self._task
        self._task = None
        self._stop_event = None

    async def _run(self) -> None:
        if self._stop_event is None:
            return
        while True:
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self.interval_seconds,
                )
                return
            except TimeoutError:
                self._write_once()

    def _write_once(self) -> None:
        try:
            self.writer.write()
            self.last_error = None
        except Exception as exc:
            self.last_error = str(exc)


def read_heartbeat_status(
    path: str | Path = DEFAULT_HEARTBEAT_PATH,
    *,
    clock: Any = _utc_now,
    stale_after_seconds: float = DEFAULT_STALE_AFTER_SECONDS,
    offline_after_seconds: float = DEFAULT_OFFLINE_AFTER_SECONDS,
) -> HeartbeatStatus:
    heartbeat_path = Path(path)
    if not heartbeat_path.exists():
        return HeartbeatStatus(
            status="offline",
            path=str(heartbeat_path),
            summary="No local Machine Presence heartbeat file was found.",
        )

    try:
        data = json.loads(heartbeat_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("heartbeat JSON root must be an object")
        heartbeat = HeartbeatPayload.from_dict(data)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return HeartbeatStatus(
            status="degraded",
            path=str(heartbeat_path),
            summary="Local Machine Presence heartbeat file is unreadable.",
            message=str(exc),
        )

    age_seconds = max(0.0, (clock() - heartbeat.timestamp).total_seconds())
    if age_seconds <= stale_after_seconds:
        return HeartbeatStatus(
            status="online",
            path=str(heartbeat_path),
            summary="Local Machine Presence service heartbeat is fresh.",
            heartbeat=heartbeat,
            age_seconds=age_seconds,
        )
    if age_seconds <= offline_after_seconds:
        return HeartbeatStatus(
            status="degraded",
            path=str(heartbeat_path),
            summary="Local Machine Presence service heartbeat is stale.",
            heartbeat=heartbeat,
            age_seconds=age_seconds,
        )
    return HeartbeatStatus(
        status="offline",
        path=str(heartbeat_path),
        summary="Local Machine Presence service heartbeat is too old.",
        heartbeat=heartbeat,
        age_seconds=age_seconds,
    )


def _parse_timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp must be a non-empty string")
    timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if timestamp.tzinfo is None:
        return timestamp.replace(tzinfo=UTC)
    return timestamp.astimezone(UTC)


def _format_timestamp(value: datetime) -> str:
    timestamp = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _require_text(field_name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


def _require_int(field_name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} must be an integer")
    return value


def _require_number(field_name: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ValueError(f"{field_name} must be a number")
    return float(value)


def _safe_text(value: Any, *, fallback: str) -> str:
    return value if isinstance(value, str) and value.strip() else fallback
