"""Request middleware: request IDs, access logging and the last-resort error response."""

import logging
import re
import time
from uuid import uuid4

from opentelemetry import trace
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.exceptions import build_error_response
from app.core.request_context import request_id_var
from app.observability.metrics import ACTIVE_REQUESTS, HTTP_DURATION, HTTP_REQUESTS

REQUEST_ID_HEADER = "X-Request-ID"
# Prometheus reads it every few seconds, which is not worth a log line.
METRICS_PATH = "/metrics"
# Client-supplied IDs end up in our logs, so only short, harmless ones are accepted.
SAFE_REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

logger = logging.getLogger(__name__)


class RequestContextMiddleware:
    """Plain ASGI middleware, which passes streamed LLM responses through without buffering."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == METRICS_PATH:
            await self.app(scope, receive, send)
            return

        request_id = _resolve_request_id(scope)
        token = request_id_var.set(request_id)
        trace.get_current_span().set_attribute("plantops.request_id", request_id)
        ACTIVE_REQUESTS.inc()
        started_at = time.perf_counter()
        status_code: int | None = None

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)
            # Log now instead of after the app returns, which also waits for background tasks.
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                _log_request(scope, status_code, started_at)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            logger.exception("Unhandled exception")
            if status_code is not None:
                # Part of the response is already sent, so it cannot be replaced.
                raise
            response = build_error_response(500, "internal_error", "An unexpected error occurred.")
            await response(scope, receive, send_with_request_id)
        finally:
            ACTIVE_REQUESTS.dec()
            route = _get_route(scope)
            HTTP_REQUESTS.labels(scope["method"], route, status_code or "none").inc()
            HTTP_DURATION.labels(scope["method"], route).observe(time.perf_counter() - started_at)
            request_id_var.reset(token)


def _get_route(scope: Scope) -> str:
    """The pattern, such as /documents/{document_id}, because every ID would be a new series.

    FastAPI reports it without the prefix /api/v1.
    """
    route = getattr(scope.get("route"), "path", None)
    if route:
        return str(route)
    return "/mcp" if scope["path"].startswith("/mcp/") else "unknown"


def _resolve_request_id(scope: Scope) -> str:
    supplied = Headers(scope=scope).get(REQUEST_ID_HEADER, "")
    return supplied if SAFE_REQUEST_ID.fullmatch(supplied) else uuid4().hex


def _log_request(scope: Scope, status_code: int | None, started_at: float) -> None:
    # The query string is not logged because it can contain user data.
    context = {
        "method": scope["method"],
        "path": scope["path"],
        "status_code": status_code,
        "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
    }
    logger.info("Request completed", extra={"context": context})
