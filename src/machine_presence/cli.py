from __future__ import annotations

import argparse
import json
import sys

from machine_presence import __version__
from machine_presence.adapters import AdapterConfigError
from machine_presence.audit import AuditWriteError
from machine_presence.autostart import (
    DEFAULT_SYSTEMD_SERVICE_NAME,
    DEFAULT_WINDOWS_TASK_NAME,
    AutostartOperationResult,
    AutostartSpec,
    autostart_status,
    install_systemd_autostart,
    install_windows_autostart,
    render_systemd_user_service,
    render_windows_autostart,
    uninstall_systemd_autostart,
    uninstall_windows_autostart,
)
from machine_presence.config import ConfigError
from machine_presence.core import DomainValidationError, MachineAction
from machine_presence.diagnostics import (
    DiagnosticReport,
    NetworkInfo,
    collect_network_info,
    run_connectivity_doctor,
)
from machine_presence.runtime import (
    DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    DEFAULT_HEARTBEAT_PATH,
    DEFAULT_OFFLINE_AFTER_SECONDS,
    DEFAULT_STALE_AFTER_SECONDS,
    HeartbeatRuntimeConfig,
    MachinePresenceService,
    read_heartbeat_status,
)
from machine_presence.server import create_app
from machine_presence.server.auth import (
    is_public_bind,
    is_wildcard_bind,
    resolve_control_token,
    validate_serve_security,
)
from machine_presence.server.tokens import (
    DEFAULT_CONTROL_TOKEN_BYTES,
    DEFAULT_CONTROL_TOKEN_PATH,
    generate_control_token,
    rotate_control_token_file,
    write_control_token_file,
)
from machine_presence.setup_wizard import (
    DEFAULT_CURRENT_PC_CONFIG_PATH,
    DEFAULT_CURRENT_PC_MACHINE_ID,
    DEFAULT_CURRENT_PC_PORT,
    CurrentPcInitOptions,
    init_current_pc,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="machine_presence",
        description="Machine Presence SDK command line interface.",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Show the Machine Presence SDK version and exit.",
    )
    parser.add_argument(
        "--config",
        default="machine_presence.toml",
        help="Path to machine_presence.toml.",
    )
    parser.add_argument(
        "--audit-log",
        help="Override audit JSONL path.",
    )
    parser.add_argument(
        "--action-store",
        help="Override pending action request store path.",
    )
    parser.add_argument(
        "--requested-by",
        default="local",
        help="Requester identity written to audit events.",
    )

    subparsers = parser.add_subparsers(dest="command")
    machines_parser = subparsers.add_parser(
        "machines",
        help="List machines from a machine_presence.toml config file.",
    )
    machines_parser.add_argument(
        "--config",
        dest="command_config",
        help="Path to machine_presence.toml.",
    )

    _add_machine_command(subparsers, "status", "Get machine power/status state.")
    _add_machine_command(subparsers, "presence", "Get unified machine presence status.")
    _add_machine_command(subparsers, "probe", "Run machine health probe.")
    _add_machine_command(subparsers, "tailscale-status", "Read local Tailscale status.")
    _add_machine_command(
        subparsers,
        "power-on",
        "Power on a machine through its adapter.",
        confirm=True,
    )
    _add_machine_command(subparsers, "power-off", "Request machine power-off.")
    _add_machine_command(subparsers, "reboot", "Request machine reboot.")
    confirm_parser = subparsers.add_parser("confirm", help="Confirm a pending action request.")
    confirm_parser.add_argument("request_id")
    sessions_parser = subparsers.add_parser("sessions", help="List remote session profiles.")
    sessions_parser.add_argument("machine_id")

    open_parser = _add_machine_command(subparsers, "open", "Open a remote session.")
    open_parser.add_argument(
        "--profile",
        help="Open a configured remote session profile.",
    )
    _add_machine_command(subparsers, "screenshot", "Capture a screen through KVM adapter.")

    audit_parser = subparsers.add_parser("audit", help="Show recent audit events.")
    audit_parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Number of recent audit events to show.",
    )

    token_parser = subparsers.add_parser("token", help="Manage local control tokens.")
    token_subparsers = token_parser.add_subparsers(dest="token_command", required=True)
    generate_parser = token_subparsers.add_parser(
        "generate",
        help="Generate a random control token.",
    )
    generate_parser.add_argument(
        "--bytes",
        type=int,
        default=DEFAULT_CONTROL_TOKEN_BYTES,
        help=(
            "Random byte length before URL-safe encoding. "
            f"Defaults to {DEFAULT_CONTROL_TOKEN_BYTES}."
        ),
    )
    generate_parser.add_argument(
        "--output",
        help=f"Write token to a file, for example {DEFAULT_CONTROL_TOKEN_PATH}.",
    )
    generate_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite the output file if it already exists.",
    )
    generate_parser.add_argument(
        "--show",
        action="store_true",
        help="Print the generated token even when --output is used.",
    )
    rotate_parser = token_subparsers.add_parser(
        "rotate",
        help="Rotate an existing control token file and write a backup.",
    )
    rotate_parser.add_argument(
        "--token-file",
        default=str(DEFAULT_CONTROL_TOKEN_PATH),
        help=f"Token file to rotate. Defaults to {DEFAULT_CONTROL_TOKEN_PATH}.",
    )
    rotate_parser.add_argument(
        "--backup-file",
        help="Backup file for the previous token. Defaults to <token-file>.bak.",
    )
    rotate_parser.add_argument(
        "--bytes",
        type=int,
        default=DEFAULT_CONTROL_TOKEN_BYTES,
        help=(
            "Random byte length before URL-safe encoding. "
            f"Defaults to {DEFAULT_CONTROL_TOKEN_BYTES}."
        ),
    )
    rotate_parser.add_argument(
        "--force-backup",
        action="store_true",
        help="Overwrite the backup file if it already exists.",
    )

    init_parser = subparsers.add_parser(
        "init",
        help="Generate local Machine Presence starter files.",
    )
    init_subparsers = init_parser.add_subparsers(dest="init_command", required=True)
    current_pc_parser = init_subparsers.add_parser(
        "current-pc",
        help="Generate a safe current-PC phone-control profile.",
    )
    current_pc_parser.add_argument(
        "--output",
        default=str(DEFAULT_CURRENT_PC_CONFIG_PATH),
        help=f"Config path to write. Defaults to {DEFAULT_CURRENT_PC_CONFIG_PATH}.",
    )
    current_pc_parser.add_argument(
        "--token-file",
        default=str(DEFAULT_CONTROL_TOKEN_PATH),
        help=f"Control token file to create or reuse. Defaults to {DEFAULT_CONTROL_TOKEN_PATH}.",
    )
    current_pc_parser.add_argument(
        "--machine-id",
        default=DEFAULT_CURRENT_PC_MACHINE_ID,
        help=f"Machine id to write into the config. Defaults to {DEFAULT_CURRENT_PC_MACHINE_ID}.",
    )
    current_pc_parser.add_argument(
        "--machine-name",
        help="Human-readable machine name. Defaults to the local hostname.",
    )
    current_pc_parser.add_argument(
        "--host",
        default="auto",
        help="Bind host for the generated serve command. Use 'auto' for Tailscale/LAN.",
    )
    current_pc_parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_CURRENT_PC_PORT,
        help=f"Port for the generated serve command. Defaults to {DEFAULT_CURRENT_PC_PORT}.",
    )
    current_pc_parser.add_argument(
        "--tailscale-name",
        help="Tailscale machine name used by the read-only tailscale_status adapter.",
    )
    current_pc_parser.add_argument(
        "--no-tailscale",
        action="store_true",
        help="Do not include the read-only Tailscale status adapter.",
    )
    current_pc_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite the generated config and token file if they already exist.",
    )

    network_parser = subparsers.add_parser(
        "network-info",
        help="Show local network addresses and recommended bind host.",
    )
    network_parser.add_argument(
        "--config",
        dest="command_config",
        help="Config path used in the recommended serve command.",
    )
    network_parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Port used in the recommended serve command.",
    )

    doctor_parser = subparsers.add_parser(
        "doctor",
        help="Run connectivity and deployment diagnostics.",
    )
    doctor_parser.add_argument(
        "--config",
        dest="command_config",
        help="Path to machine_presence.toml.",
    )
    doctor_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host intended for machine_presence serve.",
    )
    doctor_parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Port intended for machine_presence serve.",
    )
    doctor_parser.add_argument(
        "--token",
        help="Bearer token intended for machine_presence serve.",
    )
    doctor_parser.add_argument(
        "--token-file",
        help="Token file intended for machine_presence serve.",
    )
    doctor_parser.add_argument(
        "--heartbeat-path",
        default=str(DEFAULT_HEARTBEAT_PATH),
        help="Path to heartbeat.json.",
    )

    agent_parser = subparsers.add_parser("agent-status", help="Show local heartbeat status.")
    agent_parser.add_argument(
        "--heartbeat-path",
        default=str(DEFAULT_HEARTBEAT_PATH),
        help="Path to heartbeat.json.",
    )
    agent_parser.add_argument(
        "--stale-after",
        type=float,
        default=DEFAULT_STALE_AFTER_SECONDS,
        help="Seconds before a heartbeat is considered degraded.",
    )
    agent_parser.add_argument(
        "--offline-after",
        type=float,
        default=DEFAULT_OFFLINE_AFTER_SECONDS,
        help="Seconds before a heartbeat is considered offline.",
    )

    autostart_parser = subparsers.add_parser(
        "autostart",
        help="Render manual autostart scripts.",
    )
    autostart_subparsers = autostart_parser.add_subparsers(
        dest="autostart_command",
        required=True,
    )
    windows_parser = autostart_subparsers.add_parser(
        "render-windows",
        help="Render a PowerShell Scheduled Task script.",
    )
    _add_autostart_render_args(windows_parser)
    windows_parser.add_argument(
        "--task-name",
        default="Machine Presence SDK",
        help="Scheduled Task name used in the rendered script.",
    )
    systemd_parser = autostart_subparsers.add_parser(
        "render-systemd",
        help="Render a systemd user service file.",
    )
    _add_autostart_render_args(systemd_parser)

    status_parser = autostart_subparsers.add_parser(
        "status",
        help="Check whether Machine Presence autostart appears installed.",
    )
    status_parser.add_argument(
        "--platform",
        choices=["auto", "windows", "systemd"],
        default="auto",
        help="Autostart backend to inspect.",
    )
    status_parser.add_argument(
        "--task-name",
        default=DEFAULT_WINDOWS_TASK_NAME,
        help="Windows Scheduled Task name.",
    )
    status_parser.add_argument(
        "--service-name",
        default=DEFAULT_SYSTEMD_SERVICE_NAME,
        help="systemd user service file name.",
    )
    status_parser.add_argument(
        "--config",
        dest="autostart_config",
        help="Optional expected machine_presence.toml path.",
    )
    status_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Expected host passed to machine_presence serve.",
    )
    status_parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Expected port passed to machine_presence serve.",
    )
    status_parser.add_argument(
        "--executable",
        default="machine_presence",
        help="Expected executable used by the autostart entry.",
    )
    status_parser.add_argument(
        "--token-file",
        help="Expected token file passed to machine_presence serve.",
    )

    install_windows_parser = autostart_subparsers.add_parser(
        "install-windows",
        help="Install Windows Scheduled Task, or print dry-run script without --confirm.",
    )
    _add_autostart_render_args(install_windows_parser)
    install_windows_parser.add_argument(
        "--task-name",
        default=DEFAULT_WINDOWS_TASK_NAME,
        help="Scheduled Task name.",
    )
    install_windows_parser.add_argument(
        "--confirm",
        action="store_true",
        help="Actually register the Scheduled Task.",
    )

    uninstall_windows_parser = autostart_subparsers.add_parser(
        "uninstall-windows",
        help="Remove Windows Scheduled Task, or print dry-run script without --confirm.",
    )
    uninstall_windows_parser.add_argument(
        "--task-name",
        default=DEFAULT_WINDOWS_TASK_NAME,
        help="Scheduled Task name.",
    )
    uninstall_windows_parser.add_argument(
        "--confirm",
        action="store_true",
        help="Actually remove the Scheduled Task.",
    )

    install_systemd_parser = autostart_subparsers.add_parser(
        "install-systemd",
        help="Install systemd user service, or print dry-run commands without --confirm.",
    )
    _add_autostart_render_args(install_systemd_parser)
    install_systemd_parser.add_argument(
        "--service-name",
        default=DEFAULT_SYSTEMD_SERVICE_NAME,
        help="systemd user service file name.",
    )
    install_systemd_parser.add_argument(
        "--confirm",
        action="store_true",
        help="Actually write, enable, and start the user service.",
    )

    uninstall_systemd_parser = autostart_subparsers.add_parser(
        "uninstall-systemd",
        help="Remove systemd user service, or print dry-run commands without --confirm.",
    )
    uninstall_systemd_parser.add_argument(
        "--service-name",
        default=DEFAULT_SYSTEMD_SERVICE_NAME,
        help="systemd user service file name.",
    )
    uninstall_systemd_parser.add_argument(
        "--confirm",
        action="store_true",
        help="Actually disable and remove the user service.",
    )

    serve_parser = subparsers.add_parser("serve", help="Run the Machine Presence HTTP API.")
    serve_parser.add_argument(
        "--config",
        dest="command_config",
        help="Path to machine_presence.toml.",
    )
    serve_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host to bind. Defaults to 127.0.0.1.",
    )
    serve_parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Port to bind. Defaults to 8765.",
    )
    serve_parser.add_argument(
        "--token",
        help="Bearer token required for protected endpoints.",
    )
    serve_parser.add_argument(
        "--token-file",
        help="Read bearer token from a local file.",
    )
    serve_parser.add_argument(
        "--heartbeat-path",
        default=str(DEFAULT_HEARTBEAT_PATH),
        help="Path where serve writes heartbeat.json.",
    )
    serve_parser.add_argument(
        "--heartbeat-interval",
        type=float,
        default=DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
        help="Seconds between heartbeat updates.",
    )
    serve_parser.add_argument(
        "--allow-public-bind",
        action="store_true",
        help=(
            "Allow --host 0.0.0.0/:: after acknowledging that every network "
            "interface will listen."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.version:
        print(f"machine-presence {__version__}")
        return 0

    config_path = getattr(args, "command_config", None) or args.config

    if args.command == "machines":
        return _list_machines(config_path)

    if args.command == "audit":
        return _show_audit(args, config_path)

    if args.command == "token":
        return _token_command(args)

    if args.command == "init":
        return _init_command(args)

    if args.command == "network-info":
        return _network_info(args, config_path)

    if args.command == "doctor":
        return _doctor(args, config_path)

    if args.command == "agent-status":
        return _agent_status(args)

    if args.command == "autostart":
        return _render_autostart(args)

    if args.command == "confirm":
        return _confirm_action(args, config_path)

    if args.command == "sessions":
        return _list_sessions(args, config_path)

    if args.command == "presence":
        return _show_presence(args, config_path)

    if args.command == "serve":
        return _serve(args, config_path)

    if args.command is not None:
        return _execute_action(args, config_path)

    parser.print_help()
    return 0


def _add_machine_command(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    name: str,
    help_text: str,
    *,
    confirm: bool = False,
) -> argparse.ArgumentParser:
    command = subparsers.add_parser(name, help=help_text)
    command.add_argument("machine_id")
    if confirm:
        command.add_argument(
            "--confirm",
            action="store_true",
            help="Explicitly confirm an adapter action that requires confirmation.",
        )
    return command


def _add_autostart_render_args(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--config",
        dest="autostart_config",
        required=True,
        help="Path to machine_presence.toml used by the rendered service.",
    )
    command.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host passed to machine_presence serve. Defaults to 127.0.0.1.",
    )
    command.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Port passed to machine_presence serve. Defaults to 8765.",
    )
    command.add_argument(
        "--executable",
        default="machine_presence",
        help="Executable used by the rendered autostart file.",
    )
    command.add_argument(
        "--token-file",
        help="Token file passed to machine_presence serve.",
    )


