from __future__ import annotations

import pytest

from machine_presence.server.auth import resolve_control_token, validate_serve_security


def test_open_bind_requires_control_token() -> None:
    with pytest.raises(ValueError, match="Control token is required"):
        validate_serve_security("0.0.0.0", None)


def test_local_bind_does_not_require_control_token() -> None:
    validate_serve_security("127.0.0.1", None)


def test_localhost_name_requires_token() -> None:
    with pytest.raises(ValueError, match="Control token is required"):
        validate_serve_security("localhost", None)


def test_open_bind_allows_explicit_control_token() -> None:
    validate_serve_security("0.0.0.0", "dev-token")


def test_resolve_control_token_prefers_cli_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MACHINE_PRESENCE_CONTROL_TOKEN", "env-token")

    assert resolve_control_token("cli-token") == "cli-token"


def test_resolve_control_token_uses_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MACHINE_PRESENCE_CONTROL_TOKEN", "env-token")

    assert resolve_control_token(None) == "env-token"
