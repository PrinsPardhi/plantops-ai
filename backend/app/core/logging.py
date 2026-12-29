"""Structured logging: one JSON object per line, ready for log tools such as Loki.

Usage:
    logger = logging.getLogger(__name__)
    logger.info("Document stored", extra={"context": {"document_id": "42"}})

Never put secrets or user content in the message or the context.
"""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from opentelemetry import trace
from opentelemetry.logs import LoggerProvider, SeverityNumber

from app.core.request_context import request_id_var


class JsonFormatter(logging.Formatter):
    """Format a log record as a single JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = request_id_var.get()
        if request_id:
            entry["request_id"] = request_id
        span = trace.get_current_span().get_span_context()
        if span.is_valid:
            # Leads from a log line to the trace, and back.
            entry["trace_id"] = trace.format_trace_id(span.trace_id)
        context = getattr(record, "context", None)
        if context:
            entry["context"] = context
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


class ExportHandler(logging.Handler):
    """Also sends the JSON lines to a log server such as Loki."""

    SEVERITIES = {
        logging.DEBUG: SeverityNumber.DEBUG,
        logging.INFO: SeverityNumber.INFO,
        logging.WARNING: SeverityNumber.WARN,
        logging.ERROR: SeverityNumber.ERROR,
        logging.CRITICAL: SeverityNumber.FATAL,
    }

    def __init__(self, provider: LoggerProvider) -> None:
        super().__init__()
        self._logger = provider.get_logger("plantops")
        self.setFormatter(JsonFormatter())
        # Problems with sending logs must not create more logs to send.
        self.addFilter(lambda record: not record.name.startswith(("opentelemetry", "urllib3")))

    def emit(self, record: logging.LogRecord) -> None:
        self._logger.emit(
            timestamp=int(record.created * 1e9),
            severity_number=self.SEVERITIES.get(record.levelno),
            severity_text=record.levelname,
            body=self.format(record),
        )


def add_log_export(provider: LoggerProvider) -> None:
    logging.getLogger().addHandler(ExportHandler(provider))


def configure_logging(level: str) -> None:
    """Send all logs, including Uvicorn's, through the JSON formatter."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    # Celery configures logging twice. The second time must not end the export.
    exports = [item for item in logging.getLogger().handlers if isinstance(item, ExportHandler)]
    logging.basicConfig(level=level, handlers=[handler, *exports], force=True)

    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    # The AI and Qdrant clients would otherwise log a line for every request they send.
    for name in ("httpx", "httpx2"):
        logging.getLogger(name).setLevel(logging.WARNING)

    # RequestContextMiddleware writes a richer access log, so silence Uvicorn's own.
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers.clear()
    access_logger.propagate = False
