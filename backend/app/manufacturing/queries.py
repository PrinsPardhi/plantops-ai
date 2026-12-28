"""The only questions that can be asked about the manufacturing tables.

A language model chooses one of these queries and fills in its values. It never writes SQL, so it
cannot read another table, another tenant, or change anything.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, Select, func, select

from app.models.manufacturing import Incident, Machine, MaintenanceTask, ProductionMonth

MAX_ROWS = 100

# A SELECT with any number of columns.
type Statement = Select[*tuple[Any, ...]]


class QueryName(StrEnum):
    MACHINES = "machines"
    INCIDENTS = "incidents"
    PRODUCTION = "production"
    MACHINE_RANKING = "machine_ranking"
    MAINTENANCE_TASKS = "maintenance_tasks"


class Metric(StrEnum):
    DOWNTIME_HOURS = "downtime_hours"
    SCRAP_PERCENT = "scrap_percent"
    OEE_PERCENT = "oee_percent"
    INCIDENT_COUNT = "incident_count"


class DataQuery(BaseModel):
    name: QueryName
    # Empty means all machines.
    machines: list[str] = Field(default_factory=list, max_length=20)
    date_from: date | None = None
    date_to: date | None = None
    # Only used by machine_ranking.
    metric: Metric = Metric.DOWNTIME_HOURS

    @property
    def machine_codes(self) -> list[str]:
        return sorted({code.strip().upper() for code in self.machines})


# Shown to the language model, so it can choose.
DESCRIPTIONS = {
    QueryName.MACHINES: "List of machines with description and hall.",
    QueryName.INCIDENTS: "Incidents with machine, date, category, cause and downtime hours.",
    QueryName.PRODUCTION: "Monthly figures per machine: planned hours, downtime hours, parts "
    "produced, parts scrapped, OEE percent.",
    QueryName.MACHINE_RANKING: "Machines ordered by one metric, highest value first.",
    QueryName.MAINTENANCE_TASKS: "Maintenance tasks that were created from approved proposals.",
}


@dataclass(frozen=True)
class DataTable:
    query: DataQuery
    columns: list[str]
    rows: list[tuple[Any, ...]]


def build_statement(query: DataQuery, tenant_id: str) -> Statement:
    """Every statement is limited to one tenant and a fixed number of rows."""
    return _BUILDERS[query.name](query, tenant_id).limit(MAX_ROWS)


def _machines(query: DataQuery, tenant_id: str) -> Statement:
    return (
        select(Machine.code.label("machine"), Machine.description, Machine.hall)
        .where(Machine.tenant_id == tenant_id, *_only_machines(Machine.code, query))
        .order_by(Machine.code)
    )


def _incidents(query: DataQuery, tenant_id: str) -> Statement:
    return (
        select(
            Incident.number,
            Incident.machine_code.label("machine"),
            Incident.occurred_on,
            Incident.category,
            Incident.cause,
            Incident.downtime_hours,
        )
        .where(Incident.tenant_id == tenant_id, *_incident_filters(query))
        .order_by(Incident.occurred_on, Incident.number)
    )


def _production(query: DataQuery, tenant_id: str) -> Statement:
    month = ProductionMonth
    return (
        select(
            month.month,
            month.machine_code.label("machine"),
            month.planned_hours,
            month.downtime_hours,
            month.parts_produced,
            month.parts_scrapped,
            month.oee_percent,
        )
        .where(month.tenant_id == tenant_id, *_month_filters(query))
        .order_by(month.month, month.machine_code)
    )


def _machine_ranking(query: DataQuery, tenant_id: str) -> Statement:
    if query.metric is Metric.INCIDENT_COUNT:
        count = func.count().label(query.metric)
        return (
            select(Incident.machine_code.label("machine"), count)
            .where(Incident.tenant_id == tenant_id, *_incident_filters(query))
            .group_by(Incident.machine_code)
            .order_by(count.desc(), Incident.machine_code)
        )
    month = ProductionMonth
    values: dict[Metric, ColumnElement[Any]] = {
        Metric.DOWNTIME_HOURS: func.sum(month.downtime_hours),
        # nullif: a machine that produced nothing has no scrap rate, and must not cause an error.
        Metric.SCRAP_PERCENT: func.sum(month.parts_scrapped)
        * 100.0
        / func.nullif(func.sum(month.parts_produced), 0),
        Metric.OEE_PERCENT: func.avg(month.oee_percent),
    }
    value = values[query.metric].label(query.metric)
    return (
        select(month.machine_code.label("machine"), value)
        .where(month.tenant_id == tenant_id, *_month_filters(query))
        .group_by(month.machine_code)
        .order_by(value.desc(), month.machine_code)
    )


def _maintenance_tasks(query: DataQuery, tenant_id: str) -> Statement:
    task = MaintenanceTask
    return (
        select(task.machine_code.label("machine"), task.title, task.description, task.created_at)
        .where(task.tenant_id == tenant_id, *_only_machines(task.machine_code, query))
        .order_by(task.created_at.desc())
    )


def _only_machines(column: Any, query: DataQuery) -> list[ColumnElement[bool]]:  # noqa: ANN401
    return [column.in_(query.machine_codes)] if query.machine_codes else []


def _incident_filters(query: DataQuery) -> list[ColumnElement[bool]]:
    filters = _only_machines(Incident.machine_code, query)
    if query.date_from:
        filters.append(Incident.occurred_on >= query.date_from)
    if query.date_to:
        filters.append(Incident.occurred_on <= query.date_to)
    return filters


def _month_filters(query: DataQuery) -> list[ColumnElement[bool]]:
    filters = _only_machines(ProductionMonth.machine_code, query)
    if query.date_from:
        # "From 12 August" includes the figures for August.
        filters.append(ProductionMonth.month >= query.date_from.replace(day=1))
    if query.date_to:
        filters.append(ProductionMonth.month <= query.date_to)
    return filters


_BUILDERS: dict[QueryName, Callable[[DataQuery, str], Statement]] = {
    QueryName.MACHINES: _machines,
    QueryName.INCIDENTS: _incidents,
    QueryName.PRODUCTION: _production,
    QueryName.MACHINE_RANKING: _machine_ranking,
    QueryName.MAINTENANCE_TASKS: _maintenance_tasks,
}
