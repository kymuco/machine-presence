from __future__ import annotations

import subprocess
import sys

import machine_presence


def test_package_imports_and_has_version() -> None:
    assert machine_presence.__version__ == "0.1.0"


def test_module_version_command() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "machine_presence", "--version"],
        check=True,
        capture_output=True,
        text=True,
    )

    assert result.stdout.strip() == "machine-presence 0.1.0"
