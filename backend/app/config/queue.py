"""Settings of background jobs. Set them in .env as PLANTOPS_QUEUE__<NAME>."""

from typing import Literal

from pydantic import BaseModel, Field


class QueueSettings(BaseModel):
    # "celery" sends jobs through Redis to a separate worker process.
    # "inline" runs them inside the API process: no worker needed, but a restart stops them.
    mode: Literal["inline", "celery"] = "inline"
    name: str = "plantops"
    # Attempts if the cause of an error is temporary, such as an unreachable database.
    max_attempts: int = Field(3, ge=1, le=10)
    # Wait before the second attempt. It doubles with every further one.
    retry_delay_seconds: float = Field(10, ge=0, le=600)
    job_timeout_seconds: float = Field(900, gt=0, le=3600)

    def get_delay(self, attempt: int) -> float:
        """Seconds to wait after the given attempt, which starts at 1."""
        return self.retry_delay_seconds * float(2 ** (attempt - 1))
