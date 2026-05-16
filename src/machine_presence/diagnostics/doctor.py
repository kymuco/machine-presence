from __future__ import annotations

import socket
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from machine_presence.audit.sinks import DEFAULT_AUDIT_LOG_PATH
from machine_presence.config import (
    ConfigError,
    load_adapter_registry,
    load_audit_log_path,
    load_machine_registry,
)
from machine_presence.core import DomainValidationError, MachineEndpoint, RemoteSessionProfile
from machine_presence.diagnostics.network import NetworkInfo, collect_network_info
from machine_presence.runtime import (
    DEFAULT_HEARTBEAT_PATH,
    read_heartbeat_status,
)
from machine_presence.server.auth import (
    CONTROL_TOKEN_ENV,
    is_public_bind,
    is_wildcard_bind,
    resolve_control_token,
    validate_serve_security,
)
from machine_presence.server.tokens import DEFAULT_CONTROL_TOKEN_PATH

CHECK_OK = "ok"
CHECK_WARNING = "warning"
CHECK_FAILED = "failed"
MIN_RECOMMENDED_TOKEN_LENGTH = 32
PLACEHOLDER_TOKENS = frozenset({"dev-token", "secret-token", "changeme", "change-me"})


@dataclass(frozen=True, slots=True)
class DiagnosticCheck:
    name: str
    status: str
    summary: str
    details: dict[str, object] | None = None
    recommendations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        data: dict[str, object] = {
            "name": self.name,
            "status": self.status,
            "summary": self.summary,
        }
        if self.details:
            data["details"] = self.details
        if self.recommendations:
            data["recommendations"] = list(self.recommendations)
        return data


@dataclass(frozen=True, slots=True)
class DiagnosticReport:
    status: str
    summary: str
    network: NetworkInfo
    checks: tuple[DiagnosticCheck, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "summary": self.summary,
            "network": self.network.to_dict(),
            "checks": [check.to_dict() for check in self.checks],
        }


@dataclass(frozen=True, slots=True)
class PortCheck:
    available: bool
    message: str | None = None


PortChecker = Callable[[str, int], PortCheck]


def run_connectivity_doctor(
    *,
    config_path: str | Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    token: str | None = None,
    token_file: str | Path | None = None,
    audit_log_path: str | Path | None = None,
    heartbeat_path: str | Path = DEFAULT_HEARTBEAT_PATH,
    network_info: NetworkInfo | None = None,
    port_checker: PortChecker = lambda check_host, check_port: check_port_available(
        check_host,
        check_port,
    ),
) -> DiagnosticReport:
    network = network_info or collect_network_info()
    checks = [
        _check_config(config_path),
        _check_remote_profiles(config_path),
        _check_phone_control_profile(config_path),
        _check_security(host=host, token=token, token_file=token_file),
        _check_token_hygiene(host=host, token=token, token_file=token_file),
        _check_bind_host(host, port, network, config_path=config_path, token_file=token_file),
        _check_port(host, port, port_checker),
        _check_audit_writable(config_path, audit_log_path),
        _check_heartbeat(
            heartbeat_path,
            config_path=config_path,
            host=host,
            port=port,
            token_file=token_file,
        ),
        _check_tailscale(network),
    ]
    status = _overall_status(checks)
    return DiagnosticReport(
        status=status,
        summary=_summary_for_status(status),
        network=network,
        checks=tuple(checks),
    )


def check_port_available(host: str, port: int) -> PortCheck:
    if isinstance(port, bool) or not isinstance(port, int) or port < 1 or port > 65535:
        return PortCheck(False, "port must be an integer between 1 and 65535")

    normalized_host = host.strip()
    bind_host = "" if normalized_host in {"0.0.0.0", "::"} else normalized_host
    family = socket.AF_INET6 if ":" in bind_host else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.bind((bind_host, port))
    except OSError as exc:
        return PortCheck(False, str(exc))
    return PortCheck(True)


