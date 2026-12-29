"""Metrics, traces, logs and ratings."""

import asyncio
import json
import logging
from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from prometheus_client import REGISTRY

from app.ai.factory import create_chat_provider
from app.ai.interfaces import Prompt
from app.auth.permissions import Role
from app.config.observability import ObservabilitySettings
from app.config.settings import Settings
from app.core.exceptions import AppError
from app.core.logging import JsonFormatter, add_log_export, configure_logging
from app.core.request_context import request_id_var
from app.core.resources import Resources
from app.jobs.worker import WorkerRuntime
from app.observability.generations import GenerationRecorder
from app.observability.tracing import belongs_to_langfuse, configure_tracing, tracer
from app.rag.citations import measure_coverage
from tests.conftest import sign_in, upload
from tests.fakes import FakeChat
from tests.test_agents import SUPERVISOR, ScriptedChat, run
from tests.test_deepinfra import deepinfra_settings, server  # noqa: F401 - fixtures

QUESTION = "Why did machine EL-8 overheat?"


@pytest.fixture
def spans(settings: Settings) -> Iterator[InMemorySpanExporter]:
    configure_tracing(settings, "api")
    exporter = InMemorySpanExporter()
    provider = trace.get_tracer_provider()
    assert isinstance(provider, TracerProvider)
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    yield exporter
    exporter.shutdown()


