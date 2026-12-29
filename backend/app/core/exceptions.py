"""Centralized exception handling: every failure becomes the same ErrorResponse JSON.

Services raise an AppError (or a subclass) and stay unaware of HTTP responses:
    raise AppError("Document not found", code="document_not_found", status_code=404)
"""

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from app.core.request_context import request_id_var
from app.observability.metrics import DATABASE_ERRORS
from app.schemas.error import ErrorDetail, ErrorResponse, FieldError

logger = logging.getLogger(__name__)


class AppError(Exception):
    """An expected failure whose message is safe to show to the client."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "app_error",
        status_code: int = 400,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.headers = headers
        self.message = message
        self.code = code
        self.status_code = status_code


class RetryLaterError(Exception):
    """A background job failed for a temporary reason and should run again."""


def is_temporary(error: Exception) -> bool:
    """True if the same work can succeed later. A damaged file, for example, stays damaged."""
    if isinstance(error, AppError):
        return error.status_code >= 500
    # TimeoutError and ConnectionError are OSErrors.
    return isinstance(error, (OSError, OperationalError, InterfaceError, PoolTimeoutError))


def build_error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    fields: list[FieldError] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build the shared error envelope, including the request ID for support."""
    detail = ErrorDetail(
        code=code, message=message, request_id=request_id_var.get(), fields=fields or []
    )
    body = ErrorResponse(error=detail).model_dump()
    return JSONResponse(body, status_code=status_code, headers=headers)


def register_exception_handlers(app: FastAPI) -> None:
    """Attach handlers for expected errors.

    Unexpected exceptions are handled in RequestContextMiddleware instead, because
    FastAPI's catch-all handler runs outside the CORS middleware and the browser
    would then hide the error response from Angular.
    """

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return build_error_response(exc.status_code, exc.code, exc.message, headers=exc.headers)

    # asyncpg raises plain ConnectionErrors when PostgreSQL is not running, and TimeoutErrors for
    # slow queries.
    @app.exception_handler(ConnectionError)
    @app.exception_handler(TimeoutError)
    @app.exception_handler(PoolTimeoutError)
    @app.exception_handler(InterfaceError)
    @app.exception_handler(OperationalError)
    async def handle_database_unavailable(_: Request, exc: Exception) -> JSONResponse:
        logger.error("Database unavailable", exc_info=exc)
        if isinstance(exc, (OSError, PoolTimeoutError)):
            # SQLAlchemy does not see these, so app/observability/database.py cannot count them.
            DATABASE_ERRORS.labels(type(exc).__name__).inc()
        return build_error_response(
            503, "database_unavailable", "The database is not available right now."
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_: Request, exc: HTTPException) -> JSONResponse:
        code = HTTPStatus(exc.status_code).name.lower()
        headers = dict(exc.headers) if exc.headers else None
        return build_error_response(exc.status_code, code, str(exc.detail), headers=headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # The rejected input is left out on purpose: it may contain sensitive data.
        fields = [
            FieldError(field=".".join(map(str, error["loc"])), message=error["msg"])
            for error in exc.errors()
        ]
        return build_error_response(
            422, "validation_error", "The request is invalid.", fields=fields
        )
