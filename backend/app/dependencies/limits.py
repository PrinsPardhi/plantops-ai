"""Limits for routes: ``dependencies=[Depends(limit_ai_requests)]``."""

from typing import Annotated

from fastapi import Depends, Request

from app.dependencies.auth import CurrentUserDep
from app.dependencies.resources import ResourcesDep
from app.limits.rate_limiter import RateLimiter


def get_rate_limiter(resources: ResourcesDep) -> RateLimiter:
    return resources.rate_limiter


RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]


async def limit_ai_requests(user: CurrentUserDep, limiter: RateLimiterDep) -> None:
    await limiter.check_ai_request(str(user.id))


async def limit_uploads(user: CurrentUserDep, limiter: RateLimiterDep) -> None:
    await limiter.check_upload(str(user.id))


def get_client_address(request: Request) -> str:
    """Behind a reverse proxy, Uvicorn has to trust its X-Forwarded-For header. See
    docs/deployment.md. The application must not read that header itself: anyone can send it."""
    return request.client.host if request.client else "unknown"


ClientAddressDep = Annotated[str, Depends(get_client_address)]
