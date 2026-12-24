"""The document_sections table: the parent sections of the small, searchable chunks."""

from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DocumentSection(Base):
    """Every chunk in Qdrant points to its section with ``parent_id``."""

    __tablename__ = "document_sections"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    section_index: Mapped[int]
    location: Mapped[str | None] = mapped_column(String(500))
    # The original text and the generated description are kept apart.
    text: Mapped[str] = mapped_column(Text)
    context: Mapped[str] = mapped_column(Text)
