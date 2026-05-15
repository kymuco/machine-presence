"""Adapter interfaces and mock implementations."""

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
    HttpPowerResponse,
    HttpPowerRoutes,
    HttpPowerTransport,
    UrllibHttpPowerTransport,
)
from machine_presence.adapters.local import LocalHealthProbe, LocalRemoteSessionProvider
from machine_presence.adapters.mock import (
    MockHealthProbe,
    MockKVMController,
    MockPowerController,
    MockRemoteSessionProvider,
)
from machine_presence.adapters.network import (
    HTTPProbe,
    HTTPProbeTransport,
    SocketTCPConnector,
    TCPConnector,
    TCPProbe,
    UrllibHTTPProbeTransport,
)
from machine_presence.adapters.registry import AdapterBundle, AdapterConfigError, AdapterRegistry
from machine_presence.adapters.tailscale import (
    TailscaleCommandResult,
    TailscaleCommandRunner,
    TailscaleStatusAdapter,
)
from machine_presence.adapters.wake_on_lan import (
    UdpWakeOnLanSender,
    WakeOnLanPowerController,
    WakeOnLanSender,
    build_magic_packet,
    format_mac_address,
    parse_mac_address,
)

__all__ = [
    "AdapterBundle",
    "AdapterConfigError",
    "AdapterRegistry",
    "DEFAULT_HTTP_POWER_TIMEOUT_SECONDS",
    "HealthProbe",
    "HttpPowerController",
    "HttpPowerResponse",
    "HttpPowerRoutes",
    "HttpPowerTransport",
    "HTTPProbe",
    "HTTPProbeTransport",
    "KVMController",
    "LocalHealthProbe",
    "LocalRemoteSessionProvider",
    "MockHealthProbe",
    "MockKVMController",
    "MockPowerController",
    "MockRemoteSessionProvider",
    "PowerController",
    "RemoteSessionProvider",
    "SocketTCPConnector",
    "TailscaleCommandResult",
    "TailscaleCommandRunner",
    "TailscaleStatusAdapter",
    "TailscaleStatusProvider",
    "TCPConnector",
    "TCPProbe",
    "UrllibHTTPProbeTransport",
    "UrllibHttpPowerTransport",
    "UdpWakeOnLanSender",
    "WakeOnLanPowerController",
    "WakeOnLanSender",
    "build_magic_packet",
    "format_mac_address",
    "parse_mac_address",
]
