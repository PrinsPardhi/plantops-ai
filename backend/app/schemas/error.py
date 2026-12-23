"""The single error format returned by every endpoint."""

from pydantic import BaseModel


class FieldError(BaseModel):
    """One invalid request field."""

    field: str
    message: str


class ErrorDetail(BaseModel):
    """``code`` is stable and meant for programs; ``message`` is meant for people."""

    code: str
    message: str
    request_id: str | None = None
    fields: list[FieldError] = []


class ErrorResponse(BaseModel):
    """Envelope that lets clients tell errors apart from normal responses."""

    error: ErrorDetail
