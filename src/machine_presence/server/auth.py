from __future__ import annotations

import os
from dataclasses import dataclass

from fastapi import Header, HTTPException, status

CONTROL_TOKEN_ENV = "MACHINE_PRESENCE_CONTROL_TOKEN"
LOCAL_HOST = "127.0.0.1"


@dataclass(frozen=True, slots=True)
class AuthConfig:
    token: str | None = None

    @property
    def enabled(self) -> bool:
        return self.token is not None


def resolve_control_token(cli_token: str | None) -> str | None:
    if cli_token:
        return cli_token
    env_token = os.getenv(CONTROL_TOKEN_ENV)
    return env_token if env_token else None


def validate_serve_security(host: str, token: str | None) -> None:
    if host == LOCAL_HOST:
        return
    if not token:
        raise ValueError(
            "Control token is required when binding outside 127.0.0.1. "
            f"Set {CONTROL_TOKEN_ENV} or pass --token."
        )


def require_bearer_token(
    auth_config: AuthConfig,
    authorization: str | None = Header(default=None),
) -> None:
    if not auth_config.enabled:
        return
    expected = f"Bearer {auth_config.token}"
    if authorization != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid bearer token.",
        )
