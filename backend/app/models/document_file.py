"""The document_files table: the original files.

They are kept in the database, so the worker can read them without sharing a folder with the API,
and a backup of the database is complete. A table of its own keeps document queries small.
"""

from uuid import UUID

from sqlalchemy import ForeignKey, LargeBinary
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DocumentFile(Base):
    __tablename__ = "document_files"

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    content: Mapped[bytes] = mapped_column(LargeBinary)
