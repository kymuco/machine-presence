"""Run the isolated browser presence regression suite."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest


def test_presence_observation_regressions(capsys: pytest.CaptureFixture[str]) -> None:
    node = shutil.which("node")
    if node is None:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("Node.js is required in CI for presence observation regressions")
        pytest.skip("Node.js is required for presence observation regressions")
    suite = Path(__file__).with_name("presence_observation.test.cjs")
    result = subprocess.run(
        [node, "--test", "--test-reporter=tap", str(suite)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for marker in ("# tests 5", "# pass 5", "# fail 0", "# skipped 0"):
        assert marker in result.stdout.splitlines(), result.stdout
    with capsys.disabled():
        print("PRESENCE_JS_REGRESSIONS_OK: 5/5")
