import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _error(
    request: Request, *, code: str, message: str, details: Any = None, status_code: int
) -> JSONResponse:
    request_id = _request_id(request)
    error: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": request_id,
        "retryable": status_code >= 500 or status_code == 429,
    }
    if details is not None:
        error["details"] = jsonable_encoder(details)
    headers = {"X-Request-ID": request_id} if request_id else None
    return JSONResponse(
        status_code=status_code,
        content={"error": error, "meta": {"request_id": request_id}},
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail
        message = str(detail) if isinstance(detail, str) else "HTTP request failed"
        code = {401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND", 409: "CONFLICT"}.get(
            exc.status_code, "HTTP_ERROR"
        )
        if isinstance(detail, dict):
            message = str(detail.get("message", message))
            code = str(detail.get("code", code))
        return _error(
            request,
            code=code,
            message=message,
            details=exc.detail if not isinstance(exc.detail, str) else None,
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error(
            request,
            code="VALIDATION_ERROR",
            message="Request validation failed",
            details=exc.errors(),
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled request error request_id=%s", _request_id(request))
        return _error(
            request,
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected error occurred",
            status_code=500,
        )
