from __future__ import annotations

from collections.abc import Mapping

import pytest

from machine_presence.adapters import (
    AdapterRegistry,
    HttpPowerController,
    HttpPowerResponse,
    HttpPowerRoutes,
)
from machine_presence.config import load_adapter_registry
from machine_presence.core import ActionType, Capabilities, MachineEndpoint, ResultStatus


class FakeHttpPowerTransport:
    def __init__(
        self,
        response: HttpPowerResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        self.response = response or HttpPowerResponse(status_code=200, body=b'{"state":"booting"}')
        self.error = error
        self.calls: list[dict[str, object]] = []

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> HttpPowerResponse:
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "timeout_seconds": timeout_seconds,
            }
        )
        if self.error is not None:
            raise self.error
        return self.response


def test_http_power_adapter_sends_bearer_token_and_timeout() -> None:
    transport = FakeHttpPowerTransport()
    controller = _controller(transport=transport, env={"HOME_PC_POWER_TOKEN": "secret-token"})

    action = controller.power_on(_machine())

    assert action.action_type is ActionType.POWER_ON
    assert action.status is ResultStatus.SUCCESS
    assert action.result == {
        "http_status": 200,
        "operation": "power_on",
        "state": "booting",
    }
    assert transport.calls == [
        {
            "method": "POST",
            "url": "http://relay.local/api/power/on",
            "headers": {
                "Accept": "application/json",
                "Authorization": "Bearer secret-token",
                "User-Agent": "machine-presence-sdk",
            },
            "timeout_seconds": 2.5,
        }
    ]
    assert "secret-token" not in action.summary
    assert "secret-token" not in str(action.result)


def test_http_power_status_reads_safe_response_fields() -> None:
    transport = FakeHttpPowerTransport(
        response=HttpPowerResponse(
            status_code=200,
            body=b'{"state":"os_online","token":"secret-token","ok":true}',
        )
    )
    controller = _controller(transport=transport, env={"HOME_PC_POWER_TOKEN": "secret-token"})

    action = controller.status(_machine())

    assert action.status is ResultStatus.SUCCESS
    assert action.result == {
        "http_status": 200,
        "operation": "status",
        "state": "os_online",
        "ok": True,
        "reachable": True,
    }
    assert transport.calls[0]["method"] == "GET"
    assert transport.calls[0]["url"] == "http://relay.local/api/power/status"
    assert "secret-token" not in str(action.result)


def test_http_power_dangerous_actions_require_confirmation() -> None:
    transport = FakeHttpPowerTransport()
    controller = _controller(transport=transport, env={"HOME_PC_POWER_TOKEN": "secret-token"})

    pending = controller.power_off(_machine())
    confirmed = controller.power_off(_machine(), confirmed=True)

    assert pending.status is ResultStatus.PENDING_CONFIRMATION
    assert pending.requires_confirmation is True
    assert pending.result == {"sent": False}
    assert confirmed.status is ResultStatus.SUCCESS
    assert len(transport.calls) == 1
    assert transport.calls[0]["url"] == "http://relay.local/api/power/off"


def test_http_power_missing_token_fails_without_request() -> None:
    transport = FakeHttpPowerTransport()
    controller = _controller(transport=transport, env={})

    action = controller.power_on(_machine())

    assert action.status is ResultStatus.FAILED
    assert action.result == {
        "error_type": "missing_token",
        "token_env": "HOME_PC_POWER_TOKEN",
        "sent": False,
    }
    assert transport.calls == []


def test_http_power_500_returns_failed_action() -> None:
    transport = FakeHttpPowerTransport(
        response=HttpPowerResponse(status_code=500, body=b'{"token":"secret-token"}')
    )
    controller = _controller(transport=transport, env={"HOME_PC_POWER_TOKEN": "secret-token"})

    action = controller.power_on(_machine())

    assert action.status is ResultStatus.FAILED
    assert action.result == {
        "http_status": 500,
        "operation": "power_on",
        "error_type": "http_error",
    }
    assert "secret-token" not in str(action.result)


def test_http_power_timeout_returns_degraded_status() -> None:
    transport = FakeHttpPowerTransport(error=TimeoutError("request timed out"))
    controller = _controller(transport=transport, env={"HOME_PC_POWER_TOKEN": "secret-token"})

    action = controller.status(_machine())

    assert action.status is ResultStatus.FAILED
    assert action.result["error_type"] == "timeout"
    assert action.result["state"] == "degraded"
    assert action.result["sent"] is False


def test_http_power_connection_error_returns_failed_action() -> None:
    transport = FakeHttpPowerTransport(error=OSError("connection refused"))
    controller = _controller(transport=transport, env={"HOME_PC_POWER_TOKEN": "secret-token"})

    action = controller.power_on(_machine())

    assert action.status is ResultStatus.FAILED
    assert action.result["error_type"] == "network_error"
    assert action.result["sent"] is False


def test_adapter_registry_builds_http_power_adapter() -> None:
    registry = AdapterRegistry.from_config(
        {
            "home_pc": {
                "power": {
                    "kind": "http_power",
                    "base_url": "http://relay.local",
                    "token_env": "HOME_PC_POWER_TOKEN",
                    "timeout_seconds": 3,
                    "routes": {
                        "power_on": "/power/on",
                        "power_off": "/power/off",
                        "reboot": "/power/reboot",
                        "status": "/power/status",
                    },
                }
            }
        }
    )

    bundle = registry.for_machine("home_pc")

    assert isinstance(bundle.power, HttpPowerController)
    assert bundle.power_kind == "http_power"


def test_http_power_example_config_loads_adapter() -> None:
    bundle = load_adapter_registry("examples/http_power.toml").for_machine("http_power_pc")

    assert isinstance(bundle.power, HttpPowerController)
    assert bundle.power_kind == "http_power"


def test_http_power_rejects_credentials_in_base_url() -> None:
    with pytest.raises(ValueError, match="must not contain credentials"):
        _controller(
            base_url="http://user:password@relay.local",
            transport=FakeHttpPowerTransport(),
            env={},
        )


def _controller(
    *,
    transport: FakeHttpPowerTransport,
    env: dict[str, str],
    base_url: str = "http://relay.local/api",
) -> HttpPowerController:
    return HttpPowerController(
        base_url=base_url,
        routes=HttpPowerRoutes(
            power_on="/power/on",
            power_off="/power/off",
            reboot="/power/reboot",
            status="/power/status",
        ),
        token_env="HOME_PC_POWER_TOKEN",
        timeout_seconds=2.5,
        transport=transport,
        env=env,
    )


def _machine() -> MachineEndpoint:
    return MachineEndpoint(
        id="home_pc",
        name="Home PC",
        capabilities=Capabilities(power_control=True),
    )
