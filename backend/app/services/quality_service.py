"""Collects ratings and shows how good the answers are."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feedback import Feedback
from app.observability.metrics import FEEDBACK
from app.observability.tracing import send_score
from app.repositories.quality_repository import (
    count_feedback,
    find_feedback,
    find_latest_evaluation,
)
from app.schemas.quality import EvaluationResponse, FeedbackRequest, QualityResponse


class QualityService:
    def __init__(self, session: AsyncSession, *, tenant_id: str, user_id: UUID) -> None:
        self._session = session
        self._tenant_id = tenant_id
        self._user_id = user_id

    async def rate(self, request: FeedbackRequest) -> None:
        feedback = await find_feedback(self._session, self._user_id, request.trace_id)
        if feedback is None:
            feedback = Feedback(
                tenant_id=self._tenant_id, user_id=self._user_id, trace_id=request.trace_id
            )
            self._session.add(feedback)
        feedback.is_helpful = request.is_helpful
        await self._session.commit()
        FEEDBACK.labels("helpful" if request.is_helpful else "not_helpful").inc()
        send_score(
            "user_feedback",
            float(request.is_helpful),
            trace_id=request.trace_id,
            score_id=str(feedback.id),
        )

    async def get_overview(self) -> QualityResponse:
        counts = await count_feedback(self._session, self._tenant_id)
        evaluation = await find_latest_evaluation(self._session)
        return QualityResponse(
            helpful=counts.get(True, 0),
            not_helpful=counts.get(False, 0),
            evaluation=EvaluationResponse.model_validate(evaluation) if evaluation else None,
        )
