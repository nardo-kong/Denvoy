from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: dict | None = None):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


def error_body(request: Request, code: str, message: str, details: dict | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "error": {
            "code": code,
            "message": message,
            "request_id": getattr(request.state, "request_id", "unknown"),
        }
    }
    if details:
        body["error"]["details"] = details
    return body


async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(request, exc.code, exc.message, exc.details),
        headers={"Cache-Control": "no-store"},
    )


def not_found() -> ApiError:
    # 404 is used for resources the caller must not learn about.
    return ApiError(404, "not_found", "Resource not found")


def forbidden() -> ApiError:
    return ApiError(403, "forbidden", "You do not have permission to do that")


def unauthenticated() -> ApiError:
    return ApiError(401, "unauthenticated", "Authentication required")


def request_id() -> str:
    return str(uuid.uuid4())
