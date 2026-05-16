from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from machine_presence import __version__
from machine_presence.adapters import AdapterConfigError
from machine_presence.audit import AuditWriteError
from machine_presence.core import DomainValidationError
from machine_presence.diagnostics.network import NetworkInfo, collect_network_info
from machine_presence.runtime import (
    DEFAULT_HEARTBEAT_PATH,
    HeartbeatRuntimeConfig,
    HeartbeatStatus,
    HeartbeatSupervisor,
    HeartbeatWriter,
    MachinePresenceService,
    read_heartbeat_status,
)
from machine_presence.server.auth import AuthConfig, FailedAuthRateLimiter, SessionTokenStore
from machine_presence.server.routes import register_routes


def create_app(
    service: MachinePresenceService,
    *,
    token: str | None = None,
    bind_host: str = "127.0.0.1",
    bind_port: int = 8765,
    auth_rate_limiter: FailedAuthRateLimiter | None = None,
    auth_session_store: SessionTokenStore | None = None,
    heartbeat_config: HeartbeatRuntimeConfig | None = None,
    heartbeat_status_reader: Callable[[], HeartbeatStatus] | None = None,
    network_info_provider: Callable[[], NetworkInfo] | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Machine Presence SDK",
        version=__version__,
        lifespan=_heartbeat_lifespan(heartbeat_config) if heartbeat_config is not None else None,
    )
    app.state.machine_presence_service = service
    app.state.auth_config = AuthConfig.from_token(token)
    app.state.auth_rate_limiter = auth_rate_limiter or FailedAuthRateLimiter()
    app.state.auth_session_store = auth_session_store or SessionTokenStore()
    app.state.bind_host = bind_host
    app.state.bind_port = heartbeat_config.port if heartbeat_config is not None else bind_port
    app.state.audit_enabled = service.audit_enabled
    app.state.heartbeat_path = (
        heartbeat_config.path if heartbeat_config is not None else DEFAULT_HEARTBEAT_PATH
    )
    app.state.heartbeat_status_reader = heartbeat_status_reader or (
        lambda: read_heartbeat_status(app.state.heartbeat_path)
    )
    app.state.network_info_provider = network_info_provider or collect_network_info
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


def _heartbeat_lifespan(
    config: HeartbeatRuntimeConfig,
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        supervisor = _heartbeat_supervisor(config)
        app.state.heartbeat_supervisor = supervisor
        await supervisor.start()
        try:
            yield
        finally:
            await supervisor.stop()

    return lifespan


def _heartbeat_supervisor(config: HeartbeatRuntimeConfig) -> HeartbeatSupervisor:
    return HeartbeatSupervisor(
        HeartbeatWriter(
            path=config.path,
            bind_host=config.bind_host,
            port=config.port,
        ),
        interval_seconds=config.interval_seconds,
    )


def _register_static_ui(app: FastAPI) -> None:
    static_dir = Path(__file__).parent / "static"
    index_path = static_dir / "index.html"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(index_path)
