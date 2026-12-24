"""Chat requests, responses and streaming events."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.ingestion.validation import DocumentType
from app.schemas.error import ErrorDetail


class ChatRequest(BaseModel):
    """Each question stands on its own: earlier questions are not remembered yet."""

    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    document_ids: list[UUID] = Field([], max_length=100, description="Empty: all documents")
    file_types: list[DocumentType] = Field([], description="Empty: all file types")
    top_k: int | None = Field(None, ge=1, le=20, description="Empty: the configured default")


class CitationResponse(BaseModel):
    """The source behind a number such as [1] in the answer."""

    number: int
    document_id: UUID
    file_name: str
    location: str | None
    chunk_index: int
    score: float
    excerpt: str


class ChatResponse(BaseModel):
    """``grounded`` is false when the documents do not contain enough evidence."""

    answer: str
    grounded: bool
    citations: list[CitationResponse]


class TokenEvent(BaseModel):
    """A piece of the answer. Citations are only checked in the final DoneEvent."""

    type: Literal["token"] = "token"  # noqa: S105 - an event name, not a password
    text: str


class DoneEvent(BaseModel):
    """The checked answer, which replaces the text streamed so far."""

    type: Literal["done"] = "done"
    response: ChatResponse


class ErrorEvent(BaseModel):
    """Sent when something fails after the response has started with status 200."""

    type: Literal["error"] = "error"
    error: ErrorDetail


ChatEvent = TokenEvent | DoneEvent | ErrorEvent
