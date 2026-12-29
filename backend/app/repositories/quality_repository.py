"""Database access for ratings and evaluation results."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.evaluation_run import EvaluationRun
from app.models.feedback import Feedback


async def find_feedback(session: AsyncSession, user_id: UUID, trace_id: str) -> Feedback | None:
    query = select(Feedback).where(Feedback.user_id == user_id, Feedback.trace_id == trace_id)
    return await session.scalar(query)


async def count_feedback(session: AsyncSession, tenant_id: str) -> dict[bool, int]:
    query = (
        select(Feedback.is_helpful, func.count())
        .where(Feedback.tenant_id == tenant_id)
        .group_by(Feedback.is_helpful)
    )
    return {is_helpful: count for is_helpful, count in await session.execute(query)}


async def find_latest_evaluation(session: AsyncSession) -> EvaluationRun | None:
    return await session.scalar(
        select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(1)
    )
