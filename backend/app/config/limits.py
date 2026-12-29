"""Limits that keep one user or tenant from using up everything.

Set them in .env as PLANTOPS_LIMITS__<NAME>.
"""

from typing import Literal

from pydantic import BaseModel, Field


class LimitSettings(BaseModel):
    # "redis" shares the counters between all processes. "memory" is enough for a single one.
    store: Literal["memory", "redis"] = "memory"

    # Sign-ins per e-mail address and computer. After that, the pair has to wait.
    login_attempts: int = Field(5, ge=1)
    # The same per computer and per e-mail address alone. Higher, because a whole office can share
    # one network address, and nobody should be able to lock out a colleague easily.
    login_attempts_total: int = Field(50, ge=1)
    login_window_minutes: int = Field(15, ge=1, le=1440)

    # Per user: questions, agent runs and searches
    ai_requests_per_minute: int = Field(20, ge=1)
    uploads_per_minute: int = Field(60, ge=1)
    # Per tenant, over all MCP servers
    tool_calls_per_minute: int = Field(300, ge=1)

    # Token numbers are estimated from the length of the text.
    max_prompt_tokens: int = Field(30_000, ge=1000)
    # Per tenant within 24 hours. Empty: no limit.
    daily_tokens: int | None = Field(None, ge=1000)