def _check_remote_profiles(config_path: str | Path) -> DiagnosticCheck:
    try:
        machines = load_machine_registry(config_path).list_machines()
    except (ConfigError, DomainValidationError, ValueError) as exc:
        return DiagnosticCheck(
            name="remote_profiles",
            status=CHECK_FAILED,
            summary=f"Could not inspect remote session profiles: {exc}",
            details={"config_path": str(config_path)},
            recommendations=(
                f"Fix the config file and rerun: {_doctor_command(config_path)}",
            ),
        )

    remote_machines = [machine for machine in machines if machine.capabilities.remote_session]
    if not remote_machines:
        return DiagnosticCheck(
            name="remote_profiles",
            status=CHECK_WARNING,
            summary="No machines advertise remote_session capability.",
            details={"remote_session_machine_count": 0},
            recommendations=(
                "If this config should support phone control, add "
                '"remote_session" to machine capabilities and define remote_profiles.',
            ),
        )

    missing = [machine.id for machine in remote_machines if not machine.remote_profiles]
    if missing:
        return DiagnosticCheck(
            name="remote_profiles",
            status=CHECK_WARNING,
            summary="Some remote_session machines have no remote session profiles.",
            details={"machines_without_profiles": missing},
            recommendations=tuple(
                f"Add [machines.{machine_id}.remote_profiles.web_ui] or another "
                f"remote profile for machine '{machine_id}'."
                for machine_id in missing
            ),
        )

    profile_counts = {
        machine.id: len(machine.remote_profiles)
        for machine in remote_machines
    }
    return DiagnosticCheck(
        name="remote_profiles",
        status=CHECK_OK,
        summary=f"Remote session profiles are configured for {len(remote_machines)} machine(s).",
        details={"profile_counts": profile_counts},
    )


def _check_phone_control_profile(config_path: str | Path) -> DiagnosticCheck:
    try:
        machines = load_machine_registry(config_path).list_machines()
    except (ConfigError, DomainValidationError, ValueError) as exc:
        return DiagnosticCheck(
            name="phone_control_profile",
            status=CHECK_FAILED,
            summary=f"Could not inspect phone-control profiles: {exc}",
            details={"config_path": str(config_path)},
            recommendations=(
                f"Fix the config file and rerun: {_doctor_command(config_path)}",
            ),
        )

    expected_machines = [
        machine
        for machine in machines
        if _expects_chrome_remote_desktop(machine)
    ]
    if not expected_machines:
        return DiagnosticCheck(
            name="phone_control_profile",
            status=CHECK_OK,
            summary="Config does not declare a Chrome Remote Desktop phone-control flow.",
            details={"chrome_remote_desktop_expected": False},
        )

    found: dict[str, list[str]] = {}
    missing: list[str] = []
    for machine in expected_machines:
        profiles = [
            profile.id
            for profile in machine.remote_profiles
            if _is_chrome_remote_desktop_profile(profile)
        ]
        if profiles:
            found[machine.id] = profiles
        else:
            missing.append(machine.id)

    if missing:
        return DiagnosticCheck(
            name="phone_control_profile",
            status=CHECK_WARNING,
            summary=(
                "Config declares a Chrome Remote Desktop phone-control flow, "
                "but some machines have no matching profile."
            ),
            details={
                "chrome_remote_desktop_expected": True,
                "machines_without_chrome_remote_desktop": missing,
                "found_profiles": found,
            },
            recommendations=tuple(
                "Add "
                f"[machines.{machine_id}.remote_profiles.chrome_remote_desktop] "
                "with type=\"instruction\" and a Chrome Remote Desktop instruction."
                for machine_id in missing
            ),
        )

    return DiagnosticCheck(
        name="phone_control_profile",
        status=CHECK_OK,
        summary="Chrome Remote Desktop phone-control profile is configured.",
        details={
            "chrome_remote_desktop_expected": True,
            "found_profiles": found,
        },
    )


def _check_config(config_path: str | Path) -> DiagnosticCheck:
    try:
        registry = load_machine_registry(config_path)
        load_adapter_registry(config_path)
    except (ConfigError, DomainValidationError, ValueError) as exc:
        return DiagnosticCheck(
            name="config",
            status=CHECK_FAILED,
            summary=f"Config is invalid: {exc}",
            details={"config_path": str(config_path)},
            recommendations=(
                f"Edit {config_path} and rerun: {_doctor_command(config_path)}",
            ),
        )
    machines = registry.list_machines()
    return DiagnosticCheck(
        name="config",
        status=CHECK_OK,
        summary=f"Config loaded successfully with {len(machines)} machine(s).",
        details={"config_path": str(config_path), "machine_count": len(machines)},
    )


