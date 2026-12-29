"""Health checks. Neither needs a sign-in."""

from fastapi import APIRouter, Response, status

from app.dependencies.resources import ResourcesDep
from app.dependencies.settings import SettingsDep
from app.schemas.health import HealthResponse, ReadinessResponse
from app.services.readiness_service import REQUIRED, check_services

router = APIRouter(tags=["health"])


@router.get("/health")
async def read_health(settings: SettingsDep) -> HealthResponse:
    """Is the process running? If not, restarting it helps. So this does not ask any database."""
    return HealthResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
    )


@router.get("/ready")
async def read_readiness(
    resources: ResourcesDep, settings: SettingsDep, response: Response
) -> ReadinessResponse:
    """Can requests be answered? Status 503 means: wait, and send nobody here."""
    services = await check_services(resources, settings)
    is_ready = all(is_available for name, is_available in services.items() if name in REQUIRED)
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse.create(is_ready=is_ready, services=services)