def value(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0


def ask(client: TestClient) -> tuple[str, dict[str, str]]:
    """Returns the trace ID and the response headers."""
    response = client.post("/api/v1/chat/stream", json={"question": QUESTION})
    first = json.loads(response.text.split("\n\n")[0].removeprefix("data: "))
    assert first["type"] == "trace"
    return first["trace_id"], dict(response.headers)


def by_name(spans: InMemorySpanExporter, trace_id: str) -> dict[str, ReadableSpan]:
    return {
        span.name: span
        for span in spans.get_finished_spans()
        if span.context and trace.format_trace_id(span.context.trace_id) == trace_id
    }


# --- Traces ---


def test_a_question_becomes_one_trace(
    client: TestClient, spans: InMemorySpanExporter, el8_report: bytes
) -> None:
    upload(client, "EL-8.pdf", el8_report)

    trace_id, headers = ask(client)

    found = by_name(spans, trace_id)
    assert {"retrieval", "retrieval.search", "retrieval.rerank", "qdrant.search"} <= found.keys()
    [request] = [span for span in found.values() if span.parent is None]
    assert request.attributes is not None
    assert request.attributes["plantops.request_id"] == headers["x-request-id"]
    # The question is user data and must not be stored in the traces.
    assert QUESTION not in str([dict(span.attributes or {}) for span in found.values()])


def test_agents_and_their_failures_are_visible(
    settings: Settings,
    spans: InMemorySpanExporter,
    resources_with_script: ScriptedChat,
    client: TestClient,
) -> None:
    chat = resources_with_script
    chat.replies[SUPERVISOR] = [AppError("Down.", code="ai_provider_timeout", status_code=504)]

    events = run(client)

    assert events[-1]["type"] == "error"
    failed = [span for span in spans.get_finished_spans() if span.name == "agent.supervisor"]
    assert len(failed) == 2  # It is tried twice.
    assert all(span.attributes for span in failed)
    assert {(span.attributes or {})["error.type"] for span in failed} == {"ai_provider_timeout"}


@pytest.fixture
def resources_with_script(chat: FakeChat) -> ScriptedChat:
    assert isinstance(chat, ScriptedChat)
    return chat


@pytest.fixture
def chat(request: pytest.FixtureRequest) -> FakeChat:
    return ScriptedChat() if "resources_with_script" in request.fixturenames else FakeChat()


@pytest.mark.usefixtures("spans")
def test_log_lines_contain_the_trace_id() -> None:
    record = logging.LogRecord("test", logging.INFO, "", 1, "Hello", None, None)
    assert "trace_id" not in json.loads(JsonFormatter().format(record))

    with tracer.start_as_current_span("work") as span:
        entry = json.loads(JsonFormatter().format(record))

    assert entry["trace_id"] == trace.format_trace_id(span.get_span_context().trace_id)


def test_configuring_logging_twice_keeps_the_export() -> None:
    root = logging.getLogger()
    before = root.handlers[:]
    exported = InMemoryLogRecordExporter()
    provider = LoggerProvider()
    provider.add_log_record_processor(SimpleLogRecordProcessor(exported))
    try:
        configure_logging("INFO")
        add_log_export(provider)
        configure_logging("INFO")

        logging.getLogger("test").info("Hello")
        # Problems of the exporter itself would otherwise cause more and more lines.
        logging.getLogger("opentelemetry.exporter").warning("Failed")

        [record] = exported.get_finished_logs()
        assert json.loads(str(record.log_record.body))["message"] == "Hello"
    finally:
        root.handlers[:] = before


def test_langfuse_only_receives_ai_work(
    client: TestClient, spans: InMemorySpanExporter, el8_report: bytes
) -> None:
    upload(client, "EL-8.pdf", el8_report)
    ask(client)

    names = {span.name for span in spans.get_finished_spans() if belongs_to_langfuse(span)}

    assert "POST /api/v1/chat/stream" in names
    assert "POST /api/v1/documents/upload" not in names
    assert not any("SELECT" in name for name in names)


def test_every_job_sees_its_own_request_id(resources: Resources) -> None:
    runtime = WorkerRuntime(lambda: resources)
    seen: list[str | None] = []

    async def job(_: Resources, __: bool) -> bool:
        seen.append(request_id_var.get())
        return True

    for request_id in ("first", "second"):
        token = request_id_var.set(request_id)
        runtime.run(job, may_retry=False)
        request_id_var.reset(token)
    runtime.close()

    assert seen == ["first", "second"]


# --- Model calls ---


def test_tokens_and_costs_are_recorded(spans: InMemorySpanExporter) -> None:
    options = ObservabilitySettings(input_token_price=1, output_token_price=4)
    prompt = Prompt(name="answer", system="Secret rules", user="Secret question")
    model = f"model-{uuid4()}"

    with GenerationRecorder(options).record(prompt, model=model) as generation:
        generation.input_tokens, generation.output_tokens = 1000, 500

    assert value("plantops_llm_tokens_total", model=model, direction="input") == 1000
    assert value("plantops_llm_cost_dollars_total", model=model) == pytest.approx(0.003)
    attributes = spans.get_finished_spans()[-1].attributes or {}
    assert attributes["plantops.prompt.version"] == prompt.version
    assert "Secret" not in str(dict(attributes))


def test_costs_are_not_guessed_without_prices() -> None:
    assert ObservabilitySettings().get_cost(1000, 1000) is None
    assert ObservabilitySettings(input_token_price=1).get_cost(1000, 1000) is None


def test_content_is_only_recorded_on_request(spans: InMemorySpanExporter) -> None:
    recorder = GenerationRecorder(ObservabilitySettings(capture_content=True))
    with recorder.record(Prompt(system="Rules", user="Question"), model="m") as generation:
        generation.output = "Reply"

    attributes = spans.get_finished_spans()[-1].attributes or {}
    assert "Question" in str(attributes["langfuse.observation.input"])
    assert attributes["langfuse.observation.output"] == "Reply"


def test_a_cancelled_answer_is_not_an_error(spans: InMemorySpanExporter) -> None:
    model = f"model-{uuid4()}"
    with (
        pytest.raises(asyncio.CancelledError),
        GenerationRecorder(ObservabilitySettings()).record(
            Prompt(name="answer", system="", user=""), model=model
        ),
    ):
        raise asyncio.CancelledError

    labels = {"prompt": "answer", "model": model, "status": "cancelled"}
    assert value("plantops_llm_requests_total", **labels) == 1
    assert spans.get_finished_spans()[-1].status.status_code is trace.StatusCode.UNSET


def test_provider_reports_tokens_and_errors(
    deepinfra_settings: Settings,  # noqa: F811
) -> None:
    provider = create_chat_provider(
        deepinfra_settings.model_copy(update={"deepinfra_base_url": "http://127.0.0.1:9"})
    )
    before = _failed_calls()

    with pytest.raises(AppError):
        asyncio.run(provider.generate(Prompt(name="answer", system="", user="")))

    assert _failed_calls() == before + 1


def _failed_calls() -> float:
    return sum(
        value(
            "plantops_llm_requests_total", prompt="answer", model="test/chat-model", status=status
        )
        for status in ("ai_provider_unavailable", "ai_provider_timeout")
    )


# --- Metrics ---


def test_metrics_page_counts_requests_per_route(client: TestClient) -> None:
    client.get(f"/api/v1/documents/{uuid4()}")

    page = client.get("/metrics").text

    assert (
        'plantops_http_requests_total{method="GET",'
        'route="/documents/{document_id}",status="404"}' in page
    )
    # Reading the metrics is not counted.
    assert 'route="/metrics"' not in page


def test_searches_and_citations_are_measured(client: TestClient, el8_report: bytes) -> None:
    labels = {"strategy": "hybrid_rerank"}
    empty = value("plantops_retrievals_total", outcome="empty", **labels)
    found = value("plantops_retrievals_total", outcome="found", **labels)
    answers = value("plantops_citation_coverage_count")

    ask(client)
    upload(client, "EL-8.pdf", el8_report)
    ask(client)

    assert value("plantops_retrievals_total", outcome="empty", **labels) == empty + 1
    assert value("plantops_retrievals_total", outcome="found", **labels) == found + 1
    assert value("plantops_citation_coverage_count") == answers + 1


@pytest.mark.parametrize(
    ("text", "coverage"),
    [
        ("The filter was clogged [1]. It was old [2][3].", 1),
        ("The filter was clogged. [1] It was old.", 0.5),
        ("It uses 1.4 percent [1].", 1),
        ("No source.", 0),
        # Numbers of a list, titles of a table and headings are not statements.
        ("1. Stop the pump [1].\n2. Lock it [1].\n- It is old.\n- It leaks.", 0.5),
        ("# Hours\n| Machine | Hours | Source |\n|---|:--:|---|\n| EL-8 | 91 | [1] |", 1),
    ],
)
def test_citation_coverage(text: str, coverage: float) -> None:
    assert measure_coverage(text) == coverage


# --- Ratings ---


def test_a_rating_can_be_changed_and_is_counted_once(client: TestClient) -> None:
    rating = {"trace_id": uuid4().hex, "is_helpful": True}
    assert client.post("/api/v1/feedback", json=rating).status_code == 204
    client.post("/api/v1/feedback", json={**rating, "is_helpful": False})

    overview = client.get("/api/v1/quality").json()

    assert overview == {"helpful": 0, "not_helpful": 1, "evaluation": None}


def test_ratings_of_other_tenants_are_not_counted(client: TestClient, settings: Settings) -> None:
    client.post("/api/v1/feedback", json={"trace_id": uuid4().hex, "is_helpful": True})
    sign_in(client, settings, tenant_id="plant-b", email="b@example.com", role=Role.VIEWER)

    assert client.get("/api/v1/quality").json()["helpful"] == 0


def test_a_rating_needs_a_real_trace_id(client: TestClient) -> None:
    response = client.post("/api/v1/feedback", json={"trace_id": "x' OR 1=1", "is_helpful": True})
    assert response.status_code == 422


def test_trace_link_uses_the_configured_page(client: TestClient, settings: Settings) -> None:
    settings.observability.trace_page_url = "http://grafana/trace/{trace_id}"
    response = client.post("/api/v1/chat/stream", json={"question": QUESTION})
    event = json.loads(response.text.split("\n\n")[0].removeprefix("data: "))

    assert event["url"] == f"http://grafana/trace/{event['trace_id']}"
