"""Run the isolated browser presence regression suite when Node is available."""
from pathlib import Path
import shutil
import subprocess

import pytest


def test_presence_observation_regressions() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for presence observation regressions")
    suite = Path(__file__).with_name("presence_observation.test.cjs")
    result = subprocess.run(
        [node, "--test", str(suite)], capture_output=True, text=True, timeout=30, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
