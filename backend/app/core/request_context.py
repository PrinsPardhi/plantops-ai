"""Holds the current request ID so any log line can include it without passing it around."""

from contextvars import ContextVar

# A ContextVar keeps a separate value per request, even when requests run concurrently.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
