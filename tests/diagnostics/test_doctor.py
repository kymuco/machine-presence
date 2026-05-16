from __future__ import annotations

from machine_presence.diagnostics import NetworkInfo, PortCheck, run_connectivity_doctor


def test_doctor_reports_config_security_and_recommendations(tmp_path) -> None:
    config_path = _write_config(tmp_path)
    token_path = tmp_path / "control-token.txt"
    token_path.write_text("secret-token\n", encoding="utf-8")
    network = NetworkInfo(
        hostname="home-pc",
        lan_ipv4=("192.168.1.10",),
        tailscale_ipv4=("192.0.2.10",),
        tailscale_available=True,
    )

    report = run_connectivity_doctor(
        config_path=config_path,
        host="0.0.0.0",
        port=8765,
        token_file=token_path,
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=network,
        port_checker=lambda host, port: PortCheck(True),
    )

    checks = {check.name: check for check in report.checks}
    assert report.status == "warning"
    assert checks["config"].status == "ok"
    assert checks["remote_profiles"].status == "warning"
    assert checks["phone_control_profile"].status == "ok"
    assert checks["security"].status == "ok"
    assert checks["token_hygiene"].status == "warning"
    assert checks["token_hygiene"].details["token_source"] == "file"
    assert checks["token_hygiene"].details["token_strength"] == "weak_or_placeholder"
    assert checks["bind_host"].status == "warning"
    assert "High-risk wildcard bind" in checks["bind_host"].summary
    assert checks["bind_host"].details["severity"] == "high"
    assert checks["bind_host"].details["wildcard_bind"] is True
    assert checks["bind_host"].details["requires_allow_public_bind"] is True
    assert checks["bind_host"].details["recommended_bind_host"] == "192.0.2.10"
    assert "machine_presence serve" in checks["bind_host"].recommendations[0]
    assert "--host 192.0.2.10" in checks["bind_host"].recommendations[0]
    assert "--allow-public-bind" in checks["bind_host"].recommendations[1]
    assert checks["audit"].status == "ok"
    assert checks["heartbeat"].status == "warning"
    assert "machine_presence serve" in checks["heartbeat"].recommendations[0]
    assert checks["tailscale"].status == "ok"


def test_doctor_fails_open_bind_without_token(tmp_path) -> None:
    config_path = _write_config(tmp_path)
    network = NetworkInfo(
        hostname="home-pc",
        lan_ipv4=("192.168.1.10",),
        tailscale_ipv4=(),
        tailscale_available=False,
    )

    report = run_connectivity_doctor(
        config_path=config_path,
        host="0.0.0.0",
        port=8765,
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=network,
        port_checker=lambda host, port: PortCheck(True),
    )

    checks = {check.name: check for check in report.checks}
    assert report.status == "failed"
    assert checks["security"].status == "failed"
    assert "Control token is required" in checks["security"].summary
    assert checks["token_hygiene"].status == "failed"
    assert checks["security"].recommendations[0].startswith(
        "machine_presence token generate --output"
    )
    assert "--token-file" in checks["security"].recommendations[1]


def test_doctor_reports_unavailable_port_as_warning(tmp_path) -> None:
    config_path = _write_config(tmp_path)
    network = NetworkInfo(
        hostname="home-pc",
        lan_ipv4=("192.168.1.10",),
        tailscale_ipv4=("192.0.2.10",),
        tailscale_available=True,
    )

    report = run_connectivity_doctor(
        config_path=config_path,
        host="192.0.2.10",
        port=8765,
        token="secret-token",
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=network,
        port_checker=lambda host, port: PortCheck(False, "address already in use"),
    )

    checks = {check.name: check for check in report.checks}
    assert report.status == "warning"
    assert checks["port"].status == "warning"
    assert "address already in use" in checks["port"].summary
    assert "try another port such as 8766" in checks["port"].recommendations[0]


def test_doctor_reports_remote_session_machine_without_profiles(tmp_path) -> None:
    config_path = _write_config(
        tmp_path,
        capabilities='["health_probe", "remote_session", "audit_log"]',
    )

    report = run_connectivity_doctor(
        config_path=config_path,
        host="127.0.0.1",
        port=8765,
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=("192.0.2.10",),
            tailscale_available=True,
        ),
        port_checker=lambda host, port: PortCheck(True),
    )

    checks = {check.name: check for check in report.checks}
    assert checks["remote_profiles"].status == "warning"
    assert checks["remote_profiles"].details == {"machines_without_profiles": ["current_pc"]}
    assert "[machines.current_pc.remote_profiles.web_ui]" in (
        checks["remote_profiles"].recommendations[0]
    )


def test_doctor_reports_chrome_remote_desktop_profile(tmp_path) -> None:
    config_path = _write_config(
        tmp_path,
        capabilities='["health_probe", "remote_session", "audit_log"]',
        metadata='phone_control_flow = "Phone -> Chrome Remote Desktop"\n',
        profiles="""
[machines.current_pc.remote_profiles.chrome_remote_desktop]
type = "instruction"
label = "Chrome Remote Desktop"
instruction = "Open Chrome Remote Desktop on your phone."
""",
    )

    report = run_connectivity_doctor(
        config_path=config_path,
        host="127.0.0.1",
        port=8765,
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=("192.0.2.10",),
            tailscale_available=True,
        ),
        port_checker=lambda host, port: PortCheck(True),
    )

    checks = {check.name: check for check in report.checks}
    assert checks["remote_profiles"].status == "ok"
    assert checks["phone_control_profile"].status == "ok"
    assert checks["phone_control_profile"].details["found_profiles"] == {
        "current_pc": ["chrome_remote_desktop"]
    }


