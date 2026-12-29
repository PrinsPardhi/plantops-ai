"""Distributed tracing with OpenTelemetry.

A trace is the story of one request. It consists of spans, which are timed steps: the request, a
database query, a search, a model call. The trace ID connects everything: it is part of every log
line, and the worker and the MCP servers receive it as well.

    with tracer.start_as_current_span("retrieval.rerank"):
        ...

Trace IDs always exist. Spans are only sent away if an address is configured.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from langfuse import Langfuse
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.celery import CeleryInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from app.config.settings import Settings
from app.core.logging import add_log_export

TRACER_NAME = "plantops"
# Requests that ask a language model. Langfuse would only show noise for all others.
AI_ROUTES = ("/chat", "/agents", "/search")

tracer = trace.get_tracer(TRACER_NAME)
_langfuse: Langfuse | None = None


def configure_tracing(settings: Settings, process: Literal["api", "worker", "evaluation"]) -> None:
    """Runs once per process. OpenTelemetry does not allow replacing the provider later."""
    global _langfuse
    if isinstance(trace.get_tracer_provider(), TracerProvider):
        return
    # LangChain would otherwise report every run a second time to LangSmith if this variable is
    # set on the computer. app/evaluation/agent_experiment.py switches it on for its own runs.
    os.environ["LANGSMITH_TRACING"] = "false"

    options = settings.observability
    resource = Resource.create(
        {
            "service.name": f"plantops-{process}",
            "service.version": settings.app_version,
            "deployment.environment.name": settings.environment,
        }
    )
    provider = TracerProvider(resource=resource)
    if options.traces_url:
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(options.traces_url)))
    trace.set_tracer_provider(provider)
    if options.langfuse_public_key and options.langfuse_secret_key:
        # Reads the same spans, so both tools show the same trace IDs.
        _langfuse = Langfuse(
            base_url=options.langfuse_url,
            public_key=options.langfuse_public_key,
            secret_key=options.langfuse_secret_key.get_secret_value(),
            environment=settings.environment,
            release=settings.app_version,
            tracer_provider=provider,
            should_export_span=belongs_to_langfuse,
        )
    if options.logs_url:
        logger_provider = LoggerProvider(resource)
        logger_provider.add_log_record_processor(
            BatchLogRecordProcessor(OTLPLogExporter(options.logs_url))
        )
        add_log_export(logger_provider)

    CeleryInstrumentor().instrument()  # type: ignore[no-untyped-call]
    if process == "api":
        # Not in the worker: it asks Redis for new jobs every second.
        RedisInstrumentor().instrument()


def belongs_to_langfuse(span: ReadableSpan) -> bool:
    """Our own steps and the AI requests, but no database queries."""
    if span.instrumentation_scope and span.instrumentation_scope.name == TRACER_NAME:
        return True
    route = str((span.attributes or {}).get("http.route", ""))
    return span.kind is trace.SpanKind.SERVER and any(part in route for part in AI_ROUTES)


def get_trace_id() -> str | None:
    context = trace.get_current_span().get_span_context()
    return trace.format_trace_id(context.trace_id) if context.is_valid else None


def send_score(name: str, value: float, *, trace_id: str, score_id: str) -> None:
    """Rate a trace in Langfuse. The same ``score_id`` replaces an earlier rating."""
    if _langfuse:
        _langfuse.create_score(name=name, value=value, trace_id=trace_id, score_id=score_id)


@contextmanager
def agent_span(name: str) -> Iterator[None]:
    """A step of the workflow. A pause for an approval is not an error."""
    with tracer.start_as_current_span(
        f"agent.{name}",
        attributes={"langfuse.observation.type": "agent"},
        # The type is enough. A message could repeat parts of a document.
        record_exception=False,
        set_status_on_exception=False,
    ):
        yield


def mark_failed(error: BaseException) -> None:
    """Mark the current span. Only the type is stored, for the same reason."""
    span = trace.get_current_span()
    span.set_status(trace.StatusCode.ERROR, type(error).__name__)
    span.set_attribute("error.type", getattr(error, "code", type(error).__name__))
