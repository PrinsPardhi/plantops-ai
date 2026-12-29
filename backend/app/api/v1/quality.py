"""Ratings of answers, and the numbers for the analytics page."""

from fastapi import APIRouter, status

from app.dependencies.services import QualityServiceDep
from app.schemas.quality import FeedbackRequest, QualityResponse

router = APIRouter(tags=["quality"])


@router.post("/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def rate_answer(request: FeedbackRequest, service: QualityServiceDep) -> None:
    """Say whether an answer helped. The trace ID is the first event of every answer."""
    await service.rate(request)


@router.get("/quality")
async def get_quality(service: QualityServiceDep) -> QualityResponse:
    return await service.get_overview()
