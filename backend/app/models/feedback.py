"""The feedback table: whether an answer helped. The answer itself is not stored."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Feedback(Base):
    __tablename__ = "feedback"
    # One rating per user and answer. A second one replaces the first.
    __table_args__ = (UniqueConstraint("user_id", "trace_id", name="uq_feedback_user_trace"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Finds the question, the sources and the model calls in the trace.
    trace_id: Mapped[str] = mapped_column(String(32))
    is_helpful: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
