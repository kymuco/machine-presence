# Changelog

All notable changes to Machine Presence SDK are tracked here.

## Unreleased

No changes yet.

## 0.1.0 - 2026-05-16

### Added

- `src/` layout Python package `machine_presence` with CLI entrypoint `machine_presence`.
- Mock-first domain model for machines, capabilities, machine state, actions, risk levels, and results.
- TOML config loader, `MachineRegistry`, and examples.
- Deterministic mock adapters for power, health, remote sessions, KVM-style screen capture, and HID-style input.
- Runtime service with capability checks, confirmation policy, pending action lifecycle, and audit integration.
- Append-only JSONL audit log plus in-memory audit sink for tests.
- FastAPI HTTP API and static mobile-friendly web UI.
- Local software health adapter for the current PC.
- Read-only Tailscale status adapter.
- Remote session profiles for URL, RustDesk, RDP, VNC, SSH, and instruction flows.
- Local heartbeat marker and `agent-status` support.
- Safe autostart helpers for Windows Scheduled Tasks and Linux systemd user services.
- Phone-control security hardening: token hash in memory, public bind warnings, security status endpoint, and failed-auth rate limiting.
- Wake-on-LAN, generic HTTP power, TCP health probe, and HTTP health probe adapters.
- Current-PC mobile demo config and current-PC setup wizard.
- Network diagnostics and actionable `doctor` fix recommendations.
- Safe control-token rotation with backup via `machine_presence token rotate`.
- Short-lived UI session token issuing via `POST /api/auth/session`.
- Stricter wildcard bind handling: `serve --host 0.0.0.0` requires
  `--allow-public-bind`, doctor marks it high-risk, and UI shows a stronger
  security banner.
- Phone UX panel with live API connection status, best phone URL/path, and
  package-local QR SVG generation.
- Doctor token-hygiene checks that warn about direct `--token` use and
  short/placeholder control tokens without printing the raw secret.
- Unified Presence Status model, CLI/API endpoint, and mobile UI display with
  read-only evidence, confidence, and `last_seen`.
- Release hygiene docs index plus GitHub Actions CI for ruff, pytest, and wheel
  smoke checks on Linux and Windows.

### Security

- Real shutdown, reboot, KVM, HID, and power actions are not enabled by default.
- Open/non-local HTTP bind requires a control token.
- UI token is kept only in browser tab memory.
- Audit and logs redact common secret fields.

### Known limitations

- The MVP cannot power on a fully powered-off PC without Wake-on-LAN, smart plug, power board, or another out-of-band mechanism.
- The MVP cannot show BIOS/UEFI or send keyboard input before the OS starts without KVM-class hardware.
- Chrome Remote Desktop, RustDesk, RDP, and similar tools are exposed as profiles/instructions; Machine Presence does not authenticate or launch those clients for the user.
