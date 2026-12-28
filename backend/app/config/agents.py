"""Limits of the agent workflow. Set them in .env as PLANTOPS_AGENTS__<NAME>."""

from pydantic import BaseModel, Field


class AgentSettings(BaseModel):
    # How often evidence may be gathered. After that, the answer uses what is confirmed.
    max_rounds: int = Field(2, ge=1, le=5)
    max_tasks: int = Field(6, ge=1, le=10)
    # Attempts of an agent if the cause is temporary, such as a timeout.
    tool_attempts: int = Field(2, ge=1, le=5)
    retry_delay_seconds: float = Field(0.5, ge=0, le=10)
    tool_timeout_seconds: float = Field(60, gt=0, le=300)
    # Limits each step of the workflow, including the calls to the language model.
    step_timeout_seconds: float = Field(180, gt=0, le=600)
    # Document sections that one research task returns.
    evidence_per_task: int = Field(6, ge=1, le=20)
