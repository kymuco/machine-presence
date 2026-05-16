from __future__ import annotations

import hashlib
import hmac
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Header, HTTPException, status

from machine_presence.server.tokens import generate_control_token, read_control_token_file

CONTROL_TOKEN_ENV = "MACHINE_PRESENCE_CONTROL_TOKEN"
LOCAL_HOST = "127.0.0.1"
WILDCARD_BIND_HOSTS = {"0.0.0.0", "::", "[::]"}
DEFAULT_AUTH_MAX_FAILURES = 5
DEFAULT_AUTH_FAILURE_WINDOW_SECONDS = 60.0
DEFAULT_AUTH_LOCKOUT_SECONDS = 60.0
DEFAULT_SESSION_TTL_SECONDS = 30 * 60

_GENERIC_AUTH_DETAIL = "Authentication failed."


@dataclass(frozen=True, slots=True)
class AuthConfig:
    token_hash: str | None = None

    @classmethod
    def from_token(cls, token: str | None) -> AuthConfig:
        return cls(token_hash=_hash_token(token) if token else None)

    @property
    def enabled(self) -> bool:
        return self.token_hash is not None

    def verify(self, token: str) -> bool:
        if self.token_hash is None:
            return False
        return hmac.compare_digest(self.token_hash, _hash_token(token))


@dataclass(frozen=True, slots=True)
class AuthSessionToken:
    session_token: str = field(repr=False)
    expires_at: datetime
    expires_in_seconds: int

    def to_dict(self) -> dict[str, str | int]:
        return {
            "token_type": "Bearer",
            "session_token": self.session_token,
            "expires_at": self.expires_at.isoformat(),
            "expires_in_seconds": self.expires_in_seconds,
        }


@dataclass(slots=True)
class SessionTokenStore:
    ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS
    clock: Callable[[], float] = time.time
    token_factory: Callable[[], str] = lambda: generate_control_token()
    _tokens: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.ttl_seconds <= 0:
            raise ValueError("session ttl must be positive")

    def issue(self) -> AuthSessionToken:
        now = self._now()
        self._prune_expired(now)
        session_token = self.token_factory().strip()
        if not session_token:
            raise ValueError("session token factory returned an empty token")
        expires_at_seconds = now + self.ttl_seconds
        self._tokens[_hash_token(session_token)] = expires_at_seconds
        return AuthSessionToken(
            session_token=session_token,
            expires_at=datetime.fromtimestamp(expires_at_seconds, UTC),
            expires_in_seconds=self.ttl_seconds,
        )

    def verify(self, token: str) -> bool:
        if not token:
            return False
        now = self._now()
        self._prune_expired(now)
        token_hash = _hash_token(token)
        expires_at_seconds = self._tokens.get(token_hash)
        if expires_at_seconds is None:
            return False
        if expires_at_seconds <= now:
            self._tokens.pop(token_hash, None)
            return False
        return True

    def _prune_expired(self, now: float) -> None:
        expired = [
            token_hash
            for token_hash, expires_at_seconds in self._tokens.items()
            if expires_at_seconds <= now
        ]
        for token_hash in expired:
            self._tokens.pop(token_hash, None)

    def _now(self) -> float:
        return float(self.clock())


@dataclass(slots=True)
class FailedAuthRateLimiter:
    max_failures: int = DEFAULT_AUTH_MAX_FAILURES
    window_seconds: float = DEFAULT_AUTH_FAILURE_WINDOW_SECONDS
    lockout_seconds: float = DEFAULT_AUTH_LOCKOUT_SECONDS
    clock: Callable[[], float] = time.monotonic
    _failures: dict[str, list[float]] = field(default_factory=dict)
    _locked_until: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.max_failures < 1:
            raise ValueError("max_failures must be positive")
        if self.window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        if self.lockout_seconds <= 0:
            raise ValueError("lockout_seconds must be positive")

    def is_limited(self, key: str) -> bool:
        now = self._now()
        locked_until = self._locked_until.get(key)
        if locked_until is None:
            return False
        if locked_until <= now:
            self._locked_until.pop(key, None)
            self._failures.pop(key, None)
            return False
        return True

    def record_failure(self, key: str) -> None:
        now = self._now()
        cutoff = now - self.window_seconds
        failures = [failure for failure in self._failures.get(key, []) if failure >= cutoff]
        failures.append(now)
        if len(failures) >= self.max_failures:
            self._locked_until[key] = now + self.lockout_seconds
        self._failures[key] = failures

    def record_success(self, key: str) -> None:
        self._failures.pop(key, None)
        self._locked_until.pop(key, None)

    def _now(self) -> float:
        return float(self.clock())