def _check_security(
    *,
    host: str,
    token: str | None,
    token_file: str | Path | None,
) -> DiagnosticCheck:
    try:
        resolved_token = resolve_control_token(token, token_file)
        validate_serve_security(host, resolved_token, allow_public_bind=True)
    except ValueError as exc:
        return DiagnosticCheck(
            name="security",
            status=CHECK_FAILED,
            summary=str(exc),
            details={"host": host, "token_file": str(token_file) if token_file else None},
            recommendations=(
                _token_generate_command(token_file),
                "Then rerun doctor with --token-file and start serve with the same --token-file.",
            ),
        )

    if host == "127.0.0.1":
        return DiagnosticCheck(
            name="security",
            status=CHECK_OK,
            summary="Localhost bind does not require a control token.",
            details={"host": host, "auth_configured": bool(resolved_token)},
        )

    return DiagnosticCheck(
        name="security",
        status=CHECK_OK,
        summary="Non-local bind has a configured control token.",
        details={
            "host": host,
            "auth_configured": bool(resolved_token),
            "token_file": str(token_file) if token_file else None,
        },
    )


def _check_token_hygiene(
    *,
    host: str,
    token: str | None,
    token_file: str | Path | None,
) -> DiagnosticCheck:
    token_source = _token_source(token, token_file)
    try:
        resolved_token = resolve_control_token(token, token_file)
    except ValueError as exc:
        return DiagnosticCheck(
            name="token_hygiene",
            status=CHECK_FAILED,
            summary=f"Could not inspect control token hygiene: {exc}",
            details={"token_source": token_source, "token_file": _display_token_file(token_file)},
            recommendations=(
                _token_generate_command(token_file),
                "Rerun doctor with --token-file pointing to the generated token file.",
            ),
        )

    if not is_public_bind(host) and not resolved_token:
        return DiagnosticCheck(
            name="token_hygiene",
            status=CHECK_OK,
            summary="No control token is required for local-only bind.",
            details={"host": host, "token_source": "none"},
        )

    if not resolved_token:
        return DiagnosticCheck(
            name="token_hygiene",
            status=CHECK_FAILED,
            summary="No control token is configured for a non-local bind.",
            details={"host": host, "token_source": "none"},
            recommendations=(
                _token_generate_command(token_file),
                "Use --token-file with both doctor and serve for phone access.",
            ),
        )

    findings: list[str] = []
    recommendations: list[str] = []
    strength = "recommended"

    if token_source == "cli":
        findings.append("control token was provided directly on the command line")
        recommendations.append(
            "Prefer --token-file for real phone access so the raw token is not kept "
            "in shell history or autostart definitions."
        )

    if _is_weak_or_placeholder_token(resolved_token):
        strength = "weak_or_placeholder"
        findings.append("control token looks short or placeholder-like")
        recommendations.append(
            "Generate a production token file: "
            f"{_token_generate_command(token_file)}"
        )

    if findings:
        return DiagnosticCheck(
            name="token_hygiene",
            status=CHECK_WARNING,
            summary="Control token is configured, but token hygiene should be improved.",
            details={
                "host": host,
                "token_source": token_source,
                "token_file": _display_token_file(token_file),
                "token_strength": strength,
            },
            recommendations=tuple(recommendations),
        )

    return DiagnosticCheck(
        name="token_hygiene",
        status=CHECK_OK,
        summary="Control token source and strength look suitable for phone access.",
        details={
            "host": host,
            "token_source": token_source,
            "token_file": _display_token_file(token_file),
            "token_strength": strength,
        },
    )


