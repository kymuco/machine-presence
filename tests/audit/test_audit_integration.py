from __future__ import annotations

import subprocess
import sys

from machine_presence.adapters import AdapterBundle, AdapterRegistry, MockPowerController
from machine_presence.audit import AuditWriteError, InMemoryAuditSink
from machine_presence.core import Capabilities, MachineEndpoint, MachineRegistry, ResultStatus
from machine_presence.runtime import MachinePresenceService


def test_service_writes_audit_event_for_each_action() -> None:
    audit_sink = InMemoryAuditSink()
    service = _service(audit_sink)

    action = service.get_status("home_pc")

    assert action.status is ResultStatus.SUCCESS
    assert len(audit_sink.events) == 1
    event = audit_sink.events[0]
    assert event.machine_id == "home_pc"
    assert event.action_type.value == "status"
    assert event.result_status is ResultStatus.SUCCESS
    assert event.adapter_kind is None


def test_service_returns_failed_action_when_audit_write_fails() -> None:
    service = _service(FailingAuditSink())

    action = service.get_status("home_pc")

    assert action.status is ResultStatus.FAILED
    assert "audit_error" in action.result
    assert "Audit log write failed" in action.summary


def test_cli_action_writes_audit_and_audit_command_reads_it(tmp_path) -> None:
    audit_log = tmp_path / "audit.jsonl"

    action_result = subprocess.run(
        [
            sys.executable,
            "-m",
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "--audit-log",
            str(audit_log),
            "status",
            "home_pc",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    audit_result = subprocess.run(
        [
            sys.executable,
            "-m",
            "machine_presence",
            "--config",
            "examples/machine_presence.toml",
            "--audit-log",
            str(audit_log),
            "audit",
            "--limit",
            "5",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "success\tstatus" in action_result.stdout
    assert "home_pc\tstatus\tsuccess" in audit_result.stdout


class FailingAuditSink:
    def write(self, event) -> None:
        raise AuditWriteError("disk full")

    def read_recent(self, limit: int = 20) -> list:
        return []


def _service(audit_sink) -> MachinePresenceService:
    machine = MachineEndpoint(
        id="home_pc",
        name="Home PC",
        capabilities=Capabilities(power_control=True),
    )
    return MachinePresenceService(
        MachineRegistry([machine]),
        AdapterRegistry(
            {
                "home_pc": AdapterBundle(
                    power=MockPowerController(initial_state="power_off"),
                )
            }
        ),
        audit_sink=audit_sink,
    )
