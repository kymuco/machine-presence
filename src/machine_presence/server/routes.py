from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status

from machine_presence.core import (
    DomainValidationError,
    MachineAction,
    MachineEndpoint,
    RemoteSessionProfile,
)
from machine_presence.runtime import ActionRequest, HeartbeatStatus, MachinePresenceService
from machine_presence.server.auth import AuthConfig, FailedAuthRateLimiter, require_bearer_token
from machine_presence.server.auth import security_status as build_security_status


def register_routes(app: FastAPI) -> None:
    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/security/status")
    def security_status(request: Request) -> dict[str, bool | str]:
        return build_security_status(
            auth_config=_auth_config(request),
            bind_host=request.app.state.bind_host,
            audit_enabled=request.app.state.audit_enabled,
        )

    @app.get("/api/agent/heartbeat", dependencies=[Depends(_auth_dependency)])
    def agent_heartbeat(request: Request) -> dict[str, Any]:
        return _heartbeat_status(request).to_dict()

    @app.get("/api/machines", dependencies=[Depends(_auth_dependency)])
    def list_machines(request: Request) -> list[dict[str, Any]]:
        service = _service(request)
        return [_machine_to_dict(machine) for machine in service.list_machines()]

    @app.get("/api/machines/{machine_id}", dependencies=[Depends(_auth_dependency)])
    def get_machine(machine_id: str, request: Request) -> dict[str, Any]:
        try:
            return _machine_to_dict(_service(request).get_machine(machine_id))
        except DomainValidationError as exc:
            raise _not_found(exc) from exc

    @app.get("/api/machines/{machine_id}/status", dependencies=[Depends(_auth_dependency)])
    def get_status(machine_id: str, request: Request) -> dict[str, Any]:
        return _action_to_dict(_service(request).get_status(machine_id))

    @app.get("/api/actions/pending", dependencies=[Depends(_auth_dependency)])
    def pending_actions(request: Request) -> list[dict[str, Any]]:
        return [_request_to_dict(item) for item in _service(request).list_pending_actions()]

    @app.post("/api/actions/{request_id}/confirm", dependencies=[Depends(_auth_dependency)])
    def confirm_action(request_id: str, request: Request) -> dict[str, Any]:
        return _action_to_dict(_service(request).confirm_action(request_id))

    @app.post("/api/actions/{request_id}/deny", dependencies=[Depends(_auth_dependency)])
    def deny_action(request_id: str, request: Request) -> dict[str, Any]:
        return _action_to_dict(_service(request).deny_action(request_id))

    @app.post("/api/machines/{machine_id}/probe", dependencies=[Depends(_auth_dependency)])
    def probe(machine_id: str, request: Request) -> dict[str, Any]:
        return _action_to_dict(_service(request).probe(machine_id))

    @app.post(
        "/api/machines/{machine_id}/tailscale-status",
        dependencies=[Depends(_auth_dependency)],
    )
    def tailscale_status(machine_id: str, request: Request) -> dict[str, Any]:
        return _action_to_dict(_service(request).tailscale_status(machine_id))

    @app.post("/api/machines/{machine_id}/power-on", dependencies=[Depends(_auth_dependency)])
    def power_on(machine_id: str, request: Request) -> dict[str, Any]:
        return _action_to_dict(_service(request).power_on(machine_id))

    @app.post("/api/machines/{machine_id}/power-off", dependencies=[Depends(_auth_dependency)])
    def power_off(
        machine_id: str,
        request: Request,
    ) -> dict[str, Any]:
        return _action_to_dict(_service(request).power_off(machine_id))

    @app.post("/api/machines/{machine_id}/reboot", dependencies=[Depends(_auth_dependency)])
    def reboot(
        machine_id: str,
        request: Request,
    ) -> dict[str, Any]:
        return _action_to_dict(_service(request).reboot(machine_id))

    @app.post("/api/machines/{machine_id}/remote-session", dependencies=[Depends(_auth_dependency)])
    def remote_session(machine_id: str, request: Request) -> dict[str, Any]:
        return _action_to_dict(_service(request).open_remote_session(machine_id))

    @app.get("/api/machines/{machine_id}/sessions", dependencies=[Depends(_auth_dependency)])
    def sessions(machine_id: str, request: Request) -> list[dict[str, Any]]:
        return [
            _profile_to_dict(profile)
            for profile in _service(request).list_remote_sessions(machine_id)
        ]

    @app.post(
        "/api/machines/{machine_id}/sessions/{profile_id}/open",
        dependencies=[Depends(_auth_dependency)],
    )
    def open_session_profile(
        machine_id: str,
        profile_id: str,
        request: Request,
    ) -> dict[str, Any]:
        return _action_to_dict(
            _service(request).open_remote_session(machine_id, profile_id=profile_id)
        )

    @app.post("/api/machines/{machine_id}/screenshot", dependencies=[Depends(_auth_dependency)])
    def screenshot(machine_id: str, request: Request) -> dict[str, Any]:
        return _action_to_dict(_service(request).capture_screen(machine_id))

    @app.get("/api/audit", dependencies=[Depends(_auth_dependency)])
    def audit(request: Request, limit: int = 20) -> list[dict[str, Any]]:
        return [event.to_dict() for event in _service(request).recent_audit_events(limit)]


def _auth_dependency(
    request: Request,
    authorization: str | None = Header(default=None),
) -> None:
    require_bearer_token(
        _auth_config(request),
        authorization=authorization,
        client_id=_client_id(request),
        rate_limiter=_auth_rate_limiter(request),
    )


def _service(request: Request) -> MachinePresenceService:
    return request.app.state.machine_presence_service


def _auth_config(request: Request) -> AuthConfig:
    return request.app.state.auth_config


def _auth_rate_limiter(request: Request) -> FailedAuthRateLimiter:
    return request.app.state.auth_rate_limiter


def _client_id(request: Request) -> str:
    if request.client is None:
        return "unknown"
    return request.client.host


def _heartbeat_status(request: Request) -> HeartbeatStatus:
    return request.app.state.heartbeat_status_reader()


def _machine_to_dict(machine: MachineEndpoint) -> dict[str, Any]:
    return machine.to_dict()


def _profile_to_dict(profile: RemoteSessionProfile) -> dict[str, Any]:
    return profile.to_dict()


def _request_to_dict(request: ActionRequest) -> dict[str, Any]:
    return request.to_dict()


def _action_to_dict(action: MachineAction) -> dict[str, Any]:
    return action.to_dict()


def _not_found(error: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error))