def _check_bind_host(
    host: str,
    port: int,
    network: NetworkInfo,
    *,
    config_path: str | Path,
    token_file: str | Path | None,
) -> DiagnosticCheck:
    if is_wildcard_bind(host):
        recommended_host = network.recommended_bind_host
        return DiagnosticCheck(
            name="bind_host",
            status=CHECK_WARNING,
            summary=(
                "High-risk wildcard bind: server would listen on every network "
                "interface. Prefer a specific private address such as "
                f"{recommended_host}."
            ),
            details={
                "host": host,
                "port": port,
                "severity": "high",
                "wildcard_bind": True,
                "requires_allow_public_bind": True,
                "recommended_bind_host": recommended_host,
                "recommended_url": f"http://{recommended_host}:{port}/",
            },
            recommendations=(
                "Prefer this serve command when the address is reachable from your phone: "
                f"{_serve_command(config_path, recommended_host, port, token_file)}",
                "Use --host 0.0.0.0 only as a fallback and only with "
                "--allow-public-bind, a control token, and a private network.",
            ),
        )

    if is_public_bind(host):
        return DiagnosticCheck(
            name="bind_host",
            status=CHECK_OK,
            summary="Server would bind to a specific non-local interface.",
            details={"host": host, "port": port},
        )

    return DiagnosticCheck(
        name="bind_host",
        status=CHECK_OK,
        summary="Server would bind to a local-only interface.",
        details={"host": host, "port": port},
    )


def _check_port(host: str, port: int, port_checker: PortChecker) -> DiagnosticCheck:
    result = port_checker(host, port)
    if result.available:
        return DiagnosticCheck(
            name="port",
            status=CHECK_OK,
            summary=f"Port {port} appears available for bind on {host}.",
            details={"host": host, "port": port},
        )
    return DiagnosticCheck(
        name="port",
        status=CHECK_WARNING,
        summary=f"Port {port} is not available for bind on {host}: {result.message}",
        details={"host": host, "port": port, "message": result.message},
        recommendations=(
            f"Stop the process using {host}:{port}, or try another port such as "
            f"{_next_port(port)}.",
        ),
    )


def _check_audit_writable(
    config_path: str | Path,
    audit_log_path: str | Path | None,
) -> DiagnosticCheck:
    try:
        path = (
            Path(audit_log_path)
            if audit_log_path is not None
            else load_audit_log_path(config_path)
        )
    except (ConfigError, ValueError) as exc:
        path = DEFAULT_AUDIT_LOG_PATH
        return DiagnosticCheck(
            name="audit",
            status=CHECK_FAILED,
            summary=f"Could not resolve audit path: {exc}",
            details={"path": str(path)},
            recommendations=(
                "Fix [audit].path in the config or pass --audit-log with a writable JSONL path.",
            ),
        )

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".doctor-",
            suffix=".tmp",
            delete=False,
        ) as audit_probe:
            audit_probe.write("ok\n")
            probe_path = Path(audit_probe.name)
        probe_path.unlink(missing_ok=True)
    except OSError as exc:
        return DiagnosticCheck(
            name="audit",
            status=CHECK_FAILED,
            summary=f"Audit directory is not writable: {exc}",
            details={"path": str(path)},
            recommendations=(
                "Create the audit directory, fix filesystem permissions, or pass "
                "--audit-log with a writable JSONL path.",
            ),
        )

    return DiagnosticCheck(
        name="audit",
        status=CHECK_OK,
        summary="Audit directory is writable.",
        details={"path": str(path)},
    )


def _check_heartbeat(
    heartbeat_path: str | Path,
    *,
    config_path: str | Path,
    host: str,
    port: int,
    token_file: str | Path | None,
) -> DiagnosticCheck:
    status = read_heartbeat_status(heartbeat_path)
    check_status = CHECK_OK if status.status == "online" else CHECK_WARNING
    recommendations: tuple[str, ...] = ()
    if check_status == CHECK_WARNING:
        recommendations = (
            "Start the local server if you expect the agent to be online: "
            f"{_serve_command(config_path, host, port, token_file)}",
        )
    return DiagnosticCheck(
        name="heartbeat",
        status=check_status,
        summary=status.summary,
        details=status.to_dict(),
        recommendations=recommendations,
    )


