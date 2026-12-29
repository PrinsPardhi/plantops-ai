"""Measures the database calls of an engine."""

from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from sqlalchemy import event
from sqlalchemy.engine.interfaces import ExceptionContext
from sqlalchemy.ext.asyncio import AsyncEngine

from app.observability.metrics import DATABASE_ERRORS


def observe_engine(engine: AsyncEngine) -> None:
    """One span per query. It contains the SQL text, but never the values."""
    instrumentor = SQLAlchemyInstrumentor()
    if instrumentor.is_instrumented_by_opentelemetry:
        # Only tests create more than one engine.
        instrumentor.uninstrument()
    instrumentor.instrument(engine=engine.sync_engine)
    event.listen(engine.sync_engine, "handle_error", _count_error)


def _count_error(context: ExceptionContext) -> None:
    DATABASE_ERRORS.labels(type(context.original_exception).__name__).inc()