def _list_machines(config_path: str) -> int:
    try:
        service = MachinePresenceService.from_config(config_path)
    except (AdapterConfigError, AuditWriteError, ConfigError, DomainValidationError) as exc:
        _print_error(exc)
        return 2

    for machine in service.list_machines():
        tags = ", ".join(machine.tags) if machine.tags else "-"
        if machine.capabilities.supports_any():
            capabilities = ", ".join(machine.capabilities.to_names())
        else:
            capabilities = "-"
        print(f"{machine.id}\t{machine.name}\ttags={tags}\tcapabilities={capabilities}")

    return 0


def _execute_action(args: argparse.Namespace, config_path: str) -> int:
    try:
        service = MachinePresenceService.from_config(
            config_path,
            audit_log_path=args.audit_log,
            action_store_path=args.action_store,
            requested_by=args.requested_by,
        )
        action = _dispatch_action(service, args)
    except (AdapterConfigError, AuditWriteError, ConfigError, DomainValidationError) as exc:
        _print_error(exc)
        return 2

    _print_action(action)
    return 0


def _list_sessions(args: argparse.Namespace, config_path: str) -> int:
    try:
        service = MachinePresenceService.from_config(
            config_path,
            audit_log_path=args.audit_log,
            action_store_path=args.action_store,
            requested_by=args.requested_by,
        )
        profiles = service.list_remote_sessions(args.machine_id)
    except (AdapterConfigError, AuditWriteError, ConfigError, DomainValidationError) as exc:
        _print_error(exc)
        return 2

    for profile in profiles:
        target = (
            profile.url
            or profile.target
            or profile.host
            or profile.instruction
            or "-"
        )
        print(f"{profile.id}\t{profile.label}\ttype={profile.type.value}\ttarget={target}")
    return 0


