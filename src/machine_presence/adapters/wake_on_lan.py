from __future__ import annotations

import socket
from dataclasses import dataclass, field
from string import hexdigits
from typing import Protocol

from machine_presence.core import ActionType, MachineAction, MachineEndpoint, ResultStatus


class WakeOnLanSender(Protocol):
    def send(self, packet: bytes, *, broadcast: str, port: int) -> None: ...


@dataclass(frozen=True, slots=True)
class UdpWakeOnLanSender:
    def send(self, packet: bytes, *, broadcast: str, port: int) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.sendto(packet, (broadcast, port))


@dataclass(frozen=True, slots=True)
class WakeOnLanPowerController:
    mac: str
    broadcast: str = "255.255.255.255"
    port: int = 9
    sender: WakeOnLanSender = field(default_factory=UdpWakeOnLanSender)
    _packet: bytes = field(init=False, repr=False)
    _normalized_mac: str = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.broadcast, str) or not self.broadcast.strip():
            raise ValueError("broadcast must be a non-empty string")
        if not isinstance(self.port, int) or isinstance(self.port, bool):
            raise ValueError("port must be an integer")
        if not 1 <= self.port <= 65535:
            raise ValueError("port must be between 1 and 65535")

        mac_bytes = parse_mac_address(self.mac)
        object.__setattr__(self, "_packet", _magic_packet_from_bytes(mac_bytes))
        object.__setattr__(self, "_normalized_mac", format_mac_address(mac_bytes))

    def status(self, machine: MachineEndpoint) -> MachineAction:
        return _action(
            machine,
            ActionType.STATUS,
            ResultStatus.UNSUPPORTED,
            result={"reason": "wake_on_lan_status_unavailable"},
            summary=f"{machine.name} Wake-on-LAN adapter cannot report power status.",
        )

    def power_on(self, machine: MachineEndpoint) -> MachineAction:
        try:
            self.sender.send(self._packet, broadcast=self.broadcast, port=self.port)
        except OSError as exc:
            return _action(
                machine,
                ActionType.POWER_ON,
                ResultStatus.FAILED,
                result={
                    "mac": self._normalized_mac,
                    "broadcast": self.broadcast,
                    "port": self.port,
                    "sent": False,
                    "error": str(exc),
                },
                summary=f"Wake-on-LAN magic packet for {machine.name} failed: {exc}",
            )

        return _action(
            machine,
            ActionType.POWER_ON,
            ResultStatus.SUCCESS,
            result={
                "mac": self._normalized_mac,
                "broadcast": self.broadcast,
                "port": self.port,
                "sent": True,
            },
            summary=(
                f"Wake-on-LAN magic packet sent for {machine.name} "
                f"to {self.broadcast}:{self.port}."
            ),
        )

    def power_off(self, machine: MachineEndpoint, *, confirmed: bool = False) -> MachineAction:
        return _unsupported_power_action(machine, ActionType.POWER_OFF, "power_off")

    def reboot(self, machine: MachineEndpoint, *, confirmed: bool = False) -> MachineAction:
        return _unsupported_power_action(machine, ActionType.REBOOT, "reboot")


def build_magic_packet(mac: str) -> bytes:
    return _magic_packet_from_bytes(parse_mac_address(mac))


def parse_mac_address(mac: str) -> bytes:
    if not isinstance(mac, str) or not mac.strip():
        raise ValueError("mac must be a non-empty string")

    cleaned = mac.replace(":", "").replace("-", "").replace(".", "").strip()
    if len(cleaned) != 12 or any(char not in hexdigits for char in cleaned):
        raise ValueError("mac must contain 12 hexadecimal digits")
    return bytes.fromhex(cleaned)


def format_mac_address(mac_bytes: bytes) -> str:
    if len(mac_bytes) != 6:
        raise ValueError("mac_bytes must contain 6 bytes")
    return ":".join(f"{byte:02X}" for byte in mac_bytes)


def _magic_packet_from_bytes(mac_bytes: bytes) -> bytes:
    if len(mac_bytes) != 6:
        raise ValueError("mac must contain 6 bytes")
    return b"\xff" * 6 + mac_bytes * 16


def _unsupported_power_action(
    machine: MachineEndpoint,
    action_type: ActionType,
    operation: str,
) -> MachineAction:
    return _action(
        machine,
        action_type,
        ResultStatus.UNSUPPORTED,
        result={"reason": f"wake_on_lan_{operation}_unsupported"},
        summary=f"{machine.name} Wake-on-LAN adapter does not support {operation}.",
    )


def _action(
    machine: MachineEndpoint,
    action_type: ActionType,
    status: ResultStatus,
    *,
    result: dict[str, object],
    summary: str,
) -> MachineAction:
    return MachineAction(machine_id=machine.id, action_type=action_type).with_result(
        status,
        result=result,
        summary=summary,
    )
