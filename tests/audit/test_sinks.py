from __future__ import annotations

import json

from machine_presence.audit import AuditEvent, InMemoryAuditSink, JsonlAuditSink
from machine_presence.core import ActionType, ResultStatus, RiskLevel


def test_jsonl_audit_sink_appends_and_reads_recent_events(tmp_path) -> None:
    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditSink(path)

    first = _event(machine_id="home_pc", summary="first")
    second = _event(machine_id="mock_server", summary="second")
    sink.write(first)
    sink.write(second)

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["summary"] == "first"
    assert [event.summary for event in sink.read_recent(limit=1)] == ["second"]


def test_jsonl_audit_sink_missing_file_reads_empty_list(tmp_path) -> None:
    sink = JsonlAuditSink(tmp_path / "missing.jsonl")

    assert sink.read_recent() == []


def test_in_memory_audit_sink_stores_events() -> None:
    sink = InMemoryAuditSink()
    first = _event(machine_id="home_pc", summary="first")
    second = _event(machine_id="home_pc", summary="second")

    sink.write(first)
    sink.write(second)

    assert sink.read_recent(limit=1) == [second]
    assert sink.read_recent(limit=0) == []


def test_audit_event_redacts_secret_values() -> None:
    event = _event(
        machine_id="home_pc",
        summary="Open https://example.invalid/?token=secret-token&x=1 with Bearer raw-token",
    )

    assert "secret-token" not in event.summary
    assert "raw-token" not in event.summary
    assert "token=<redacted>" in event.summary
    assert "Bearer <redacted>" in event.summary


def _event(machine_id: str, summary: str) -> AuditEvent:
    return AuditEvent(
        machine_id=machine_id,
        action_type=ActionType.STATUS,
        requested_by="tester",
        risk_level=RiskLevel.NONE,
        requires_confirmation=False,
        confirmed=False,
        result_status=ResultStatus.SUCCESS,
        summary=summary,
        adapter_kind="mock",
    )
