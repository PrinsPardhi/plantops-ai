"""Ratings, and the overview on the analytics page."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class FeedbackRequest(BaseModel):
    trace_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    is_helpful: bool


class EvaluationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    created_at: datetime
    strategy: str
    question_count: int
    embedding_model: str
    answer_model: str | None
    scores: dict[str, float]


class QualityResponse(BaseModel):
    helpful: int
    not_helpful: int
    evaluation: EvaluationResponse | None
