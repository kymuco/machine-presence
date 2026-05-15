from __future__ import annotations

import uvicorn

from machine_presence.cli import main


def test_cli_serve_rejects_open_bind_without_token() -> None:
    exit_code = main(
        [
            "serve",
            "--config",
            "examples/machine_presence.toml",
            "--host",
            "0.0.0.0",
        ]
    )

    assert exit_code == 2


def test_cli_serve_warns_when_open_bind_has_token(monkeypatch, capsys) -> None:
    def fake_run(*args, **kwargs) -> None:
        return None

    monkeypatch.setattr(uvicorn, "run", fake_run)

    exit_code = main(
        [
            "serve",
            "--config",
            "examples/machine_presence.toml",
            "--host",
            "0.0.0.0",
            "--port",
            "8765",
            "--token",
            "dev-token",
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Security warning" in captured.err
    assert "dev-token" not in captured.err


def test_cli_serve_accepts_token_file(monkeypatch, tmp_path, capsys) -> None:
    token_path = tmp_path / "control-token.txt"
    token_path.write_text("file-token\n", encoding="utf-8")

    def fake_run(*args, **kwargs) -> None:
        return None

    monkeypatch.setattr(uvicorn, "run", fake_run)

    exit_code = main(
        [
            "serve",
            "--config",
            "examples/machine_presence.toml",
            "--host",
            "0.0.0.0",
            "--port",
            "8765",
            "--token-file",
            str(token_path),
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Security warning" in captured.err
    assert "file-token" not in captured.err


def test_cli_serve_rejects_missing_token_file(tmp_path, capsys) -> None:
    exit_code = main(
        [
            "serve",
            "--config",
            "examples/machine_presence.toml",
            "--host",
            "0.0.0.0",
            "--token-file",
            str(tmp_path / "missing-token.txt"),
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 2
    assert "Could not read control token file" in captured.err
