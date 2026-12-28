"""Add the state of the knowledge graph to documents."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        # Existing documents have no graph yet. It can be built without a new upload.
        batch.add_column(
            sa.Column("graph_status", sa.String(20), nullable=False, server_default="none")
        )
        batch.add_column(sa.Column("graph_error", sa.Text(), nullable=True))
        batch.add_column(
            sa.Column("graph_fact_count", sa.Integer(), nullable=False, server_default="0")
        )


def downgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.drop_column("graph_fact_count")
        batch.drop_column("graph_error")
        batch.drop_column("graph_status")
