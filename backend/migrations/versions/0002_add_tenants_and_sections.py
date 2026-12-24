"""Add tenants and parent sections.

Documents from Phase 1 have no sections and are not in the new search indexes. They are
marked as failed, so the user sees that they need to be uploaded again.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The name PostgreSQL gave to the unnamed constraint of the first migration.
OLD_CONSTRAINT = "documents_sha256_key"
NAMING = {"uq": "%(table_name)s_%(column_0_name)s_key"}


def upgrade() -> None:
    op.create_table(
        "document_sections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("section_index", sa.Integer(), nullable=False),
        sa.Column("location", sa.String(500), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("context", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_sections_document_id", "document_sections", ["document_id"])

    # Batch mode is needed for SQLite, which cannot change constraints directly.
    with op.batch_alter_table("documents", naming_convention=NAMING) as batch:
        batch.add_column(
            sa.Column("tenant_id", sa.String(64), nullable=False, server_default="default")
        )
        batch.drop_constraint(OLD_CONSTRAINT, type_="unique")
        # Two tenants may own the same file without learning about each other.
        batch.create_unique_constraint("uq_documents_tenant_sha256", ["tenant_id", "sha256"])

    op.execute(
        "UPDATE documents SET status = 'failed', chunk_count = 0, "
        "error_message = 'The search was improved. Upload this file again to use it.'"
    )


def downgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint("uq_documents_tenant_sha256", type_="unique")
        batch.create_unique_constraint(OLD_CONSTRAINT, ["sha256"])
        batch.drop_column("tenant_id")
    op.drop_index("ix_document_sections_document_id", "document_sections")
    op.drop_table("document_sections")
