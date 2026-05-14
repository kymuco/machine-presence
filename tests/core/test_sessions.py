from __future__ import annotations

import pytest

from machine_presence.core import (
    DomainValidationError,
    RemoteSessionProfile,
    RemoteSessionType,
    ResultStatus,
)


def test_url_profile_returns_browser_url_result() -> None:
    profile = RemoteSessionProfile(
        id="browser",
        type=RemoteSessionType.URL,
        label="Web dashboard",
        url="http://home-pc:8765",
    )

    action = profile.open_action("home_pc")

    assert action.status is ResultStatus.SUCCESS
    assert action.result["profile_id"] == "browser"
    assert action.result["url"] == "http://home-pc:8765"
    assert action.result["deep_link"] == "http://home-pc:8765"
    assert action.result["session"]["type"] == "url"


@pytest.mark.parametrize(
    ("profile", "expected_deep_link"),
    [
        (
            RemoteSessionProfile(
                id="rustdesk",
                type="rustdesk",
                label="RustDesk",
                target="123456789",
            ),
            "rustdesk://123456789",
        ),
        (
            RemoteSessionProfile(
                id="vnc",
                type="vnc",
                label="VNC",
                host="home-pc.tailnet-name.ts.net",
                port=5901,
            ),
            "vnc://home-pc.tailnet-name.ts.net:5901",
        ),
        (
            RemoteSessionProfile(
                id="ssh",
                type="ssh",
                label="SSH",
                host="home-pc.tailnet-name.ts.net",
                port=2222,
                username="dev",
            ),
            "ssh://dev@home-pc.tailnet-name.ts.net:2222",
        ),
    ],
)
def test_profiles_return_deep_links_where_available(
    profile: RemoteSessionProfile,
    expected_deep_link: str,
) -> None:
    result = profile.open_result()

    assert result["deep_link"] == expected_deep_link
    assert result["instruction"]


def test_rdp_profile_returns_structured_instruction_without_deep_link() -> None:
    profile = RemoteSessionProfile(
        id="rdp_tailscale",
        type="rdp",
        label="RDP via Tailscale",
        host="home-pc.tailnet-name.ts.net",
        port=3389,
    )

    result = profile.open_result()

    assert result["session"]["host"] == "home-pc.tailnet-name.ts.net"
    assert result["session"]["port"] == 3389
    assert "deep_link" not in result
    assert "RDP client" in result["instruction"]


def test_instruction_profile_requires_instruction() -> None:
    with pytest.raises(DomainValidationError, match="requires 'instruction'"):
        RemoteSessionProfile(id="note", type="instruction", label="Note")


def test_profile_rejects_invalid_port() -> None:
    with pytest.raises(DomainValidationError, match="port must be between"):
        RemoteSessionProfile(
            id="ssh",
            type="ssh",
            label="SSH",
            host="home-pc",
            port=70000,
        )
