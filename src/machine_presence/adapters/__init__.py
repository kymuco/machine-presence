"""Adapter interfaces and mock implementations."""

from machine_presence.adapters.base import (
    HealthProbe,
    KVMController,
    PowerController,
    RemoteSessionProvider,
)
from machine_presence.adapters.local import LocalHealthProbe, LocalRemoteSessionProvider
from machine_presence.adapters.mock import (
    MockHealthProbe,
    MockKVMController,
    MockPowerController,
    MockRemoteSessionProvider,
)
from machine_presence.adapters.registry import AdapterBundle, AdapterConfigError, AdapterRegistry

__all__ = [
    "AdapterBundle",
    "AdapterConfigError",
    "AdapterRegistry",
    "HealthProbe",
    "KVMController",
    "LocalHealthProbe",
    "LocalRemoteSessionProvider",
    "MockHealthProbe",
    "MockKVMController",
    "MockPowerController",
    "MockRemoteSessionProvider",
    "PowerController",
    "RemoteSessionProvider",
]
