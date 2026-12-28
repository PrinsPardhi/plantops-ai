"""Keep the original files, and add document versions."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "document_files",
        sa.Column("document_id", sa.Uuid(), primary_key=True),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
    )
    # SQLite can only add a column with a changing default by copying the table.
    recreate = "always" if op.get_bind().dialect.name == "sqlite" else "auto"
    with op.batch_alter_table("documents", recreate=recreate) as batch:
        batch.add_column(sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(
            sa.Column(
                "status_changed_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            )
        )


def downgrade() -> None:
    # The older application does not know this status.
    op.execute(
        "UPDATE documents SET status = 'failed', error_message = 'Replaced by a newer version.' "
        "WHERE status = 'superseded'"
    )
    with op.batch_alter_table("documents") as batch:
        batch.drop_column("status_changed_at")
        batch.drop_column("version")
    op.drop_table("document_files")
