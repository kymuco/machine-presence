from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from machine_presence.adapters import AdapterConfigError
from machine_presence.audit import AuditWriteError
from machine_presence.core import DomainValidationError
from machine_presence.runtime import MachinePresenceService
from machine_presence.server.auth import AuthConfig
from machine_presence.server.routes import register_routes


def create_app(
    service: MachinePresenceService,
    *,
    token: str | None = None,
) -> FastAPI:
    app = FastAPI(title="Machine Presence SDK", version="0.1.0")
    app.state.machine_presence_service = service
    app.state.auth_config = AuthConfig(token=token)
    _register_exception_handlers(app)
    register_routes(app)
    _register_static_ui(app)
    return app


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainValidationError)
    def domain_error_handler(_, exc: DomainValidationError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(AdapterConfigError)
    def adapter_error_handler(_, exc: AdapterConfigError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(AuditWriteError)
    def audit_error_handler(_, exc: AuditWriteError) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": str(exc)})


def _register_static_ui(app: FastAPI) -> None:
    static_dir = Path(__file__).parent / "static"
    index_path = static_dir / "index.html"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(index_path)
