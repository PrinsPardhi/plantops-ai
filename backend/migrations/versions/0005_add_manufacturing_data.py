"""Add machines, incidents, production figures and maintenance tasks."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "machines",
        sa.Column("tenant_id", sa.String(64), primary_key=True),
        sa.Column("code", sa.String(40), primary_key=True),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("hall", sa.String(40), nullable=False),
    )
    op.create_table(
        "incidents",
        sa.Column("tenant_id", sa.String(64), primary_key=True),
        sa.Column("number", sa.String(40), primary_key=True),
        sa.Column("machine_code", sa.String(40), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("cause", sa.String(200), nullable=True),
        sa.Column("downtime_hours", sa.Double(), nullable=True),
        _belongs_to_machine(),
    )
    op.create_table(
        "production_months",
        sa.Column("tenant_id", sa.String(64), primary_key=True),
        sa.Column("machine_code", sa.String(40), primary_key=True),
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("planned_hours", sa.Double(), nullable=False),
        sa.Column("downtime_hours", sa.Double(), nullable=False),
        sa.Column("parts_produced", sa.Integer(), nullable=False),
        sa.Column("parts_scrapped", sa.Integer(), nullable=False),
        sa.Column("oee_percent", sa.Double(), nullable=False),
        _belongs_to_machine(),
    )
    op.create_table(
        "maintenance_tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("machine_code", sa.String(40), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("approved_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        _belongs_to_machine(),
    )
    op.create_index("ix_maintenance_tasks_tenant_id", "maintenance_tasks", ["tenant_id"])


def downgrade() -> None:
    for table in ("maintenance_tasks", "production_months", "incidents", "machines"):
        op.drop_table(table)


def _belongs_to_machine() -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", "machine_code"], ["machines.tenant_id", "machines.code"]
    )