def _show_presence(args: argparse.Namespace, config_path: str) -> int:
    try:
        service = MachinePresenceService.from_config(
            config_path,
            audit_log_path=args.audit_log,
            action_store_path=args.action_store,
            requested_by=args.requested_by,
        )
        presence = service.get_presence(args.machine_id)
    except (AdapterConfigError, AuditWriteError, ConfigError, DomainValidationError) as exc:
        _print_error(exc)
        return 2

    print(
        f"{presence.status.value}\tpresence\t{presence.machine_id}\t"
        f"confidence={presence.confidence:.2f}\t{presence.summary}"
    )
    if presence.last_seen is not None:
        print(f"last_seen\t{presence.last_seen.isoformat()}")
    for evidence in presence.evidence:
        adapter = evidence.adapter_kind or "-"
        print(
            f"evidence\t{evidence.source}\t{evidence.status.value}\t"
            f"confidence={evidence.confidence:.2f}\tadapter={adapter}\t{evidence.summary}"
        )
    print(json.dumps(presence.to_dict(), sort_keys=True))
    return 0


def _show_audit(args: argparse.Namespace, config_path: str) -> int:
    try:
        service = MachinePresenceService.from_config(
            config_path,
            audit_log_path=args.audit_log,
            action_store_path=args.action_store,
            requested_by=args.requested_by,
        )
        events = service.recent_audit_events(args.limit)
    except (AdapterConfigError, AuditWriteError, ConfigError, DomainValidationError) as exc:
        _print_error(exc)
        return 2

    for event in events:
        print(
            f"{event.timestamp.isoformat()}\t{event.machine_id}\t"
            f"{event.action_type.value}\t{event.result_status.value}\t{event.summary}"
        )
    return 0


