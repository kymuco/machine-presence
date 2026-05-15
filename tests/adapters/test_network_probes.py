from __future__ import annotations

from collections.abc import Mapping
from urllib.error import URLError

import pytest

from machine_presence.adapters import AdapterRegistry, HTTPProbe, TCPProbe
from machine_presence.config import load_adapter_registry
from machine_presence.core import ActionType, Capabilities, MachineEndpoint, ResultStatus


class FakeTCPConnector:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[str, int, float]] = []

    def connect(self, host: str, port: int, *, timeout_seconds: float) -> None:
        self.calls.append((host, port, timeout_seconds))
        if self.error is not None:
            raise self.error


class FakeHTTPProbeTransport:
    def __init__(self, status_code: int = 200, error: Exception | None = None) -> None:
        self.status_code = status_code
        self.error = error
        self.calls: list[dict[str, object]] = []

    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> int:
        self.calls.append(
            {
                "url": url,
                "headers": dict(headers),
                "timeout_seconds": timeout_seconds,
            }
        )
        if self.error is not None:
            raise self.error
        return self.status_code


def test_tcp_probe_success_reports_remote_access_ready() -> None:
    connector = FakeTCPConnector()
    probe = TCPProbe(
        host="home-pc.tailnet-name.ts.net",
        port=8765,
        timeout_seconds=2.0,
        connector=connector,
    )

    action = probe.probe(_machine())

    assert action.action_type is ActionType.PROBE
    assert action.status is ResultStatus.SUCCESS
    assert action.result == {
        "kind": "tcp",
        "host": "home-pc.tailnet-name.ts.net",
        "port": 8765,
        "timeout_seconds": 2.0,
        "reachable": True,
        "state": "remote_access_ready",
    }
    assert connector.calls == [("home-pc.tailnet-name.ts.net", 8765, 2.0)]


def test_tcp_probe_connection_refused_reports_offline() -> None:
    probe = TCPProbe(
        host="127.0.0.1",
        port=8765,
        timeout_seconds=1.0,
        connector=FakeTCPConnector(ConnectionRefusedError("refused")),
    )

    action = probe.probe(_machine())

    assert action.status is ResultStatus.FAILED
    assert action.result["reachable"] is False
    assert action.result["state"] == "offline"
    assert action.result["error_type"] == "connection_refused"


def test_tcp_probe_timeout_reports_degraded() -> None:
    probe = TCPProbe(
        host="127.0.0.1",
        port=8765,
        timeout_seconds=1.0,
        connector=FakeTCPConnector(TimeoutError("timed out")),
    )

    action = probe.probe(_machine())

    assert action.status is ResultStatus.FAILED
    assert action.result["reachable"] is False
    assert action.result["state"] == "degraded"
    assert action.result["error_type"] == "timeout"


def test_http_probe_success_reports_remote_access_ready() -> None:
    transport = FakeHTTPProbeTransport(status_code=204)
    probe = HTTPProbe(
        url="http://127.0.0.1:8765/api/health",
        expected_status=204,
        timeout_seconds=2.0,
        transport=transport,
    )

    action = probe.probe(_machine())

    assert action.status is ResultStatus.SUCCESS
    assert action.result == {
        "kind": "http",
        "url": "http://127.0.0.1:8765/api/health",
        "timeout_seconds": 2.0,
        "reachable": True,
        "http_status": 204,
        "expected_status": 204,
        "state": "remote_access_ready",
    }
    assert transport.calls == [
        {
            "url": "http://127.0.0.1:8765/api/health",
            "headers": {
                "Accept": "*/*",
                "User-Agent": "machine-presence-sdk",
            },
            "timeout_seconds": 2.0,
        }
    ]


def test_http_probe_unexpected_status_reports_degraded() -> None:
    probe = HTTPProbe(
        url="http://127.0.0.1:8765/api/health",
        expected_status=200,
        timeout_seconds=2.0,
        transport=FakeHTTPProbeTransport(status_code=500),
    )

    action = probe.probe(_machine())

    assert action.status is ResultStatus.FAILED
    assert action.result["reachable"] is True
    assert action.result["state"] == "degraded"
    assert action.result["error_type"] == "unexpected_status"
    assert action.result["http_status"] == 500


def test_http_probe_connection_refused_reports_offline() -> None:
    probe = HTTPProbe(
        url="http://127.0.0.1:8765/api/health",
        expected_status=200,
        timeout_seconds=2.0,
        transport=FakeHTTPProbeTransport(error=ConnectionRefusedError("refused")),
    )

    action = probe.probe(_machine())

    assert action.status is ResultStatus.FAILED
    assert action.result["reachable"] is False
    assert action.result["state"] == "offline"
    assert action.result["error_type"] == "connection_refused"


def test_http_probe_url_error_timeout_reports_degraded() -> None:
    probe = HTTPProbe(
        url="http://127.0.0.1:8765/api/health",
        expected_status=200,
        timeout_seconds=2.0,
        transport=FakeHTTPProbeTransport(error=URLError(TimeoutError("timed out"))),
    )

    action = probe.probe(_machine())

    assert action.status is ResultStatus.FAILED
    assert action.result["reachable"] is False
    assert action.result["state"] == "degraded"
    assert action.result["error_type"] == "timeout"


def test_adapter_registry_builds_network_health_probes() -> None:
    registry = AdapterRegistry.from_config(
        {
            "tcp_service": {
                "health": {
                    "kind": "tcp",
                    "host": "home-pc.tailnet-name.ts.net",
                    "port": 8765,
                    "timeout_seconds": 2,
                }
            },
            "http_service": {
                "health": {
                    "kind": "http",
                    "url": "http://127.0.0.1:8765/api/health",
                    "expected_status": 200,
                    "timeout_seconds": 2,
                }
            },
        }
    )

    tcp_bundle = registry.for_machine("tcp_service")
    http_bundle = registry.for_machine("http_service")

    assert isinstance(tcp_bundle.health, TCPProbe)
    assert tcp_bundle.health_kind == "tcp"
    assert isinstance(http_bundle.health, HTTPProbe)
    assert http_bundle.health_kind == "http"


def test_network_probe_example_config_loads_adapters() -> None:
    registry = load_adapter_registry("examples/network_probes.toml")

    assert isinstance(registry.for_machine("tcp_service").health, TCPProbe)
    assert isinstance(registry.for_machine("http_service").health, HTTPProbe)


def test_network_probe_requires_timeout() -> None:
    with pytest.raises(ValueError, match="timeout_seconds must be a number"):
        AdapterRegistry.from_config(
            {
                "tcp_service": {
                    "health": {
                        "kind": "tcp",
                        "host": "127.0.0.1",
                        "port": 8765,
                    }
                }
            }
        )


def test_http_probe_rejects_credentials_in_url() -> None:
    with pytest.raises(ValueError, match="must not contain credentials"):
        HTTPProbe(
            url="http://user:password@127.0.0.1:8765/api/health",
            expected_status=200,
            timeout_seconds=2.0,
        )


def _machine() -> MachineEndpoint:
    return MachineEndpoint(
        id="home_pc",
        name="Home PC",
        capabilities=Capabilities(health_probe=True),
    )
