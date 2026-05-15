from __future__ import annotations

import ipaddress
import socket
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_TAILSCALE_TIMEOUT_SECONDS = 3.0


@dataclass(frozen=True, slots=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


CommandRunner = Callable[[list[str], float], CommandResult]


@dataclass(frozen=True, slots=True)
class NetworkInfo:
    hostname: str
    lan_ipv4: tuple[str, ...]
    tailscale_ipv4: tuple[str, ...]
    tailscale_available: bool
    tailscale_error: str | None = None

    @property
    def recommended_bind_host(self) -> str:
        if self.tailscale_ipv4:
            return self.tailscale_ipv4[0]
        if self.lan_ipv4:
            return self.lan_ipv4[0]
        return "127.0.0.1"

    def to_dict(self) -> dict[str, object]:
        return {
            "hostname": self.hostname,
            "lan_ipv4": list(self.lan_ipv4),
            "tailscale_ipv4": list(self.tailscale_ipv4),
            "tailscale_available": self.tailscale_available,
            "tailscale_error": self.tailscale_error,
            "recommended_bind_host": self.recommended_bind_host,
        }


@dataclass(frozen=True, slots=True)
class NetworkInspector:
    hostname_reader: Callable[[], str] = socket.gethostname
    host_ipv4_reader: Callable[[str], tuple[str, list[str], list[str]]] = socket.gethostbyname_ex
    default_ipv4_reader: Callable[[], str | None] = lambda: _default_route_ipv4()
    command_runner: CommandRunner = lambda command, timeout_seconds: _run_command(
        command,
        timeout_seconds,
    )

    def inspect(self) -> NetworkInfo:
        hostname = _safe_hostname(self.hostname_reader)
        lan_ips = _dedupe(
            [
                *_optional_ip(self.default_ipv4_reader()),
                *_host_ipv4_addresses(hostname, self.host_ipv4_reader),
            ]
        )
        tailscale_available, tailscale_ips, tailscale_error = _tailscale_ipv4(
            self.command_runner
        )
        return NetworkInfo(
            hostname=hostname,
            lan_ipv4=tuple(lan_ips),
            tailscale_ipv4=tuple(tailscale_ips),
            tailscale_available=tailscale_available,
            tailscale_error=tailscale_error,
        )


def collect_network_info(inspector: NetworkInspector | None = None) -> NetworkInfo:
    return (inspector or NetworkInspector()).inspect()


def _run_command(command: list[str], timeout_seconds: float) -> CommandResult:
    completed = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
    )
    return CommandResult(
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


def _safe_hostname(hostname_reader: Callable[[], str]) -> str:
    try:
        hostname = hostname_reader()
    except OSError:
        return "unknown"
    return hostname if isinstance(hostname, str) and hostname.strip() else "unknown"


def _host_ipv4_addresses(
    hostname: str,
    host_ipv4_reader: Callable[[str], tuple[str, list[str], list[str]]],
) -> list[str]:
    try:
        _, _, addresses = host_ipv4_reader(hostname)
    except OSError:
        return []
    return [address for address in addresses if _is_usable_ipv4(address)]


def _default_route_ipv4() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 80))
            address = sock.getsockname()[0]
    except OSError:
        return None
    return address if _is_usable_ipv4(address) else None


def _tailscale_ipv4(command_runner: CommandRunner) -> tuple[bool, list[str], str | None]:
    try:
        result = command_runner(
            ["tailscale", "ip", "-4"],
            DEFAULT_TAILSCALE_TIMEOUT_SECONDS,
        )
    except FileNotFoundError:
        return False, [], "Tailscale CLI is not installed or is not available on PATH."
    except subprocess.TimeoutExpired:
        return True, [], "Tailscale CLI timed out while reading local IPs."
    except OSError as exc:
        return False, [], str(exc)

    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "tailscale ip -4 failed"
        return True, [], message

    addresses = [
        line.strip()
        for line in result.stdout.splitlines()
        if _is_usable_ipv4(line.strip())
    ]
    return True, _dedupe(addresses), None if addresses else "Tailscale returned no IPv4 address."


def _optional_ip(value: str | None) -> list[str]:
    if value is None:
        return []
    return [value] if _is_usable_ipv4(value) else []


def _is_usable_ipv4(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return (
        address.version == 4
        and not address.is_loopback
        and not address.is_link_local
        and not address.is_unspecified
    )


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result
