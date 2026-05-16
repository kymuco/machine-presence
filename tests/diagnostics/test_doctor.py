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
    assert checks["bind_host"].status == "warning"
    assert checks["bind_host"].details["recommended_bind_host"] == "192.0.2.10"
    assert checks["audit"].status == "ok"
    assert checks["heartbeat"].status == "warning"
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
