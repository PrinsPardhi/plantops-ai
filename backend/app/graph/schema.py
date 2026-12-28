"""What may exist in the graph. Everything else is rejected.

Labels and relation types cannot be Cypher parameters. They are only ever taken from these
enums, never from a user or a model, so no foreign text can become part of a query.
"""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class EntityType(StrEnum):
    MACHINE = "Machine"
    COMPONENT = "Component"
    INCIDENT = "Incident"
    MAINTENANCE_RECORD = "MaintenanceRecord"
    TECHNICIAN = "Technician"
    PLANT = "Plant"
    PRODUCTION_PROCESS = "ProductionProcess"


class RelationType(StrEnum):
    HAS_COMPONENT = "HAS_COMPONENT"
    EXPERIENCED = "EXPERIENCED"
    RELATED_TO = "RELATED_TO"
    RESOLVED = "RESOLVED"
    SERVICED = "SERVICED"
    REPLACED = "REPLACED"
    PERFORMED = "PERFORMED"
    LOCATED_IN = "LOCATED_IN"
    USED_FOR = "USED_FOR"


# The only allowed combination of start and end for each relation.
ENDPOINTS: dict[RelationType, tuple[EntityType, EntityType]] = {
    RelationType.HAS_COMPONENT: (EntityType.MACHINE, EntityType.COMPONENT),
    RelationType.EXPERIENCED: (EntityType.MACHINE, EntityType.INCIDENT),
    RelationType.RELATED_TO: (EntityType.INCIDENT, EntityType.COMPONENT),
    RelationType.RESOLVED: (EntityType.MAINTENANCE_RECORD, EntityType.INCIDENT),
    RelationType.SERVICED: (EntityType.MAINTENANCE_RECORD, EntityType.MACHINE),
    RelationType.REPLACED: (EntityType.MAINTENANCE_RECORD, EntityType.COMPONENT),
    RelationType.PERFORMED: (EntityType.TECHNICIAN, EntityType.MAINTENANCE_RECORD),
    RelationType.LOCATED_IN: (EntityType.MACHINE, EntityType.PLANT),
    RelationType.USED_FOR: (EntityType.MACHINE, EntityType.PRODUCTION_PROCESS),
}


@dataclass(frozen=True)
class Entity:
    """``key`` identifies the entity: two spellings with the same key are the same thing."""

    type: EntityType
    key: str
    name: str
    # The name as comparable words without codes. For "coolant filter F-80": coolant, filter.
    # Components of different machines with the same terms are of the same kind.
    terms: tuple[str, ...]


@dataclass(frozen=True)
class Mention:
    """A section names an entity."""

    entity: Entity
    section_id: UUID


@dataclass(frozen=True)
class Fact:
    """A checked relation, with the place it comes from."""

    source: Entity
    relation: RelationType
    target: Entity
    section_id: UUID
    # The words in the document that state this fact.
    quote: str
    confidence: float


@dataclass(frozen=True)
class DocumentGraph:
    mentions: list[Mention]
    facts: list[Fact]
    # Why proposals of the model were not accepted.
    rejections: list[str]
