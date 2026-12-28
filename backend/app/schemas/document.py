"""Document requests and responses."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.document import DocumentStatus, GraphStatus


class DocumentResponse(BaseModel):
    """``from_attributes`` lets Pydantic read the values from the database model."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    file_name: str
    file_type: str
    size_bytes: int
    version: int
    status: DocumentStatus
    error_message: str | None
    chunk_count: int
    file_metadata: dict[str, Any]
    graph_status: GraphStatus
    graph_error: str | None
    graph_fact_count: int
    created_at: datetime


class DocumentListResponse(BaseModel):
    """``total`` counts all documents, not only the ones on this page."""

    items: list[DocumentResponse]
    total: int
