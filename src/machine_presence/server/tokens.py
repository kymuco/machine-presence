from __future__ import annotations

import secrets
from pathlib import Path

DEFAULT_CONTROL_TOKEN_BYTES = 32
DEFAULT_CONTROL_TOKEN_PATH = Path(".machine_presence") / "control-token.txt"


def generate_control_token(nbytes: int = DEFAULT_CONTROL_TOKEN_BYTES) -> str:
    if isinstance(nbytes, bool) or not isinstance(nbytes, int):
        raise ValueError("token byte length must be an integer")
    if nbytes < 16:
        raise ValueError("token byte length must be at least 16")
    return secrets.token_urlsafe(nbytes)


def read_control_token_file(path: str | Path) -> str:
    token_path = Path(path)
    try:
        token = token_path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ValueError(f"Could not read control token file {token_path}: {exc}") from exc
    if not token:
        raise ValueError(f"Control token file is empty: {token_path}")
    return token


def write_control_token_file(
    path: str | Path,
    token: str,
    *,
    overwrite: bool = False,
) -> Path:
    if not isinstance(token, str) or not token.strip():
        raise ValueError("control token must be a non-empty string")

    token_path = Path(path)
    if token_path.exists() and not overwrite:
        raise ValueError(f"Control token file already exists: {token_path}")

    try:
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(token.strip() + "\n", encoding="utf-8")
        token_path.chmod(0o600)
    except OSError as exc:
        raise ValueError(f"Could not write control token file {token_path}: {exc}") from exc
    return token_path
