"""The evaluation_runs table: results of app/evaluation/evaluate.py."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    strategy: Mapped[str] = mapped_column(String(20))
    question_count: Mapped[int]
    embedding_model: Mapped[str] = mapped_column(String(200))
    # None if only the search was measured.
    answer_model: Mapped[str | None] = mapped_column(String(200))
    # Name of the metric: value from 0 to 1.
    scores: Mapped[dict[str, float]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