def _token_command(args: argparse.Namespace) -> int:
    if args.token_command == "generate":
        return _generate_token(args)
    if args.token_command == "rotate":
        return _rotate_token(args)
    _print_error(ValueError(f"Unknown token command: {args.token_command}"))
    return 2


def _generate_token(args: argparse.Namespace) -> int:
    try:
        token = generate_control_token(args.bytes)
        if args.output:
            path = write_control_token_file(args.output, token, overwrite=args.force)
            print(f"Control token written to {path}")
            if args.show:
                print(token)
        else:
            print(token)
    except ValueError as exc:
        _print_error(exc)
        return 2
    return 0


def _rotate_token(args: argparse.Namespace) -> int:
    try:
        result = rotate_control_token_file(
            args.token_file,
            backup_path=args.backup_file,
            nbytes=args.bytes,
            overwrite_backup=args.force_backup,
        )
    except ValueError as exc:
        _print_error(exc)
        return 2

    print(f"Control token rotated at {result.token_file_path}")
    print(f"Previous token backup written to {result.backup_file_path}")
    print("Restart any running machine_presence serve process to load the new token.")
    print("Update open browser tabs and phones with the new token from the token file.")
    return 0


def _init_command(args: argparse.Namespace) -> int:
    if args.init_command != "current-pc":
        _print_error(ValueError(f"Unknown init command: {args.init_command}"))
        return 2

    try:
        result = init_current_pc(
            CurrentPcInitOptions(
                config_path=args.output,
                token_file_path=args.token_file,
                machine_id=args.machine_id,
                machine_name=args.machine_name,
                host=args.host,
                port=args.port,
                tailscale_name=args.tailscale_name,
                include_tailscale=not args.no_tailscale,
                force=args.force,
            )
        )
    except ValueError as exc:
        _print_error(exc)
        return 2

    _print_current_pc_init_result(result)
    return 0


