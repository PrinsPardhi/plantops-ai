"""Typed inputs and results of the tools. The SDK publishes them to clients as JSON schemas."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.graph import FactResponse, SharedFailureResponse

SearchText = Annotated[str, Field(min_length=1, max_length=1000, description="What to look for")]
ResultLimit = Annotated[int, Field(ge=1, le=20, description="Maximum number of results")]
MachineCode = Annotated[
    str, Field(min_length=1, max_length=40, description="Machine code, for example EL-8")
]


class Passage(BaseModel):
    document_id: UUID
    file_name: str
    # Page, heading or sheet, if the document has them.
    location: str | None
    position: int
    text: str


class Passages(BaseModel):
    passages: list[Passage]


class DocumentText(BaseModel):
    document_id: UUID
    file_name: str
    passages: list[Passage]
    total_passages: int


class IncidentRecord(BaseModel):
    number: str
    machine: str
    occurred_on: date
    category: str
    cause: str | None
    downtime_hours: float | None


class MachineHistory(BaseModel):
    machine: str
    incidents: list[IncidentRecord]


class ProductionMetrics(BaseModel):
    month: date
    machine: str
    planned_hours: float
    downtime_hours: float
    parts_produced: int
    parts_scrapped: int
    oee_percent: float


class ProductionReport(BaseModel):
    months: list[ProductionMetrics]


class MaintenanceRecord(BaseModel):
    machine: str
    title: str
    description: str
    created_at: datetime


class MaintenanceRecords(BaseModel):
    records: list[MaintenanceRecord]


class RelatedComponents(BaseModel):
    entity: str
    components: list[str]
    facts: list[FactResponse]


class MachineConnections(BaseModel):
    connected: bool
    # The chain of facts between the two machines.
    facts: list[FactResponse]
    # Incidents on both machines that involve the same kind of component.
    shared_failures: list[SharedFailureResponse]
