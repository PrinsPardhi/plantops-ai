"""Knowledge graph responses. Every fact names the document and the words it comes from."""

from uuid import UUID

from pydantic import BaseModel

from app.graph.schema import EntityType, RelationType


class EntityResponse(BaseModel):
    type: EntityType
    key: str
    name: str


class FactResponse(BaseModel):
    source_type: EntityType
    source: str
    source_name: str
    relation: RelationType
    target_type: EntityType
    target: str
    target_name: str
    document_id: UUID
    section_id: UUID
    quote: str
    confidence: float


class IncidentResponse(BaseModel):
    incident: str
    machines: list[str]
    components: list[str]
    maintenance_records: list[str]
    facts: list[FactResponse]


class ConnectionResponse(BaseModel):
    connected: bool
    # The chain of facts from the first entity to the second one.
    facts: list[FactResponse]


class SharedFailureResponse(BaseModel):
    """One kind of component that caused incidents on several machines."""

    components: list[str]
    machines: list[str]
    incidents: list[str]