def test_doctor_warns_when_chrome_flow_has_no_matching_profile(tmp_path) -> None:
    config_path = _write_config(
        tmp_path,
        capabilities='["health_probe", "remote_session", "audit_log"]',
        metadata='phone_control_flow = "Phone -> Chrome Remote Desktop"\n',
        profiles="""
[machines.current_pc.remote_profiles.web_ui]
type = "url"
label = "Machine Presence Web UI"
url = "http://home-pc:8765"
""",
    )

    report = run_connectivity_doctor(
        config_path=config_path,
        host="127.0.0.1",
        port=8765,
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=("192.0.2.10",),
            tailscale_available=True,
        ),
        port_checker=lambda host, port: PortCheck(True),
    )

    checks = {check.name: check for check in report.checks}
    assert checks["remote_profiles"].status == "ok"
    assert checks["phone_control_profile"].status == "warning"
    assert checks["phone_control_profile"].details[
        "machines_without_chrome_remote_desktop"
    ] == ["current_pc"]
    assert "[machines.current_pc.remote_profiles.chrome_remote_desktop]" in (
        checks["phone_control_profile"].recommendations[0]
    )


def test_doctor_serializes_recommendations(tmp_path) -> None:
    config_path = _write_config(tmp_path)

    report = run_connectivity_doctor(
        config_path=config_path,
        host="0.0.0.0",
        port=8765,
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=(),
            tailscale_available=False,
        ),
        port_checker=lambda host, port: PortCheck(True),
    )

    data = report.to_dict()
    security = next(check for check in data["checks"] if check["name"] == "security")

    assert "recommendations" in security
    assert security["recommendations"][0].startswith("machine_presence token generate")


def test_doctor_warns_for_direct_cli_token_without_leaking_secret(tmp_path) -> None:
    config_path = _write_config(tmp_path)
    raw_token = "this-is-a-long-enough-token-value-for-tests"

    report = run_connectivity_doctor(
        config_path=config_path,
        host="192.0.2.10",
        port=8765,
        token=raw_token,
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=("192.0.2.10",),
            tailscale_available=True,
        ),
        port_checker=lambda host, port: PortCheck(True),
    )

    checks = {check.name: check for check in report.checks}
    assert checks["token_hygiene"].status == "warning"
    assert checks["token_hygiene"].details["token_source"] == "cli"
    assert checks["token_hygiene"].details["token_strength"] == "recommended"
    assert "--token-file" in checks["token_hygiene"].recommendations[0]
    assert raw_token not in str(report.to_dict())


def test_doctor_accepts_strong_token_file_for_non_local_bind(tmp_path) -> None:
    config_path = _write_config(tmp_path)
    token_path = tmp_path / "control-token.txt"
    token_path.write_text("x" * 40 + "\n", encoding="utf-8")

    report = run_connectivity_doctor(
        config_path=config_path,
        host="192.0.2.10",
        port=8765,
        token_file=token_path,
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=("192.0.2.10",),
            tailscale_available=True,
        ),
        port_checker=lambda host, port: PortCheck(True),
    )

    checks = {check.name: check for check in report.checks}
    assert checks["security"].status == "ok"
    assert checks["token_hygiene"].status == "ok"
    assert checks["token_hygiene"].details["token_source"] == "file"
    assert checks["token_hygiene"].details["token_strength"] == "recommended"


def test_doctor_does_not_require_token_for_local_bind(tmp_path) -> None:
    config_path = _write_config(tmp_path)

    report = run_connectivity_doctor(
        config_path=config_path,
        host="127.0.0.1",
        port=8765,
        heartbeat_path=tmp_path / "heartbeat.json",
        network_info=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=(),
            tailscale_available=False,
        ),
        port_checker=lambda host, port: PortCheck(True),
    )

    checks = {check.name: check for check in report.checks}
    assert checks["security"].status == "ok"
    assert checks["token_hygiene"].status == "ok"
    assert checks["token_hygiene"].summary == "No control token is required for local-only bind."


def _write_config(
    tmp_path,
    *,
    capabilities: str = '["health_probe", "audit_log"]',
    metadata: str = "",
    profiles: str = "",
) -> str:
    audit_path = (tmp_path / "audit.jsonl").as_posix()
    config_path = tmp_path / "machine_presence.toml"
    config_path.write_text(
        f"""
[audit]
path = "{audit_path}"

[machines.current_pc]
name = "Current PC"
tags = ["local"]
capabilities = {capabilities}

[machines.current_pc.adapters.health]
kind = "mock"
reachable = true
{profiles}

[machines.current_pc.metadata]
{metadata}
""".strip(),
        encoding="utf-8",
    )
    return str(config_path)