def _check_tailscale(network: NetworkInfo) -> DiagnosticCheck:
    if network.tailscale_ipv4:
        return DiagnosticCheck(
            name="tailscale",
            status=CHECK_OK,
            summary="Tailscale IPv4 address was found.",
            details={"tailscale_ipv4": list(network.tailscale_ipv4)},
        )
    if network.tailscale_available:
        return DiagnosticCheck(
            name="tailscale",
            status=CHECK_WARNING,
            summary=network.tailscale_error or "Tailscale is available but returned no IPv4.",
            details={"tailscale_error": network.tailscale_error},
            recommendations=(
                "If you use Tailscale, check login/status with: tailscale status",
                "Otherwise bind to another private interface shown by "
                "machine_presence network-info.",
            ),
        )
    return DiagnosticCheck(
        name="tailscale",
        status=CHECK_WARNING,
        summary=network.tailscale_error or "Tailscale CLI is not available.",
        details={"tailscale_error": network.tailscale_error},
        recommendations=(
            "Install/configure Tailscale only if you want that private route; "
            "otherwise use LAN, ZeroTier, WireGuard, or another private network.",
        ),
    )


def _token_generate_command(token_file: str | Path | None) -> str:
    path = str(token_file or DEFAULT_CONTROL_TOKEN_PATH)
    return _display_command(["machine_presence", "token", "generate", "--output", path])


def _serve_command(
    config_path: str | Path,
    host: str,
    port: int,
    token_file: str | Path | None,
) -> str:
    args = [
        "machine_presence",
        "serve",
        "--config",
        str(config_path),
        "--host",
        host,
        "--port",
        str(port),
    ]
    if token_file is not None:
        args.extend(["--token-file", str(token_file)])
    elif host != "127.0.0.1":
        args.extend(["--token-file", str(DEFAULT_CONTROL_TOKEN_PATH)])
    return _display_command(args)


def _doctor_command(config_path: str | Path) -> str:
    return _display_command(["machine_presence", "doctor", "--config", str(config_path)])


def _token_source(token: str | None, token_file: str | Path | None) -> str:
    if token:
        return "cli"
    if token_file is not None:
        return "file"
    return "environment" if _has_control_token_environment() else "none"


def _has_control_token_environment() -> bool:
    import os

    return bool(os.getenv(CONTROL_TOKEN_ENV))


def _display_token_file(token_file: str | Path | None) -> str | None:
    return str(token_file) if token_file is not None else None


def _is_weak_or_placeholder_token(token: str) -> bool:
    normalized = token.strip().lower()
    if normalized in PLACEHOLDER_TOKENS:
        return True
    return len(token.strip()) < MIN_RECOMMENDED_TOKEN_LENGTH


def _next_port(port: int) -> int:
    if isinstance(port, bool) or not isinstance(port, int) or port >= 65535:
        return 8766
    return port + 1


def _display_command(args: list[str]) -> str:
    return " ".join(_display_arg(arg) for arg in args)


def _display_arg(arg: str) -> str:
    if arg and not any(char.isspace() or char == '"' for char in arg):
        return arg
    return '"' + arg.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _expects_chrome_remote_desktop(machine: MachineEndpoint) -> bool:
    flow = machine.metadata.get("phone_control_flow")
    if isinstance(flow, str) and "chrome remote desktop" in flow.lower():
        return True
    return any(_is_chrome_remote_desktop_profile(profile) for profile in machine.remote_profiles)


def _is_chrome_remote_desktop_profile(profile: RemoteSessionProfile) -> bool:
    values = [
        profile.id,
        profile.label,
        profile.instruction or "",
        profile.url or "",
        profile.target or "",
        profile.host or "",
    ]
    haystack = " ".join(values).lower()
    return "chrome remote desktop" in haystack or "chrome_remote_desktop" in profile.id.lower()


def _overall_status(checks: list[DiagnosticCheck]) -> str:
    statuses = {check.status for check in checks}
    if CHECK_FAILED in statuses:
        return CHECK_FAILED
    if CHECK_WARNING in statuses:
        return CHECK_WARNING
    return CHECK_OK


def _summary_for_status(status: str) -> str:
    if status == CHECK_FAILED:
        return "Connectivity doctor found blocking problems."
    if status == CHECK_WARNING:
        return "Connectivity doctor found warnings to review."
    return "Connectivity doctor checks passed."
