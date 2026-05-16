from __future__ import annotations

import pytest
from fastapi import HTTPException

from machine_presence.server.auth import (
    AuthConfig,
    FailedAuthRateLimiter,
    SessionTokenStore,
    is_public_bind,
    is_wildcard_bind,
    require_bearer_token,
    resolve_control_token,
    validate_serve_security,
)


def test_open_bind_requires_control_token() -> None:
    with pytest.raises(ValueError, match="Control token is required"):
        validate_serve_security("0.0.0.0", None)


def test_local_bind_does_not_require_control_token() -> None:
    validate_serve_security("127.0.0.1", None)


def test_localhost_name_requires_token() -> None:
    with pytest.raises(ValueError, match="Control token is required"):
        validate_serve_security("localhost", None)

    assert is_public_bind("localhost") is False


def test_open_bind_allows_explicit_control_token() -> None:
    validate_serve_security("0.0.0.0", "dev-token", allow_public_bind=True)


def test_wildcard_bind_requires_explicit_allow_flag_even_with_token() -> None:
    with pytest.raises(ValueError, match="--allow-public-bind"):
        validate_serve_security("0.0.0.0", "dev-token")

    assert is_wildcard_bind("0.0.0.0") is True
    assert is_wildcard_bind("192.0.2.10") is False


def test_resolve_control_token_prefers_cli_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MACHINE_PRESENCE_CONTROL_TOKEN", "env-token")

    assert resolve_control_token("cli-token") == "cli-token"


def test_resolve_control_token_uses_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MACHINE_PRESENCE_CONTROL_TOKEN", "env-token")

    assert resolve_control_token(None) == "env-token"


def test_resolve_control_token_uses_token_file(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    token_path = tmp_path / "control-token.txt"
    token_path.write_text("file-token\n", encoding="utf-8")
    monkeypatch.setenv("MACHINE_PRESENCE_CONTROL_TOKEN", "env-token")

    assert resolve_control_token(None, token_path) == "file-token"


def test_resolve_control_token_prefers_cli_over_token_file(tmp_path) -> None:
    token_path = tmp_path / "control-token.txt"
    token_path.write_text("file-token\n", encoding="utf-8")

    assert resolve_control_token("cli-token", token_path) == "cli-token"


def test_auth_config_hashes_token_without_storing_raw_value() -> None:
    auth = AuthConfig.from_token("dev-token")

    assert auth.enabled is True
    assert auth.verify("dev-token") is True
    assert auth.verify("wrong-token") is False
    assert not hasattr(auth, "token")
    assert "dev-token" not in repr(auth)


def test_session_token_store_issues_verifies_and_expires_token() -> None:
    now = 100.0

    def clock() -> float:
        return now

    store = SessionTokenStore(
        ttl_seconds=60,
        clock=clock,
        token_factory=lambda: "session-secret",
    )

    session = store.issue()

    assert session.session_token == "session-secret"
    assert session.expires_in_seconds == 60
    assert session.expires_at.isoformat() == "1970-01-01T00:02:40+00:00"
    assert "session-secret" not in repr(session)
    assert store.verify("session-secret") is True
    assert store.verify("wrong-secret") is False

    now = 161.0
    assert store.verify("session-secret") is False


def test_require_bearer_token_accepts_unexpired_session_token() -> None:
    auth = AuthConfig.from_token("dev-token")
    store = SessionTokenStore(
        ttl_seconds=60,
        clock=lambda: 100.0,
        token_factory=lambda: "session-secret",
    )
    session = store.issue()

    require_bearer_token(
        auth,
        authorization=f"Bearer {session.session_token}",
        session_store=store,
    )


def test_failed_auth_rate_limiter_blocks_repeated_failures() -> None:
    now = 100.0

    def clock() -> float:
        return now

    auth = AuthConfig.from_token("dev-token")
    limiter = FailedAuthRateLimiter(
        max_failures=2,
        window_seconds=60,
        lockout_seconds=30,
        clock=clock,
    )

    with pytest.raises(HTTPException) as first:
        require_bearer_token(
            auth,
            authorization="Bearer wrong-token",
            client_id="phone",
            rate_limiter=limiter,
        )
    with pytest.raises(HTTPException) as second:
        require_bearer_token(
            auth,
            authorization="Bearer wrong-token",
            client_id="phone",
            rate_limiter=limiter,
        )
    with pytest.raises(HTTPException) as limited:
        require_bearer_token(
            auth,
            authorization="Bearer dev-token",
            client_id="phone",
            rate_limiter=limiter,
        )

    assert first.value.status_code == 401
    assert second.value.status_code == 401
    assert limited.value.status_code == 429
    assert first.value.detail == "Authentication failed."
    assert limited.value.detail == "Authentication failed."

    now = 131.0
    require_bearer_token(
        auth,
        authorization="Bearer dev-token",
        client_id="phone",
        rate_limiter=limiter,
    )