def resolve_control_token(
    cli_token: str | None,
    token_file: str | Path | None = None,
) -> str | None:
    if cli_token:
        return cli_token
    if token_file is not None:
        return read_control_token_file(token_file)
    env_token = os.getenv(CONTROL_TOKEN_ENV)
    return env_token if env_token else None


def validate_serve_security(
    host: str,
    token: str | None,
    *,
    allow_public_bind: bool = False,
) -> None:
    if host == LOCAL_HOST:
        return
    if not token:
        raise ValueError(
            "Control token is required when binding outside 127.0.0.1. "
            f"Set {CONTROL_TOKEN_ENV}, pass --token, or pass --token-file."
        )
    if is_wildcard_bind(host) and not allow_public_bind:
        raise ValueError(
            "Binding to 0.0.0.0 listens on every network interface. "
            "Use a specific Tailscale/LAN IP when possible, or pass "
            "--allow-public-bind to acknowledge this fallback."
        )


def require_bearer_token(
    auth_config: AuthConfig,
    *,
    authorization: str | None = Header(default=None),
    client_id: str = "unknown",
    rate_limiter: FailedAuthRateLimiter | None = None,
    session_store: SessionTokenStore | None = None,
) -> None:
    if not auth_config.enabled:
        return

    if rate_limiter is not None and rate_limiter.is_limited(client_id):
        raise _auth_error(status.HTTP_429_TOO_MANY_REQUESTS)

    token = _extract_bearer_token(authorization)
    if token is None or not _verify_any_bearer_token(auth_config, session_store, token):
        if rate_limiter is not None:
            rate_limiter.record_failure(client_id)
        raise _auth_error(status.HTTP_401_UNAUTHORIZED)

    if rate_limiter is not None:
        rate_limiter.record_success(client_id)


def security_status(
    *,
    auth_config: AuthConfig,
    bind_host: str,
    audit_enabled: bool,
    session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
) -> dict[str, bool | int | str]:
    return {
        "auth_enabled": auth_config.enabled,
        "bind_host": bind_host,
        "public_bind": is_public_bind(bind_host),
        "wildcard_bind": is_wildcard_bind(bind_host),
        "token_required": bind_host != LOCAL_HOST,
        "audit_enabled": audit_enabled,
        "session_tokens_enabled": auth_config.enabled,
        "session_ttl_seconds": session_ttl_seconds,
    }


def is_public_bind(host: str) -> bool:
    normalized = host.strip().lower()
    if normalized in {LOCAL_HOST, "localhost", "::1", "[::1]"}:
        return False
    if normalized.startswith("127."):
        return False
    return True


def is_wildcard_bind(host: str) -> bool:
    return host.strip().lower() in WILDCARD_BIND_HOSTS


def _hash_token(token: str) -> str:
    return "sha256:" + hashlib.sha256(token.encode("utf-8")).hexdigest()


def _verify_any_bearer_token(
    auth_config: AuthConfig,
    session_store: SessionTokenStore | None,
    token: str,
) -> bool:
    if auth_config.verify(token):
        return True
    return session_store is not None and session_store.verify(token)


def _extract_bearer_token(authorization: str | None) -> str | None:
    if authorization is None:
        return None
    prefix = "Bearer "
    if not authorization.startswith(prefix):
        return None
    token = authorization[len(prefix) :].strip()
    return token if token else None


def _auth_error(status_code: int) -> HTTPException:
    return HTTPException(status_code=status_code, detail=_GENERIC_AUTH_DETAIL)
