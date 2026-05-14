from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from machine_presence.core import ActionType, MachineAction, MachineEndpoint, ResultStatus


@dataclass(frozen=True, slots=True)
class TailscaleCommandResult:
    returncode: int
    stdout: str
    stderr: str


TailscaleCommandRunner = Callable[[list[str]], TailscaleCommandResult]


def _run_tailscale_command(command: list[str]) -> TailscaleCommandResult:
    completed = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
    )
    return TailscaleCommandResult(
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


@dataclass(frozen=True, slots=True)
class TailscaleStatusAdapter:
    tailscale_name: str
    runner: TailscaleCommandRunner = _run_tailscale_command

    def status(self, machine: MachineEndpoint) -> MachineAction:
        action = MachineAction(machine_id=machine.id, action_type=ActionType.TAILSCALE_STATUS)

        try:
            command_result = self.runner(["tailscale", "status", "--json"])
        except FileNotFoundError:
            return action.with_result(
                ResultStatus.UNSUPPORTED,
                result={
                    "tailscale_available": False,
                    "state": "tailscale_not_installed",
                    "machine_found": False,
                    "tailscale_name": self.tailscale_name,
                },
                summary="Tailscale CLI is not installed or is not available on PATH.",
            )

        if command_result.returncode != 0:
            return action.with_result(
                ResultStatus.FAILED,
                result={
                    "tailscale_available": True,
                    "state": "tailscale_status_failed",
                    "machine_found": False,
                    "tailscale_name": self.tailscale_name,
                    "returncode": command_result.returncode,
                    "stderr": command_result.stderr.strip(),
                },
                summary="Tailscale CLI returned an error while reading status.",
            )

        try:
            status_json = json.loads(command_result.stdout)
        except json.JSONDecodeError as exc:
            return action.with_result(
                ResultStatus.FAILED,
                result={
                    "tailscale_available": True,
                    "state": "tailscale_status_invalid_json",
                    "machine_found": False,
                    "tailscale_name": self.tailscale_name,
                    "error": str(exc),
                },
                summary="Tailscale CLI returned invalid JSON.",
            )

        if not isinstance(status_json, dict):
            return action.with_result(
                ResultStatus.FAILED,
                result={
                    "tailscale_available": True,
                    "state": "tailscale_status_invalid_json",
                    "machine_found": False,
                    "tailscale_name": self.tailscale_name,
                },
                summary="Tailscale CLI returned JSON with an unexpected shape.",
            )

        matched = _find_node(status_json, self.tailscale_name)
        if matched is None:
            return action.with_result(
                ResultStatus.SUCCESS,
                result={
                    "tailscale_available": True,
                    "state": "machine_not_found",
                    "machine_found": False,
                    "tailscale_name": self.tailscale_name,
                    "backend_state": _optional_text(status_json.get("BackendState")),
                },
                summary=f"Tailscale is available, but '{self.tailscale_name}' was not found.",
            )

        node, matched_name = matched
        online = _optional_bool(node.get("Online"))
        tailscale_ips = _string_list(node.get("TailscaleIPs"))
        dns_name = _optional_text(node.get("DNSName"))
        if dns_name is not None:
            dns_name = dns_name.rstrip(".")

        state = "machine_found" if online is None else ("online" if online else "offline")
        result = {
            "tailscale_available": True,
            "state": state,
            "machine_found": True,
            "tailscale_name": self.tailscale_name,
            "matched_name": matched_name,
            "backend_state": _optional_text(status_json.get("BackendState")),
            "online": online,
            "tailscale_ip": tailscale_ips[0] if tailscale_ips else None,
            "tailscale_ips": tailscale_ips,
            "dns_name": dns_name,
        }
        summary = f"Tailscale machine '{self.tailscale_name}' was found"
        if online is not None:
            summary += f" and is {state}"
        summary += "."
        return action.with_result(ResultStatus.SUCCESS, result=result, summary=summary)


def _find_node(
    status_json: dict[str, Any],
    tailscale_name: str,
) -> tuple[dict[str, Any], str] | None:
    target = _normalize_name(tailscale_name)
    for node in _iter_nodes(status_json):
        for candidate in _node_name_candidates(node):
            if _normalize_name(candidate) == target:
                return node, candidate
            first_label = candidate.rstrip(".").split(".", maxsplit=1)[0]
            if _normalize_name(first_label) == target:
                return node, candidate
    return None


def _iter_nodes(status_json: dict[str, Any]) -> Iterator[dict[str, Any]]:
    self_node = status_json.get("Self")
    if isinstance(self_node, dict):
        yield self_node

    peers = status_json.get("Peer")
    if isinstance(peers, dict):
        for peer in peers.values():
            if isinstance(peer, dict):
                yield peer


def _node_name_candidates(node: dict[str, Any]) -> Iterator[str]:
    for key in ("HostName", "DNSName", "Name", "ComputedName", "DisplayName"):
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            yield value


def _normalize_name(value: str) -> str:
    return value.strip().lower().rstrip(".")


def _optional_text(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value
    return None


def _optional_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    return None


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()]