def _print_current_pc_init_result(result) -> None:
    print("created\tcurrent_pc_init\tCurrent PC phone-control profile is ready.")
    print(f"Config:\t{result.config_path}")
    print(f"Token file:\t{result.token_file_path} ({result.token_file_status})")
    print(f"Machine:\t{result.machine_id}\t{result.machine_name}")
    print(f"Bind host:\t{result.bind_host}")
    print(f"Phone URL:\t{result.phone_url}")
    print("Serve command:")
    print(_display_command(list(result.serve_command)))
    print("Doctor command:")
    print(_display_command(list(result.doctor_command)))
    print(json.dumps(result.to_dict(), sort_keys=True))


def _network_info(args: argparse.Namespace, config_path: str) -> int:
    info = collect_network_info()
    _print_network_info(info, config_path=config_path, port=args.port)
    return 0


def _doctor(args: argparse.Namespace, config_path: str) -> int:
    report = run_connectivity_doctor(
        config_path=config_path,
        host=args.host,
        port=args.port,
        token=args.token,
        token_file=args.token_file,
        audit_log_path=args.audit_log,
        heartbeat_path=args.heartbeat_path,
    )
    _print_diagnostic_report(report)
    return 1 if report.status == "failed" else 0


def _print_network_info(info: NetworkInfo, *, config_path: str, port: int) -> None:
    lan = ", ".join(info.lan_ipv4) if info.lan_ipv4 else "-"
    tailscale = ", ".join(info.tailscale_ipv4) if info.tailscale_ipv4 else "-"
    token_path = DEFAULT_CONTROL_TOKEN_PATH.as_posix()
    print(f"Hostname:\t{info.hostname}")
    print(f"LAN IPv4:\t{lan}")
    print(f"Tailscale IPv4:\t{tailscale}")
    if info.tailscale_error:
        print(f"Tailscale note:\t{info.tailscale_error}")
    print(f"Recommended bind host:\t{info.recommended_bind_host}")
    print("Recommended serve command:")
    print(
        "machine_presence serve "
        f"--config {config_path} "
        f"--host {info.recommended_bind_host} "
        f"--port {port} "
        f"--token-file {token_path}"
    )
    print(json.dumps(info.to_dict(), sort_keys=True))


