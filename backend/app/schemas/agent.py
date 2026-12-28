"""Agent requests. The events of a run are in app/agents/events.py."""

from uuid import UUID

from pydantic import BaseModel, Field


class AgentRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    # Limits the document search. Empty means all documents.
    document_ids: list[UUID] = Field(default_factory=list, max_length=100)


class ResumeRequest(BaseModel):
    """``approved`` answers a request for approval. Leave it out to repeat a failed step."""

    approved: bool | None = None
