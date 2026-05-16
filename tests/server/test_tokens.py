from __future__ import annotations

import pytest

from machine_presence.server.tokens import (
    generate_control_token,
    read_control_token_file,
    rotate_control_token_file,
    write_control_token_file,
)


def test_generate_control_token_returns_url_safe_secret() -> None:
    token = generate_control_token(32)

    assert len(token) >= 32
    assert "\n" not in token
    assert " " not in token


def test_generate_control_token_rejects_short_length() -> None:
    with pytest.raises(ValueError, match="at least 16"):
        generate_control_token(8)


def test_token_file_round_trip(tmp_path) -> None:
    path = tmp_path / "control-token.txt"

    written = write_control_token_file(path, "secret-token")
    token = read_control_token_file(written)

    assert written == path
    assert token == "secret-token"
    assert path.read_text(encoding="utf-8") == "secret-token\n"


def test_token_file_does_not_overwrite_by_default(tmp_path) -> None:
    path = tmp_path / "control-token.txt"
    write_control_token_file(path, "first-token")

    with pytest.raises(ValueError, match="already exists"):
        write_control_token_file(path, "second-token")

    assert read_control_token_file(path) == "first-token"


def test_token_file_can_be_overwritten_explicitly(tmp_path) -> None:
    path = tmp_path / "control-token.txt"
    write_control_token_file(path, "first-token")
    write_control_token_file(path, "second-token", overwrite=True)

    assert read_control_token_file(path) == "second-token"


def test_empty_token_file_is_rejected(tmp_path) -> None:
    path = tmp_path / "control-token.txt"
    path.write_text("\n", encoding="utf-8")

    with pytest.raises(ValueError, match="empty"):
        read_control_token_file(path)


def test_rotate_control_token_file_writes_backup(tmp_path) -> None:
    path = tmp_path / "control-token.txt"
    write_control_token_file(path, "first-token")

    result = rotate_control_token_file(
        path,
        token_factory=lambda nbytes: "second-token",
    )

    assert result.token_file_path == path
    assert result.backup_file_path == tmp_path / "control-token.txt.bak"
    assert read_control_token_file(path) == "second-token"
    assert read_control_token_file(result.backup_file_path) == "first-token"


def test_rotate_control_token_file_requires_existing_token(tmp_path) -> None:
    path = tmp_path / "missing-token.txt"

    with pytest.raises(ValueError, match="Could not read control token file"):
        rotate_control_token_file(path, token_factory=lambda nbytes: "second-token")


def test_rotate_control_token_file_rejects_existing_backup_by_default(tmp_path) -> None:
    path = tmp_path / "control-token.txt"
    backup_path = tmp_path / "control-token.txt.bak"
    write_control_token_file(path, "first-token")
    write_control_token_file(backup_path, "older-backup")

    with pytest.raises(ValueError, match="backup already exists"):
        rotate_control_token_file(path, token_factory=lambda nbytes: "second-token")

    assert read_control_token_file(path) == "first-token"
    assert read_control_token_file(backup_path) == "older-backup"


def test_rotate_control_token_file_can_overwrite_backup_explicitly(tmp_path) -> None:
    path = tmp_path / "control-token.txt"
    backup_path = tmp_path / "control-token.txt.bak"
    write_control_token_file(path, "first-token")
    write_control_token_file(backup_path, "older-backup")

    rotate_control_token_file(
        path,
        token_factory=lambda nbytes: "second-token",
        overwrite_backup=True,
    )

    assert read_control_token_file(path) == "second-token"
    assert read_control_token_file(backup_path) == "first-token"


def test_rotate_control_token_file_rejects_same_generated_token(tmp_path) -> None:
    path = tmp_path / "control-token.txt"
    write_control_token_file(path, "same-token")

    with pytest.raises(ValueError, match="matches the existing token"):
        rotate_control_token_file(path, token_factory=lambda nbytes: "same-token")

    assert read_control_token_file(path) == "same-token"
    assert not (tmp_path / "control-token.txt.bak").exists()


def test_rotate_control_token_file_rejects_backup_path_matching_token_file(tmp_path) -> None:
    path = tmp_path / "control-token.txt"
    write_control_token_file(path, "first-token")

    with pytest.raises(ValueError, match="must be different"):
        rotate_control_token_file(
            path,
            backup_path=path,
            token_factory=lambda nbytes: "second-token",
            overwrite_backup=True,
        )

    assert read_control_token_file(path) == "first-token"
