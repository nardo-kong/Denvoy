from __future__ import annotations

import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.middleware.base import BaseHTTPMiddleware

from .config import settings
from .db import SessionLocal
from .errors import ApiError, api_error_handler, error_body
from .instance import ensure_instance_workspace
from .realtime import hub, start_listener
from .routers import actions, admin, agent_api, auth, contacts_api, conversations, push
from .routers import realtime as realtime_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("dv.api")


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response


class GuardMiddleware(BaseHTTPMiddleware):
    """Origin and CSRF enforcement for state-changing requests."""

    EXEMPT = ("/api/v1/auth/login", "/api/v1/auth/invitations/redeem", "/api/v1/auth/reset")

    async def dispatch(self, request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin and origin.rstrip("/") not in {o.rstrip("/") for o in settings.allowed_origins}:
                return JSONResponse(
                    status_code=403,
                    content=error_body(request, "origin_not_allowed", "Request origin is not allowed"),
                )
            if request.url.path not in self.EXEMPT and request.cookies.get(settings.session_cookie):
                header = request.headers.get("x-csrf-token")
                cookie = request.cookies.get(settings.csrf_cookie)
                if not header or not cookie or header != cookie:
                    return JSONResponse(
                        status_code=403,
                        content=error_body(request, "csrf_failed", "CSRF validation failed"),
                    )
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if settings.app_env == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.url.path.startswith("/api/") and request.url.path not in ("/api/v1/auth/login",):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_runtime()
    if settings.single_tenant:
        db = SessionLocal()
        try:
            ensure_instance_workspace(db)
            db.commit()
        except Exception:
            db.rollback()
            log.exception("could not initialise the instance workspace")
        finally:
            db.close()
    hub.bind_loop(asyncio.get_running_loop())
    stop, thread = start_listener()
    log.info("api started env=%s", settings.app_env)
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=2)
        log.info("api stopped")


app = FastAPI(
    title="Agent Messenger API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/api/docs" if settings.app_env != "production" else None,
    openapi_url="/api/openapi.json" if settings.app_env != "production" else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(GuardMiddleware)
app.add_middleware(RequestIdMiddleware)
app.add_exception_handler(ApiError, api_error_handler)


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content=error_body(request, "internal_error", "Internal server error"))


@app.get("/health/live")
def health_live() -> dict:
    return {"status": "ok"}


@app.get("/health/ready")
def health_ready() -> JSONResponse:
    try:
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
            version = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        finally:
            db.close()
        return JSONResponse({"status": "ready", "migration": version})
    except Exception as exc:
        return JSONResponse({"status": "not_ready", "error": type(exc).__name__}, status_code=503)


for router in (
    auth.router,
    auth.me_router,
    conversations.router,
    actions.router,
    contacts_api.router,
    admin.router,
    admin.platform_router,
    agent_api.router,
    push.router,
):
    app.include_router(router, prefix="/api/v1")

app.include_router(realtime_router.router, prefix="/api/v1")
