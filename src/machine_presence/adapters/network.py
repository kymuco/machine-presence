from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from machine_presence.core import (
    ActionType,
    MachineAction,
    MachineEndpoint,
    MachineState,
    ResultStatus,
)


class TCPConnector(Protocol):
    def connect(self, host: str, port: int, *, timeout_seconds: float) -> None: ...


class HTTPProbeTransport(Protocol):
    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> int: ...


@dataclass(frozen=True, slots=True)
class SocketTCPConnector:
    def connect(self, host: str, port: int, *, timeout_seconds: float) -> None:
        import socket

        with socket.create_connection((host, port), timeout=timeout_seconds):
            return


@dataclass(frozen=True, slots=True)
class UrllibHTTPProbeTransport:
    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> int:
        request = Request(url, headers=dict(headers), method="GET")
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                return response.status
        except HTTPError as exc:
            return exc.code


@dataclass(frozen=True, slots=True)
class TCPProbe:
    host: str
    port: int
    timeout_seconds: float
    connector: TCPConnector = field(default_factory=SocketTCPConnector)

    def __post_init__(self) -> None:
        _validate_host(self.host)
        _validate_port(self.port)
        _validate_timeout(self.timeout_seconds)

    def probe(self, machine: MachineEndpoint) -> MachineAction:
        try:
            self.connector.connect(
                self.host,
                self.port,
                timeout_seconds=float(self.timeout_seconds),
            )
        except TimeoutError as exc:
            return _failed_probe(
                machine,
                kind="tcp",
                target=f"{self.host}:{self.port}",
                error_type="timeout",
                state=MachineState.DEGRADED,
                summary=f"{machine.name} TCP probe timed out for {self.host}:{self.port}.",
                error=str(exc),
                details=self._details(reachable=False),
            )
        except ConnectionRefusedError as exc:
            return _failed_probe(
                machine,
                kind="tcp",
                target=f"{self.host}:{self.port}",
                error_type="connection_refused",
                state=MachineState.OFFLINE,
                summary=f"{machine.name} TCP probe was refused by {self.host}:{self.port}.",
                error=str(exc),
                details=self._details(reachable=False),
            )
        except OSError as exc:
            return _failed_probe(
                machine,
                kind="tcp",
                target=f"{self.host}:{self.port}",
                error_type="network_error",
                state=MachineState.DEGRADED,
                summary=f"{machine.name} TCP probe failed for {self.host}:{self.port}.",
                error=str(exc),
                details=self._details(reachable=False),
            )

        return MachineAction(machine_id=machine.id, action_type=ActionType.PROBE).with_result(
            ResultStatus.SUCCESS,
            result={
                **self._details(reachable=True),
                "state": MachineState.REMOTE_ACCESS_READY.value,
            },
            summary=f"{machine.name} TCP probe reached {self.host}:{self.port}.",
        )

    def _details(self, *, reachable: bool) -> dict[str, object]:
        return {
            "kind": "tcp",
            "host": self.host,
            "port": self.port,
            "timeout_seconds": float(self.timeout_seconds),
            "reachable": reachable,
        }


