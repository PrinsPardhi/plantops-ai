"""Records every call of a language model as a metric and as a span.

with recorder.record(prompt, model="...") as generation:
    reply = await call_the_model()
    generation.input_tokens, generation.output_tokens = reply.usage
    generation.output = reply.text
"""

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from opentelemetry.trace import SpanKind, StatusCode

from app.ai.interfaces import Prompt
from app.config.observability import ObservabilitySettings
from app.core.exceptions import AppError
from app.observability import metrics
from app.observability.tracing import tracer


@dataclass
class Generation:
    """What is only known after the call. Tokens stay None if the provider does not report them."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    output: str = ""


class GenerationRecorder:
    def __init__(self, settings: ObservabilitySettings) -> None:
        self._settings = settings

    @contextmanager
    def record(self, prompt: Prompt, *, model: str) -> Iterator[Generation]:
        generation = Generation()
        # Not the "current" span: a streamed reply is a generator, which may be closed by
        # another task than the one that started it.
        span = tracer.start_span(
            f"llm.{prompt.name}",
            kind=SpanKind.CLIENT,
            attributes={
                "gen_ai.operation.name": "chat",
                "gen_ai.request.model": model,
                "plantops.prompt.version": prompt.version,
                # Names that Langfuse understands.
                "langfuse.observation.type": "generation",
                "langfuse.observation.model.name": model,
                "langfuse.observation.metadata.prompt": prompt.name,
                "langfuse.version": prompt.version,
            },
        )
        started_at = time.perf_counter()
        status = "ok"
        try:
            yield generation
        except BaseException as error:
            # Everything that is not an AppError or a bug means that the user left.
            status = (
                error.code
                if isinstance(error, AppError)
                else "error"
                if isinstance(error, Exception)
                else "cancelled"
            )
            if status != "cancelled":
                span.set_status(StatusCode.ERROR, status)
            span.set_attribute("error.type", status)
            raise
        finally:
            metrics.LLM_REQUESTS.labels(prompt.name, model, status).inc()
            metrics.LLM_DURATION.labels(prompt.name, model).observe(
                time.perf_counter() - started_at
            )
            span.set_attributes(self._describe(prompt, generation, model))
            span.end()

    def _describe(
        self, prompt: Prompt, generation: Generation, model: str
    ) -> dict[str, str | int | float]:
        result: dict[str, str | int | float] = {}
        tokens = (generation.input_tokens, generation.output_tokens)
        if tokens[0] is not None and tokens[1] is not None:
            metrics.LLM_TOKENS.labels(model, "input").inc(tokens[0])
            metrics.LLM_TOKENS.labels(model, "output").inc(tokens[1])
            result |= {
                "gen_ai.usage.input_tokens": tokens[0],
                "gen_ai.usage.output_tokens": tokens[1],
                "langfuse.observation.usage_details": json.dumps(
                    {"input": tokens[0], "output": tokens[1]}
                ),
            }
            cost = self._settings.get_cost(tokens[0], tokens[1])
            if cost is not None:
                metrics.LLM_COST.labels(model).inc(cost)
                result["plantops.llm.cost_dollars"] = cost
                result["langfuse.observation.cost_details"] = json.dumps({"total": cost})
        if self._settings.capture_content:
            result["langfuse.observation.input"] = json.dumps(
                [
                    {"role": "system", "content": prompt.system},
                    {"role": "user", "content": prompt.user},
                ]
            )
            result["langfuse.observation.output"] = generation.output
        return result
