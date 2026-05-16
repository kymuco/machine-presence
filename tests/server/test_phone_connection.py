from __future__ import annotations

import pytest

from machine_presence.diagnostics import NetworkInfo
from machine_presence.server.phone import build_phone_connection_info
from machine_presence.server.qr import qr_svg_for_text


def test_build_phone_connection_prefers_tailscale_for_wildcard_bind() -> None:
    info = build_phone_connection_info(
        bind_host="0.0.0.0",
        port=8765,
        network=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=("192.0.2.10",),
            tailscale_available=True,
        ),
    )

    assert info.phone_ready is True
    assert info.best_path == "tailscale"
    assert info.best_url == "http://192.0.2.10:8765/"
    assert info.candidates[0].recommended is True
    assert info.candidates[1].kind == "lan"
    assert info.qr_svg is not None


def test_build_phone_connection_reports_specific_lan_bind() -> None:
    info = build_phone_connection_info(
        bind_host="192.168.1.10",
        port=8765,
        network=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=(),
            tailscale_available=False,
        ),
    )

    assert info.phone_ready is True
    assert info.best_path == "lan"
    assert info.best_path_label == "LAN"
    assert info.best_url == "http://192.168.1.10:8765/"


def test_build_phone_connection_reports_local_only_bind_without_qr() -> None:
    info = build_phone_connection_info(
        bind_host="127.0.0.1",
        port=8765,
        network=NetworkInfo(
            hostname="home-pc",
            lan_ipv4=("192.168.1.10",),
            tailscale_ipv4=("192.0.2.10",),
            tailscale_available=True,
        ),
    )

    assert info.phone_ready is False
    assert info.best_path == "local_only"
    assert info.best_url is None
    assert info.qr_svg is None


def test_qr_svg_for_text_generates_inline_svg() -> None:
    svg = qr_svg_for_text("http://192.0.2.10:8765/")

    assert svg.startswith("<svg")
    assert 'role="img"' in svg
    assert "<path" in svg
    assert "Phone URL QR code" in svg


def test_qr_svg_for_text_rejects_oversized_text() -> None:
    with pytest.raises(ValueError, match="too long"):
        qr_svg_for_text("https://example.invalid/" + "x" * 200)
