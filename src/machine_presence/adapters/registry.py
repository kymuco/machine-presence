from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from machine_presence.adapters.base import (
    HealthProbe,
    KVMController,
    PowerController,
    RemoteSessionProvider,
    TailscaleStatusProvider,
)
from machine_presence.adapters.http_power import (
    DEFAULT_HTTP_POWER_TIMEOUT_SECONDS,
    HttpPowerController,
    HttpPowerRoutes,
)
from machine_presence.adapters.local import LocalHealthProbe, LocalRemoteSessionProvider
from machine_presence.adapters.mock import (
    MockHealthProbe,
    MockKVMController,
    MockPowerController,
    MockRemoteSessionProvider,
)
from machine_presence.adapters.network import HTTPProbe, TCPProbe
from machine_presence.adapters.tailscale import TailscaleStatusAdapter
from machine_presence.adapters.wake_on_lan import WakeOnLanPowerController


class AdapterConfigError(ValueError):
    """Raised when adapter configuration cannot be converted into adapters."""


@dataclass(frozen=True, slots=True)
class AdapterBundle:
    power: PowerController | None = None
    health: HealthProbe | None = None
    remote: RemoteSessionProvider | None = None
    kvm: KVMController | None = None
    tailscale: TailscaleStatusProvider | None = None
    power_kind: str | None = None
    health_kind: str | None = None
    remote_kind: str | None = None
    kvm_kind: str | None = None
    tailscale_kind: str | None = None


class AdapterRegistry:
    def __init__(self, adapters_by_machine_id: dict[str, AdapterBundle]) -> None:
        self._adapters_by_machine_id = dict(adapters_by_machine_id)

    @classmethod
    def from_config(cls, machine_adapter_configs: dict[str, dict[str, Any]]) -> AdapterRegistry:
        return cls(
            {
                machine_id: _build_bundle(machine_id, adapter_config)
                for machine_id, adapter_config in machine_adapter_configs.items()
            }
        )

    def for_machine(self, machine_id: str) -> AdapterBundle:
        try:
            return self._adapters_by_machine_id[machine_id]
        except KeyError as exc:
            raise AdapterConfigError(f"No adapters configured for machine '{machine_id}'") from exc


def _build_bundle(machine_id: str, config: dict[str, Any]) -> AdapterBundle:
    if not isinstance(config, dict):
        raise AdapterConfigError(f"Machine '{machine_id}': adapters must be a TOML table")

    return AdapterBundle(
        power=_build_power(machine_id, config.get("power")),
        health=_build_health(machine_id, config.get("health")),
        remote=_build_remote(machine_id, config.get("remote")),
        kvm=_build_kvm(machine_id, config.get("kvm")),
        tailscale=_build_tailscale(machine_id, config.get("tailscale")),
        power_kind=_adapter_kind(config.get("power")),
        health_kind=_adapter_kind(config.get("health")),
        remote_kind=_adapter_kind(config.get("remote")),
        kvm_kind=_adapter_kind(config.get("kvm")),
        tailscale_kind=_adapter_kind(config.get("tailscale")),
    )


def _build_power(machine_id: str, config: Any) -> PowerController | None:
    if config is None:
        return None
    kind = _require_supported_kind(
        machine_id,
        "power",
        config,
        supported={"http_power", "mock", "wake_on_lan"},
    )
    if kind == "http_power":
        return _build_http_power(machine_id, config)
    if kind == "wake_on_lan":
        mac = config.get("mac")
        if not isinstance(mac, str) or not mac.strip():
            raise AdapterConfigError(
                f"Machine '{machine_id}': power.mac must be a non-empty string"
            )
        broadcast = config.get("broadcast", "255.255.255.255")
        if not isinstance(broadcast, str) or not broadcast.strip():
            raise AdapterConfigError(
                f"Machine '{machine_id}': power.broadcast must be a non-empty string"
            )
        port = config.get("port", 9)
        if not isinstance(port, int) or isinstance(port, bool):
            raise AdapterConfigError(f"Machine '{machine_id}': power.port must be an integer")
        try:
            return WakeOnLanPowerController(mac=mac, broadcast=broadcast, port=port)
        except ValueError as exc:
            raise AdapterConfigError(f"Machine '{machine_id}': {exc}") from exc

    return MockPowerController(initial_state=config.get("initial_state", "power_off"))


def _build_http_power(machine_id: str, config: dict[str, Any]) -> HttpPowerController:
    base_url = config.get("base_url")
    if not isinstance(base_url, str) or not base_url.strip():
        raise AdapterConfigError(f"Machine '{machine_id}': power.base_url must be a URL")

    token_env = config.get("token_env")
    if token_env is not None and (not isinstance(token_env, str) or not token_env.strip()):
        raise AdapterConfigError(
            f"Machine '{machine_id}': power.token_env must be a non-empty string"
        )

    timeout_seconds = config.get("timeout_seconds", DEFAULT_HTTP_POWER_TIMEOUT_SECONDS)
    if not isinstance(timeout_seconds, int | float) or isinstance(timeout_seconds, bool):
        raise AdapterConfigError(
            f"Machine '{machine_id}': power.timeout_seconds must be a number"
        )

    routes_config = config.get("routes")
    if not isinstance(routes_config, dict):
        raise AdapterConfigError(f"Machine '{machine_id}': power.routes must be a TOML table")
    routes = _build_http_power_routes(machine_id, routes_config)
    try:
        return HttpPowerController(
            base_url=base_url,
            token_env=token_env,
            timeout_seconds=float(timeout_seconds),
            routes=routes,
        )
    except ValueError as exc:
        raise AdapterConfigError(f"Machine '{machine_id}': {exc}") from exc


