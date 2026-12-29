"""A second language model for the time when the first one fails.

Set it in .env as PLANTOPS_LLM_FALLBACK__<NAME>.
"""

from pydantic import BaseModel, Field, SecretStr


class LlmFallbackSettings(BaseModel):
    # Empty: no fallback.
    model: str | None = None
    # Any provider with an OpenAI-compatible API. Empty: the same provider and key as the first
    # model, which only helps if that single model has a problem.
    base_url: str | None = None
    api_key: SecretStr | None = None
    # After a failure, the first model is left alone for this time. Otherwise every question would
    # wait for its timeout again.
    pause_seconds: float = Field(30, ge=0, le=3600)
