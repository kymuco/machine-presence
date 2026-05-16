from __future__ import annotations

import tomllib
from pathlib import Path

import machine_presence
from machine_presence.adapters import AdapterRegistry
from machine_presence.audit import InMemoryAuditSink
from machine_presence.core import MachineEndpoint, MachineRegistry
from machine_presence.runtime import MachinePresenceService
from machine_presence.server import create_app

ROOT = Path(__file__).resolve().parents[2]


def test_project_metadata_matches_package_version() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]

    assert project["name"] == "machine-presence"
    assert project["version"] == machine_presence.__version__
    assert project["requires-python"] == ">=3.11"
    assert project["license"] == {"text": "Apache-2.0"}
    assert "License :: OSI Approved :: Apache Software License" in project["classifiers"]
    assert "fastapi>=0.115" in project["dependencies"]
    assert "uvicorn>=0.30" in project["dependencies"]


def test_console_script_uses_canonical_name_only() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    scripts = pyproject["project"]["scripts"]

    assert scripts == {"machine_presence": "machine_presence.cli:main"}
    assert "mp" not in scripts


def test_server_version_uses_package_version() -> None:
    service = MachinePresenceService(
        MachineRegistry([MachineEndpoint(id="current_pc", name="Current PC")]),
        AdapterRegistry({"current_pc": {}}),
        audit_sink=InMemoryAuditSink(),
    )

    app = create_app(service)

    assert app.version == machine_presence.__version__


def test_release_docs_are_present_and_point_to_happy_path() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    docs_index = (ROOT / "docs" / "README.ru.md").read_text(encoding="utf-8")
    checklist = (ROOT / "docs" / "14-mvp-release-checklist.ru.md").read_text(
        encoding="utf-8"
    )
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")

    assert "machine_presence init current-pc" in readme
    assert "docs/README.ru.md" in readme
    assert "docs/14-mvp-release-checklist.ru.md" in readme
    assert "Что работает сейчас" in docs_index
    assert "Что требует железа" in docs_index
    assert "## 0.1.0 - 2026-05-16" in changelog
    assert "machine_presence init current-pc" in checklist
    assert (
        "machine_presence --config examples/machine_presence.toml presence mock_server"
        in checklist
    )
    assert "python -m pip wheel . --no-deps -w dist-smoke" in checklist
    assert "dist-smoke/" in gitignore
    assert "Apache License" in license_text
    assert "Version 2.0, January 2004" in license_text


def test_ci_workflow_runs_release_gate() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert "ubuntu-latest" in workflow
    assert "windows-latest" in workflow
    assert '"3.11"' in workflow
    assert '"3.12"' in workflow
    assert 'python -m pip install -e ".[dev]"' in workflow
    assert "ruff check ." in workflow
    assert "pytest" in workflow
    assert "python -m pip wheel . --no-deps -w dist-smoke" in workflow
