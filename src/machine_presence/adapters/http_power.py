from __future__ import annotations

import json
import os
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

DEFAULT_HTTP_POWER_TIMEOUT_SECONDS = 5.0


class HttpPowerTransport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> HttpPowerResponse: ...


@dataclass(frozen=True, slots=True)
class HttpPowerResponse:
    status_code: int
    body: bytes = b""


@dataclass(frozen=True, slots=True)
class UrllibHttpPowerTransport:
    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> HttpPowerResponse:
        request = Request(url, headers=dict(headers), method=method)
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                return HttpPowerResponse(
                    status_code=response.status,
                    body=response.read(65536),
                )
        except HTTPError as exc:
            return HttpPowerResponse(status_code=exc.code, body=exc.read(65536))


@dataclass(frozen=True, slots=True)
class HttpPowerRoutes:
    power_on: str
    power_off: str
    reboot: str
    status: str

    def route_for(self, action_type: ActionType) -> str:
        if action_type is ActionType.POWER_ON:
            return self.power_on
        if action_type is ActionType.POWER_OFF:
            return self.power_off
        if action_type is ActionType.REBOOT:
            return self.reboot
        if action_type is ActionType.STATUS:
            return self.status
        raise ValueError(f"Unsupported HTTP power action: {action_type.value}")


@dataclass(frozen=True, slots=True)
class HttpPowerController:
    base_url: str
    routes: HttpPowerRoutes
    token_env: str | None = None
    timeout_seconds: float = DEFAULT_HTTP_POWER_TIMEOUT_SECONDS
    transport: HttpPowerTransport = field(default_factory=UrllibHttpPowerTransport)
    env: Mapping[str, str] = field(default_factory=lambda: os.environ)

    def __post_init__(self) -> None:
        _validate_base_url(self.base_url)
        if self.token_env is not None and (
            not isinstance(self.token_env, str) or not self.token_env.strip()
        ):
            raise ValueError("token_env must be a non-empty string")
        if not isinstance(self.timeout_seconds, int | float) or isinstance(
            self.timeout_seconds,
            bool,
        ):
            raise ValueError("timeout_seconds must be a number")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")

    def status(self, machine: MachineEndpoint) -> MachineAction:
        return self._request(machine, ActionType.STATUS, method="GET")

    def power_on(self, machine: MachineEndpoint) -> MachineAction:
        return self._request(machine, ActionType.POWER_ON, method="POST")

    def power_off(self, machine: MachineEndpoint, *, confirmed: bool = False) -> MachineAction:
        if not confirmed:
            return _confirmation_required_action(machine, ActionType.POWER_OFF)
        return self._request(machine, ActionType.POWER_OFF, method="POST")

    def reboot(self, machine: MachineEndpoint, *, confirmed: bool = False) -> MachineAction:
        if not confirmed:
            return _confirmation_required_action(machine, ActionType.REBOOT)
        return self._request(machine, ActionType.REBOOT, method="POST")

    def _request(
        self,
        machine: MachineEndpoint,
        action_type: ActionType,
        *,
        method: str,
    ) -> MachineAction:
        token = self._read_token(machine, action_type)
        if isinstance(token, MachineAction):
            return token

        url = self._url_for(action_type)
        headers = {
            "Accept": "application/json",
            "User-Agent": "machine-presence-sdk",
        }
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"

        try:
            response = self.transport.request(
                method,
                url,
                headers=headers,
                timeout_seconds=float(self.timeout_seconds),
            )
        except TimeoutError as exc:
            return _failure_action(
                machine,
                action_type,
                error_type="timeout",
                summary=f"HTTP power {action_type.value} for {machine.name} timed out.",
                error=str(exc),
            )
        except URLError as exc:
            return _failure_action(
                machine,
                action_type,
                error_type="network_error",
                summary=f"HTTP power {action_type.value} for {machine.name} failed to connect.",
                error=str(exc),
            )
        except OSError as exc:
            return _failure_action(
                machine,
                action_type,
                error_type="network_error",
                summary=f"HTTP power {action_type.value} for {machine.name} failed to connect.",
                error=str(exc),
            )

        response_data = _safe_response_data(response.body)
        result = {
            "http_status": response.status_code,
            "operation": action_type.value,
            **response_data,
        }
        if action_type is ActionType.STATUS and response.status_code < 400:
            result.setdefault("reachable", True)

        if response.status_code >= 400:
            if action_type is ActionType.STATUS:
                result.setdefault("state", MachineState.DEGRADED.value)
            return MachineAction(machine_id=machine.id, action_type=action_type).with_result(
                ResultStatus.FAILED,
                result={**result, "error_type": "http_error"},
                summary=(
                    f"HTTP power {action_type.value} for {machine.name} returned "
                    f"HTTP {response.status_code}."
                ),
            )

        return MachineAction(machine_id=machine.id, action_type=action_type).with_result(
            ResultStatus.SUCCESS,
            result=result,
            summary=(
                f"HTTP power {action_type.value} for {machine.name} returned "
                f"HTTP {response.status_code}."
            ),
        )

    def _read_token(
        self,
        machine: MachineEndpoint,
        action_type: ActionType,
    ) -> str | MachineAction | None:
        if self.token_env is None:
            return None
        token = self.env.get(self.token_env)
        if token is None or not token.strip():
            return MachineAction(machine_id=machine.id, action_type=action_type).with_result(
                ResultStatus.FAILED,
                result={
                    "error_type": "missing_token",
                    "token_env": self.token_env,
                    "sent": False,
                },
                summary=(
                    f"HTTP power {action_type.value} for {machine.name} was not sent; "
                    f"environment variable {self.token_env} is not set."
                ),
            )
        return token

    def _url_for(self, action_type: ActionType) -> str:
        route = self.routes.route_for(action_type)
        return f"{self.base_url.rstrip('/')}/{route.lstrip('/')}"


def _validate_base_url(base_url: str) -> None:
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("base_url must be a non-empty string")
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("base_url must be an http or https URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("base_url must not contain credentials")


def _confirmation_required_action(
    machine: MachineEndpoint,
    action_type: ActionType,
) -> MachineAction:
    return MachineAction(machine_id=machine.id, action_type=action_type).with_result(
        ResultStatus.PENDING_CONFIRMATION,
        result={"sent": False},
        summary=f"HTTP power {action_type.value} for {machine.name} requires confirmation.",
    )


def _failure_action(
    machine: MachineEndpoint,
    action_type: ActionType,
    *,
    error_type: str,
    summary: str,
    error: str,
) -> MachineAction:
    result: dict[str, object] = {
        "error_type": error_type,
        "operation": action_type.value,
        "sent": False,
    }
    if action_type is ActionType.STATUS:
        result["state"] = MachineState.DEGRADED.value
    if error:
        result["error"] = error
    return MachineAction(machine_id=machine.id, action_type=action_type).with_result(
        ResultStatus.FAILED,
        result=result,
        summary=summary,
    )


def _safe_response_data(body: bytes) -> dict[str, object]:
    if not body:
        return {}
    try:
        decoded = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(decoded, dict):
        return {}
    safe: dict[str, object] = {}
    for key in ("state", "power_state", "reachable", "status", "ok"):
        if key not in decoded:
            continue
        value = decoded.get(key)
        if isinstance(value, str | int | float | bool) or value is None:
            safe[key] = value
    return safe
