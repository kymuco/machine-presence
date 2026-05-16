from __future__ import annotations

from fastapi.testclient import TestClient

from machine_presence.adapters import AdapterRegistry
from machine_presence.audit import InMemoryAuditSink
from machine_presence.core import MachineEndpoint, MachineRegistry
from machine_presence.runtime import MachinePresenceService
from machine_presence.server import create_app


def test_root_serves_mobile_web_panel() -> None:
    client = TestClient(create_app(_service(), token="dev-token"))

    response = client.get("/")

    assert response.status_code == 200
    assert "Machine Control" in response.text
    assert "UI Session" in response.text
    assert "Phone Connection" in response.text
    assert "/static/app.js" in response.text
    assert 'id="tokenInput"' in response.text
    assert 'id="phoneQr"' in response.text
    assert 'id="securityBanner"' in response.text
    assert 'id="autoRefreshToggle"' in response.text
    assert 'id="agentSummary"' in response.text
    assert 'id="copyPanelUrlButton"' in response.text
    assert 'data-field="presence-summary"' in response.text
    assert 'data-field="presence"' in response.text


def test_static_assets_are_served() -> None:
    client = TestClient(create_app(_service(), token="dev-token"))

    script = client.get("/static/app.js")
    styles = client.get("/static/styles.css")

    assert script.status_code == 200
    assert "window.confirm" in script.text
    assert "/api/auth/session" in script.text
    assert "/api/phone/connection" in script.text
    assert "/api/health" in script.text
    assert "/api/security/status" in script.text
    assert "High-risk open bind" in script.text
    assert "wildcard_bind" in script.text
    assert "/api/agent/heartbeat" in script.text
    assert "/presence" in script.text
    assert "renderPresence" in script.text
    assert "/api/actions/pending" in script.text
    assert "/tailscale-status" in script.text
    assert "AUTO_REFRESH_MS" in script.text
    assert "sessionToken" in script.text
    assert "clearSessionToken" in script.text
    assert "copyPhoneUrl" in script.text
    assert "renderPhoneConnection" in script.text
    assert "Bearer ${sessionToken}" in script.text
    assert "Bearer ${controlToken}" not in script.text
    assert "copyPanelUrl" in script.text
    assert "confirmPendingAction" in script.text
    assert "denyPendingAction" in script.text
    assert "/sessions" in script.text
    assert "innerHTML" not in script.text
    assert "localStorage" not in script.text
    assert "let controlToken" not in script.text
    assert styles.status_code == 200
    assert "@media (max-width: 560px)" in styles.text
    assert "session-profile" in styles.text
    assert "phone-qr" in styles.text
    assert "connection-status" in styles.text
    assert "presence-chip" in styles.text
    assert 'data-state="online"' in styles.text
    assert "security-banner" in styles.text
    assert "security-banner.critical" in styles.text
    assert "pending-item" in styles.text
    assert "panel-url-row" in styles.text


def _service() -> MachinePresenceService:
    machine = MachineEndpoint(id="home_pc", name="Home PC")
    return MachinePresenceService(
        MachineRegistry([machine]),
        AdapterRegistry({"home_pc": {}}),
        audit_sink=InMemoryAuditSink(),
    )
