"""The documents table: what was uploaded and how far processing got.

The text itself is stored in document_sections and, as small chunks, in Qdrant.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import JSON, DateTime, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DocumentStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"
    # A newer version of the file is ready. This one can be read, but is no longer searched.
    SUPERSEDED = "superseded"


class GraphStatus(StrEnum):
    # The graph is switched off, or the document is not ready yet.
    NONE = "none"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class Document(Base):
    __tablename__ = "documents"
    # The database itself prevents duplicates, even for simultaneous uploads. Two tenants may
    # own the same file.
    __table_args__ = (UniqueConstraint("tenant_id", "sha256", name="uq_documents_tenant_sha256"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[str] = mapped_column(String(64))
    file_name: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    # Counts the uploads of different files with the same name.
    version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(20), default=DocumentStatus.PENDING)
    # Shows whether a job is still running or was lost.
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(default=0)
    # Details found in the file, such as title and page count. They differ per file type.
    # The attribute is not called "metadata" because SQLAlchemy reserves that name.
    file_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # The graph is built after the text, and a document can be used without it.
    graph_status: Mapped[str] = mapped_column(String(20), default=GraphStatus.NONE)
    graph_error: Mapped[str | None] = mapped_column(Text)
    graph_fact_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
