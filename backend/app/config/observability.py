"""Settings for metrics, traces, logs and model costs (PLANTOPS_OBSERVABILITY__...).

Everything that sends data somewhere is off until its address or key is set.
"""

from pydantic import BaseModel, Field, SecretStr


class ObservabilitySettings(BaseModel):
    # Prometheus reads them from /metrics of the API and from an own port of the worker.
    metrics_enabled: bool = True
    worker_metrics_host: str = "127.0.0.1"
    worker_metrics_port: int = Field(9808, gt=0)

    # OTLP addresses, for example of Tempo and Loki.
    traces_url: str | None = None
    logs_url: str | None = None
    # The page that shows one trace. "{trace_id}" is replaced.
    trace_page_url: str | None = None

    langfuse_url: str = "https://cloud.langfuse.com"
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None

    # Adds prompts and answers to the traces. They contain questions and document text.
    capture_content: bool = False

    # US dollars per million tokens. Costs are only reported if both prices are known.
    input_token_price: float | None = Field(None, ge=0)
    output_token_price: float | None = Field(None, ge=0)

    def get_cost(self, input_tokens: int, output_tokens: int) -> float | None:
        if self.input_token_price is None or self.output_token_price is None:
            return None
        return (
            input_tokens * self.input_token_price + output_tokens * self.output_token_price
        ) / 1_000_000
