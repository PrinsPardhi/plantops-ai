"""Holds facts about the current request, so not every function has to pass them on."""

from contextvars import ContextVar

# A ContextVar keeps a separate value per request, even when requests run concurrently.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
# Whose budget a model call uses. Permissions never depend on it: services get their tenant as a
# parameter.
tenant_id_var: ContextVar[str | None] = ContextVar("tenant_id", default=None)
