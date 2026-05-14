from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from machine_presence.runtime import HeartbeatRuntimeConfig, HeartbeatWriter, read_heartbeat_status


def test_heartbeat_writer_creates_marker_file(tmp_path) -> None:
    path = tmp_path / "state" / "heartbeat.json"
    now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    monotonic_values = iter([100.0, 112.5])
    writer = HeartbeatWriter(
        path=path,
        bind_host="127.0.0.1",
        port=8765,
        clock=lambda: now,
        monotonic_clock=lambda: next(monotonic_values),
        hostname_reader=lambda: "dev-host",
        process_id_reader=lambda: 1234,
        version="0.test",
    )

    payload = writer.write()
    data = json.loads(path.read_text(encoding="utf-8"))

    assert payload.uptime_seconds == 12.5
    assert data == {
        "bind_host": "127.0.0.1",
        "hostname": "dev-host",
        "port": 8765,
        "process_id": 1234,
        "timestamp": "2026-01-02T03:04:05Z",
        "uptime_seconds": 12.5,
        "version": "0.test",
    }


def test_read_heartbeat_status_uses_injected_clock(tmp_path) -> None:
    path = tmp_path / "heartbeat.json"
    timestamp = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    path.write_text(
        json.dumps(
            {
                "bind_host": "0.0.0.0",
                "hostname": "dev-host",
                "port": 8765,
                "process_id": 1234,
                "timestamp": "2026-01-02T03:04:05Z",
                "uptime_seconds": 15.0,
                "version": "0.test",
            }
        ),
        encoding="utf-8",
    )

    online = read_heartbeat_status(
        path,
        clock=lambda: timestamp + timedelta(seconds=5),
        stale_after_seconds=10,
        offline_after_seconds=30,
    )
    degraded = read_heartbeat_status(
        path,
        clock=lambda: timestamp + timedelta(seconds=20),
        stale_after_seconds=10,
        offline_after_seconds=30,
    )
    offline = read_heartbeat_status(
        path,
        clock=lambda: timestamp + timedelta(seconds=40),
        stale_after_seconds=10,
        offline_after_seconds=30,
    )

    assert online.status == "online"
    assert online.age_seconds == 5
    assert online.heartbeat is not None
    assert online.heartbeat.bind_host == "0.0.0.0"
    assert degraded.status == "degraded"
    assert degraded.age_seconds == 20
    assert offline.status == "offline"
    assert offline.age_seconds == 40


def test_read_heartbeat_status_reports_missing_and_invalid_files(tmp_path) -> None:
    missing = read_heartbeat_status(tmp_path / "missing.json")
    invalid_path = tmp_path / "heartbeat.json"
    invalid_path.write_text("not json", encoding="utf-8")

    invalid = read_heartbeat_status(invalid_path)

    assert missing.status == "offline"
    assert "No local Machine Presence heartbeat file" in missing.summary
    assert invalid.status == "degraded"
    assert "unreadable" in invalid.summary
    assert invalid.message is not None


def test_heartbeat_runtime_config_validates_values(tmp_path) -> None:
    config = HeartbeatRuntimeConfig(
        path=tmp_path / "heartbeat.json",
        bind_host="127.0.0.1",
        port=8765,
        interval_seconds=1.0,
    )

    assert config.path == tmp_path / "heartbeat.json"
    assert config.bind_host == "127.0.0.1"
