"""Chat requests, responses and streaming events."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.retrieval.types import ScoreType
from app.schemas.error import ErrorDetail
from app.schemas.search import SearchRequest


class ChatRequest(SearchRequest):
    """Each question stands on its own: earlier questions are not remembered yet."""


class CitationResponse(BaseModel):
    """The source behind a number such as [1] in the answer."""

    number: int
    document_id: UUID
    file_name: str
    location: str | None
    chunk_index: int
    score: float
    # The scale depends on the type: only scores of the same type can be compared.
    score_type: ScoreType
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
