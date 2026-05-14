# Machine Presence SDK

Machine Presence SDK is a standalone Python project for describing physical and
virtual machines, checking their state, safely controlling power through
adapters, opening remote sessions, running mock KVM/remote-control scenarios,
and keeping an audit log.

The project is designed as a portable core: it can be used from Python code,
through the `machine_presence` CLI, or as a foundation for future integrations
with Wake-on-LAN, Xiaomi board, JetKVM, Luckfox PicoKVM, PiKVM, RustDesk,
Tailscale, and RDP.

## MVP Status

The first MVP is intentionally mock-first. It must work without real hardware
and without access to powered-off computers. This keeps development safe on a
regular workstation: real `shutdown`, `reboot`, and power actions are not
performed in the MVP.

Real control of a powered-off PC is impossible without a suitable hardware or
network mechanism: Wake-on-LAN, external KVM, a managed power board, BMC/IPMI,
a smart plug, or another out-of-band channel. The SDK will prepare interfaces
for those adapters, but the first stage is limited to software/mock scenarios.

## Mock Adapters

The SDK includes deterministic mock adapters for power control, health probes,
remote sessions, and KVM-style screen/input flows. Mock adapters never perform
real OS, network, keyboard, mouse, shutdown, reboot, or hardware actions.
Dangerous mock actions such as `power_off`, `reboot`, `send_key`, and
`send_macro` return `pending_confirmation` by default.

## Python

The project requires Python 3.11 or newer. This is a careful baseline for the
SDK: Python 3.11 is already widely available on Windows, Linux, and macOS,
supports modern typing, and does not force users to move immediately to the
newest interpreter versions.

## Development Setup

```powershell
python -m pip install -e ".[dev]"
```

## Verification

```powershell
machine_presence --version
python -m machine_presence --version
machine_presence --config examples/machine_presence.toml machines
machine_presence --config examples/machine_presence.toml status home_pc
machine_presence --config examples/machine_presence.toml reboot home_pc
machine_presence --config examples/machine_presence.toml audit --limit 5
python -m machine_presence --config examples/machine_presence.toml status home_pc
pytest
ruff check .
```

Both version commands should print the `machine-presence` package version.
Runtime actions append audit events to `.machine_presence/audit.jsonl` by default.
Use `--audit-log <path>` to write or read a different JSONL audit file.
