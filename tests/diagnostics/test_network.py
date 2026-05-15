from __future__ import annotations

from machine_presence.diagnostics import CommandResult, NetworkInspector, collect_network_info


def test_network_info_prefers_tailscale_bind_host() -> None:
    def command_runner(command: list[str], timeout_seconds: float) -> CommandResult:
        assert command == ["tailscale", "ip", "-4"]
        assert timeout_seconds > 0
        return CommandResult(returncode=0, stdout="192.0.2.10\n", stderr="")

    inspector = NetworkInspector(
        hostname_reader=lambda: "home-pc",
        host_ipv4_reader=lambda hostname: (hostname, [], ["127.0.0.1", "192.168.1.10"]),
        default_ipv4_reader=lambda: "192.168.1.10",
        command_runner=command_runner,
    )

    info = collect_network_info(inspector)

    assert info.hostname == "home-pc"
    assert info.lan_ipv4 == ("192.168.1.10",)
    assert info.tailscale_ipv4 == ("192.0.2.10",)
    assert info.tailscale_available is True
    assert info.recommended_bind_host == "192.0.2.10"


def test_network_info_falls_back_to_lan_when_tailscale_missing() -> None:
    def command_runner(command: list[str], timeout_seconds: float) -> CommandResult:
        raise FileNotFoundError

    inspector = NetworkInspector(
        hostname_reader=lambda: "dev-host",
        host_ipv4_reader=lambda hostname: (hostname, [], []),
        default_ipv4_reader=lambda: "10.0.0.15",
        command_runner=command_runner,
    )

    info = collect_network_info(inspector)

    assert info.lan_ipv4 == ("10.0.0.15",)
    assert info.tailscale_ipv4 == ()
    assert info.tailscale_available is False
    assert "Tailscale CLI" in (info.tailscale_error or "")
    assert info.recommended_bind_host == "10.0.0.15"