@dataclass(frozen=True, slots=True)
class HTTPProbe:
    url: str
    expected_status: int
    timeout_seconds: float
    transport: HTTPProbeTransport = field(default_factory=UrllibHTTPProbeTransport)

    def __post_init__(self) -> None:
        _validate_url(self.url)
        _validate_http_status(self.expected_status)
        _validate_timeout(self.timeout_seconds)

    def probe(self, machine: MachineEndpoint) -> MachineAction:
        headers = {
            "Accept": "*/*",
            "User-Agent": "machine-presence-sdk",
        }
        try:
            status_code = self.transport.get(
                self.url,
                headers=headers,
                timeout_seconds=float(self.timeout_seconds),
            )
        except TimeoutError as exc:
            return _failed_probe(
                machine,
                kind="http",
                target=self.url,
                error_type="timeout",
                state=MachineState.DEGRADED,
                summary=f"{machine.name} HTTP probe timed out for {self.url}.",
                error=str(exc),
                details=self._details(reachable=False),
            )
        except ConnectionRefusedError as exc:
            return _failed_probe(
                machine,
                kind="http",
                target=self.url,
                error_type="connection_refused",
                state=MachineState.OFFLINE,
                summary=f"{machine.name} HTTP probe was refused for {self.url}.",
                error=str(exc),
                details=self._details(reachable=False),
            )
        except URLError as exc:
            return _failed_probe(
                machine,
                kind="http",
                target=self.url,
                error_type=_url_error_type(exc),
                state=_url_error_state(exc),
                summary=f"{machine.name} HTTP probe failed for {self.url}.",
                error=str(exc.reason),
                details=self._details(reachable=False),
            )
        except OSError as exc:
            return _failed_probe(
                machine,
                kind="http",
                target=self.url,
                error_type="network_error",
                state=MachineState.DEGRADED,
                summary=f"{machine.name} HTTP probe failed for {self.url}.",
                error=str(exc),
                details=self._details(reachable=False),
            )

        result = {
            **self._details(reachable=True),
            "http_status": status_code,
            "expected_status": self.expected_status,
        }
        if status_code != self.expected_status:
            return MachineAction(machine_id=machine.id, action_type=ActionType.PROBE).with_result(
                ResultStatus.FAILED,
                result={
                    **result,
                    "state": MachineState.DEGRADED.value,
                    "error_type": "unexpected_status",
                },
                summary=(
                    f"{machine.name} HTTP probe returned HTTP {status_code}; "
                    f"expected {self.expected_status}."
                ),
            )

        return MachineAction(machine_id=machine.id, action_type=ActionType.PROBE).with_result(
            ResultStatus.SUCCESS,
            result={**result, "state": MachineState.REMOTE_ACCESS_READY.value},
            summary=f"{machine.name} HTTP probe reached {self.url}.",
        )

    def _details(self, *, reachable: bool) -> dict[str, object]:
        return {
            "kind": "http",
            "url": self.url,
            "timeout_seconds": float(self.timeout_seconds),
            "reachable": reachable,
        }


def _failed_probe(
    machine: MachineEndpoint,
    *,
    kind: str,
    target: str,
    error_type: str,
    state: MachineState,
    summary: str,
    error: str,
    details: dict[str, object],
) -> MachineAction:
    result: dict[str, object] = {
        **details,
        "state": state.value,
        "error_type": error_type,
    }
    if error:
        result["error"] = error
    return MachineAction(machine_id=machine.id, action_type=ActionType.PROBE).with_result(
        ResultStatus.FAILED,
        result=result,
        summary=summary or f"{machine.name} {kind} probe failed for {target}.",
    )


def _url_error_type(error: URLError) -> str:
    if isinstance(error.reason, ConnectionRefusedError):
        return "connection_refused"
    if isinstance(error.reason, TimeoutError):
        return "timeout"
    return "network_error"


def _url_error_state(error: URLError) -> MachineState:
    if isinstance(error.reason, ConnectionRefusedError):
        return MachineState.OFFLINE
    return MachineState.DEGRADED


def _validate_host(host: str) -> None:
    if not isinstance(host, str) or not host.strip():
        raise ValueError("host must be a non-empty string")


def _validate_port(port: int) -> None:
    if not isinstance(port, int) or isinstance(port, bool):
        raise ValueError("port must be an integer")
    if not 1 <= port <= 65535:
        raise ValueError("port must be between 1 and 65535")


def _validate_timeout(timeout_seconds: float) -> None:
    if not isinstance(timeout_seconds, int | float) or isinstance(timeout_seconds, bool):
        raise ValueError("timeout_seconds must be a number")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")


def _validate_url(url: str) -> None:
    if not isinstance(url, str) or not url.strip():
        raise ValueError("url must be a non-empty string")
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("url must be an http or https URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("url must not contain credentials")


def _validate_http_status(status: int) -> None:
    if not isinstance(status, int) or isinstance(status, bool):
        raise ValueError("expected_status must be an integer")
    if not 100 <= status <= 599:
        raise ValueError("expected_status must be between 100 and 599")