def _print_diagnostic_report(report: DiagnosticReport) -> None:
    print(f"{report.status}\tdoctor\t{report.summary}")
    for check in report.checks:
        print(f"{check.status}\t{check.name}\t{check.summary}")
        for recommendation in check.recommendations:
            print(f"fix\t{check.name}\t{recommendation}")
    print(json.dumps(report.to_dict(), sort_keys=True))


def _confirm_action(args: argparse.Namespace, config_path: str) -> int:
    try:
        service = MachinePresenceService.from_config(
            config_path,
            audit_log_path=args.audit_log,
            action_store_path=args.action_store,
            requested_by=args.requested_by,
        )
        action = service.confirm_action(args.request_id)
    except (AdapterConfigError, AuditWriteError, ConfigError, DomainValidationError) as exc:
        _print_error(exc)
        return 2

    _print_action(action)
    return 0


def _agent_status(args: argparse.Namespace) -> int:
    status = read_heartbeat_status(
        args.heartbeat_path,
        stale_after_seconds=args.stale_after,
        offline_after_seconds=args.offline_after,
    )
    print(f"{status.status}\tagent_heartbeat\t{status.summary}")
    print(json.dumps(status.to_dict(), sort_keys=True))
    return 0


def _render_autostart(args: argparse.Namespace) -> int:
    try:
        if args.autostart_command == "render-windows":
            spec = _autostart_spec_from_args(args)
            output = render_windows_autostart(spec, task_name=args.task_name)
            print(output, end="")
            return 0
        elif args.autostart_command == "render-systemd":
            spec = _autostart_spec_from_args(args)
            output = render_systemd_user_service(spec)
            print(output, end="")
            return 0
        elif args.autostart_command == "status":
            result = autostart_status(
                platform_name=args.platform,
                task_name=args.task_name,
                service_name=args.service_name,
            )
            if args.autostart_config:
                result = _with_expected_autostart_command(
                    result,
                    _autostart_spec_from_args(args),
                )
        elif args.autostart_command == "install-windows":
            result = install_windows_autostart(
                _autostart_spec_from_args(args),
                task_name=args.task_name,
                confirm=args.confirm,
            )
        elif args.autostart_command == "uninstall-windows":
            result = uninstall_windows_autostart(
                task_name=args.task_name,
                confirm=args.confirm,
            )
        elif args.autostart_command == "install-systemd":
            result = install_systemd_autostart(
                _autostart_spec_from_args(args),
                service_name=args.service_name,
                confirm=args.confirm,
            )
        elif args.autostart_command == "uninstall-systemd":
            result = uninstall_systemd_autostart(
                service_name=args.service_name,
                confirm=args.confirm,
            )
        else:
            raise ValueError(f"Unknown autostart command: {args.autostart_command}")
    except ValueError as exc:
        _print_error(exc)
        return 2

    _print_autostart_result(result)
    return 2 if result.status in {"failed", "unsupported"} else 0


