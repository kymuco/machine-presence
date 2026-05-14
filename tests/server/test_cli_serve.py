from __future__ import annotations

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
