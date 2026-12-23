"""Health check response."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Confirms the API process is running and identifies what is deployed."""

    status: Literal["ok"] = "ok"
    service: str
    version: str
    environment: str
