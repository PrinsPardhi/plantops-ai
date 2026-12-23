"""Health check endpoint."""

from fastapi import APIRouter

from app.dependencies.settings import SettingsDep
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health")
async def read_health(settings: SettingsDep) -> HealthResponse:
    """Report that the API is running. It does not check databases, which are not used yet."""
    return HealthResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
    )