def _autostart_spec_from_args(args: argparse.Namespace) -> AutostartSpec:
    return AutostartSpec(
        config_path=args.autostart_config,
        host=args.host,
        port=args.port,
        executable=args.executable,
        token_file_path=args.token_file,
    )


def _with_expected_autostart_command(
    result: AutostartOperationResult,
    spec: AutostartSpec,
) -> AutostartOperationResult:
    output = "\n".join(
        item
        for item in (
            result.output,
            "Expected serve command:",
            _display_command([spec.executable, *spec.command_args()]),
        )
        if item
    )
    return AutostartOperationResult(
        changed=result.changed,
        status=result.status,
        summary=result.summary,
        output=output,
    )


def _display_command(args: list[str]) -> str:
    return " ".join(_display_arg(arg) for arg in args)


def _display_arg(arg: str) -> str:
    if arg and not any(char.isspace() or char == '"' for char in arg):
        return arg
    return '"' + arg.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _print_autostart_result(result: AutostartOperationResult) -> None:
    print(f"{result.status}\tautostart\t{result.summary}")
    if result.output:
        print(result.output)


def _serve(args: argparse.Namespace, config_path: str) -> int:
    try:
        token = resolve_control_token(args.token, args.token_file)
    except ValueError as exc:
        _print_error(exc)
        return 2
    try:
        validate_serve_security(
            args.host,
            token,
            allow_public_bind=args.allow_public_bind,
        )
        service = MachinePresenceService.from_config(
            config_path,
            audit_log_path=args.audit_log,
            action_store_path=args.action_store,
            requested_by=args.requested_by,
        )
    except (
        AdapterConfigError,
        AuditWriteError,
        ConfigError,
        DomainValidationError,
        ValueError,
    ) as exc:
        _print_error(exc)
        return 2

    import uvicorn

    if is_wildcard_bind(args.host):
        print(
            f"HIGH-RISK SECURITY WARNING: --host {args.host} binds Machine Presence "
            "SDK to every network interface. Prefer a specific Tailscale/LAN IP from "
            "`machine_presence network-info`. Keep the control token private and "
            "do not expose this port directly to the internet.",
            file=sys.stderr,
        )
    elif is_public_bind(args.host):
        print(
            "Security warning: Machine Presence SDK is binding outside 127.0.0.1. "
            "Use a private interface such as Tailscale/LAN and do not expose this "
            "port directly to the internet.",
            file=sys.stderr,
        )

    app = create_app(
        service,
        token=token,
        bind_host=args.host,
        bind_port=args.port,
        heartbeat_config=HeartbeatRuntimeConfig(
            path=args.heartbeat_path,
            bind_host=args.host,
            port=args.port,
            interval_seconds=args.heartbeat_interval,
        ),
    )
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


def _dispatch_action(service: MachinePresenceService, args: argparse.Namespace) -> MachineAction:
    machine_id = args.machine_id
    if args.command == "status":
        return service.get_status(machine_id)
    if args.command == "probe":
        return service.probe(machine_id)
    if args.command == "tailscale-status":
        return service.tailscale_status(machine_id)
    if args.command == "power-on":
        return service.power_on(machine_id, confirmed=getattr(args, "confirm", False))
    if args.command == "power-off":
        return service.power_off(machine_id)
    if args.command == "reboot":
        return service.reboot(machine_id)
    if args.command == "open":
        return service.open_remote_session(machine_id, profile_id=getattr(args, "profile", None))
    if args.command == "screenshot":
        return service.capture_screen(machine_id)
    raise DomainValidationError(f"Unknown command: {args.command}")


def _print_action(action: MachineAction) -> None:
    print(f"{action.status.value}\t{action.action_type.value}\t{action.summary}")
    if action.result:
        print(json.dumps(action.result, sort_keys=True))


def _print_error(error: Exception) -> None:
    print(f"Error: {error}", file=sys.stderr)
