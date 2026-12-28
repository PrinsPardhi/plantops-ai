"""Manufacturing data: machines, incidents, production figures and maintenance tasks."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKeyConstraint, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _belongs_to_machine() -> ForeignKeyConstraint:
    """Includes the tenant, so a row can never point to a machine of another plant."""
    return ForeignKeyConstraint(
        ["tenant_id", "machine_code"], ["machines.tenant_id", "machines.code"]
    )


class Machine(Base):
    __tablename__ = "machines"

    tenant_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    description: Mapped[str] = mapped_column(String(200))
    hall: Mapped[str] = mapped_column(String(40))


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (_belongs_to_machine(),)

    tenant_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    number: Mapped[str] = mapped_column(String(40), primary_key=True)
    machine_code: Mapped[str] = mapped_column(String(40))
    occurred_on: Mapped[date]
    category: Mapped[str] = mapped_column(String(80))
    # Unknown until somebody has found it out.
    cause: Mapped[str | None] = mapped_column(String(200))
    downtime_hours: Mapped[float | None]


class ProductionMonth(Base):
    __tablename__ = "production_months"
    __table_args__ = (_belongs_to_machine(),)

    tenant_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    machine_code: Mapped[str] = mapped_column(String(40), primary_key=True)
    # The first day of the month.
    month: Mapped[date] = mapped_column(primary_key=True)
    planned_hours: Mapped[float]
    downtime_hours: Mapped[float]
    parts_produced: Mapped[int]
    parts_scrapped: Mapped[int]
    oee_percent: Mapped[float]


class MaintenanceTask(Base):
    """Work that an agent proposed and a person approved."""

    __tablename__ = "maintenance_tasks"
    __table_args__ = (_belongs_to_machine(),)

    # The ID of the workflow run, so repeating a step can never create a second task.
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    machine_code: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    approved_by: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