def _build_http_power_routes(machine_id: str, routes_config: dict[str, Any]) -> HttpPowerRoutes:
    routes: dict[str, str] = {}
    for route_name in ("power_on", "power_off", "reboot", "status"):
        route = routes_config.get(route_name)
        if not isinstance(route, str) or not route.strip():
            raise AdapterConfigError(
                f"Machine '{machine_id}': power.routes.{route_name} must be a non-empty string"
            )
        routes[route_name] = route
    return HttpPowerRoutes(**routes)


def _build_health(machine_id: str, config: Any) -> HealthProbe | None:
    if config is None:
        return None
    kind = _require_supported_kind(
        machine_id,
        "health",
        config,
        supported={"http", "local", "mock", "tcp"},
    )
    if kind == "local":
        return LocalHealthProbe()
    if kind == "tcp":
        return _build_tcp_probe(machine_id, config)
    if kind == "http":
        return _build_http_probe(machine_id, config)

    reachable = config.get("reachable", True)
    if not isinstance(reachable, bool):
        raise AdapterConfigError(f"Machine '{machine_id}': health.reachable must be a boolean")
    return MockHealthProbe(reachable=reachable)


def _build_tcp_probe(machine_id: str, config: dict[str, Any]) -> TCPProbe:
    host = config.get("host")
    if not isinstance(host, str) or not host.strip():
        raise AdapterConfigError(f"Machine '{machine_id}': health.host must be a non-empty string")
    port = config.get("port")
    if not isinstance(port, int) or isinstance(port, bool):
        raise AdapterConfigError(f"Machine '{machine_id}': health.port must be an integer")
    timeout_seconds = _require_timeout_seconds(machine_id, "health", config)
    try:
        return TCPProbe(host=host, port=port, timeout_seconds=timeout_seconds)
    except ValueError as exc:
        raise AdapterConfigError(f"Machine '{machine_id}': {exc}") from exc


def _build_http_probe(machine_id: str, config: dict[str, Any]) -> HTTPProbe:
    url = config.get("url")
    if not isinstance(url, str) or not url.strip():
        raise AdapterConfigError(f"Machine '{machine_id}': health.url must be a non-empty string")
    expected_status = config.get("expected_status", 200)
    if not isinstance(expected_status, int) or isinstance(expected_status, bool):
        raise AdapterConfigError(
            f"Machine '{machine_id}': health.expected_status must be an integer"
        )
    timeout_seconds = _require_timeout_seconds(machine_id, "health", config)
    try:
        return HTTPProbe(
            url=url,
            expected_status=expected_status,
            timeout_seconds=timeout_seconds,
        )
    except ValueError as exc:
        raise AdapterConfigError(f"Machine '{machine_id}': {exc}") from exc


def _require_timeout_seconds(
    machine_id: str,
    section: str,
    config: dict[str, Any],
) -> float:
    timeout_seconds = config.get("timeout_seconds")
    if not isinstance(timeout_seconds, int | float) or isinstance(timeout_seconds, bool):
        raise AdapterConfigError(
            f"Machine '{machine_id}': {section}.timeout_seconds must be a number"
        )
    return float(timeout_seconds)


def _build_remote(machine_id: str, config: Any) -> RemoteSessionProvider | None:
    if config is None:
        return None
    kind = _require_supported_kind(
        machine_id,
        "remote",
        config,
        supported={"mock", "local_configured"},
    )
    url = config.get("url")
    if not isinstance(url, str) or not url.strip():
        raise AdapterConfigError(f"Machine '{machine_id}': remote.url must be a non-empty string")
    if kind == "local_configured":
        return LocalRemoteSessionProvider(target=url)
    return MockRemoteSessionProvider(url=url)


def _build_kvm(machine_id: str, config: Any) -> KVMController | None:
    if config is None:
        return None
    _require_kind(machine_id, "kvm", config, expected="mock")
    screen_text = config.get("screen_text", "mock-screen")
    if not isinstance(screen_text, str) or not screen_text.strip():
        raise AdapterConfigError(f"Machine '{machine_id}': kvm.screen_text must be a string")
    return MockKVMController(screen_text=screen_text)


def _build_tailscale(machine_id: str, config: Any) -> TailscaleStatusProvider | None:
    if config is None:
        return None
    _require_kind(machine_id, "tailscale", config, expected="tailscale_status")
    tailscale_name = config.get("tailscale_name")
    if not isinstance(tailscale_name, str) or not tailscale_name.strip():
        raise AdapterConfigError(
            f"Machine '{machine_id}': tailscale.tailscale_name must be a non-empty string"
        )
    return TailscaleStatusAdapter(tailscale_name=tailscale_name)


def _require_kind(machine_id: str, section: str, config: Any, *, expected: str) -> None:
    if not isinstance(config, dict):
        raise AdapterConfigError(f"Machine '{machine_id}': {section} adapter must be a TOML table")

    kind = config.get("kind")
    if kind != expected:
        raise AdapterConfigError(
            f"Machine '{machine_id}': unsupported {section} adapter kind '{kind}'"
        )


def _require_supported_kind(
    machine_id: str,
    section: str,
    config: Any,
    *,
    supported: set[str],
) -> str:
    if not isinstance(config, dict):
        raise AdapterConfigError(f"Machine '{machine_id}': {section} adapter must be a TOML table")

    kind = config.get("kind")
    if kind not in supported:
        supported_list = ", ".join(sorted(supported))
        raise AdapterConfigError(
            f"Machine '{machine_id}': unsupported {section} adapter kind '{kind}'. "
            f"Supported kinds: {supported_list}"
        )
    return kind


def _adapter_kind(config: Any) -> str | None:
    if isinstance(config, dict):
        kind = config.get("kind")
        if isinstance(kind, str):
            return kind
    return None
