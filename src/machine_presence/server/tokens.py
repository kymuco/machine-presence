from __future__ import annotations

import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CONTROL_TOKEN_BYTES = 32
DEFAULT_CONTROL_TOKEN_PATH = Path(".machine_presence") / "control-token.txt"


@dataclass(frozen=True, slots=True)
class ControlTokenRotationResult:
    token_file_path: Path
    backup_file_path: Path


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
    token = _validate_control_token(token)

    token_path = Path(path)
    if token_path.exists() and not overwrite:
        raise ValueError(f"Control token file already exists: {token_path}")

    try:
        _write_token_file(token_path, token)
    except OSError as exc:
        raise ValueError(f"Could not write control token file {token_path}: {exc}") from exc
    return token_path


def rotate_control_token_file(
    path: str | Path,
    *,
    backup_path: str | Path | None = None,
    nbytes: int = DEFAULT_CONTROL_TOKEN_BYTES,
    overwrite_backup: bool = False,
    token_factory=generate_control_token,
) -> ControlTokenRotationResult:
    token_path = Path(path)
    backup_file_path = Path(backup_path) if backup_path is not None else Path(f"{token_path}.bak")

    previous_token = read_control_token_file(token_path)
    if token_path.resolve() == backup_file_path.resolve():
        raise ValueError("Control token backup path must be different from the token file")
    if backup_file_path.exists() and not overwrite_backup:
        raise ValueError(
            f"Control token backup already exists: {backup_file_path}. "
            "Pass --force-backup to overwrite it."
        )

    new_token = _validate_control_token(token_factory(nbytes))
    if new_token == previous_token:
        raise ValueError("Generated control token matches the existing token; refusing rotation")

    try:
        _write_token_file(backup_file_path, previous_token)
        _write_token_file(token_path, new_token)
    except OSError as exc:
        raise ValueError(f"Could not rotate control token file {token_path}: {exc}") from exc

    return ControlTokenRotationResult(
        token_file_path=token_path,
        backup_file_path=backup_file_path,
    )


def _validate_control_token(token: str) -> str:
    if not isinstance(token, str) or not token.strip():
        raise ValueError("control token must be a non-empty string")
    return token.strip()


def _write_token_file(path: Path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as token_file:
            token_file.write(token.strip() + "\n")
            temp_path = Path(token_file.name)
        temp_path.replace(path)
        path.chmod(0o600)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink(missing_ok=True)
