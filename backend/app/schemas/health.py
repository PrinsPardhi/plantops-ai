"""Health check response."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Confirms the API process is running and identifies what is deployed."""

    status: Literal["ok"] = "ok"
    service: str
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    """ "degraded": questions can be answered, but for example uploads or the graph do not work."""

    status: Literal["ready", "degraded", "not_ready"]
    services: dict[str, Literal["ok", "unavailable"]]

    @classmethod
    def create(cls, *, is_ready: bool, services: dict[str, bool]) -> "ReadinessResponse":
        return cls(
            status="not_ready"
            if not is_ready
            else "ready"
            if all(services.values())
            else "degraded",
            services={
                name: "ok" if is_available else "unavailable"
                for name, is_available in services.items()
            },
        )
