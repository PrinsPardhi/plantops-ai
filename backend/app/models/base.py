"""Base class for all database models."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Collects the table definitions that Alembic compares with the database."""
