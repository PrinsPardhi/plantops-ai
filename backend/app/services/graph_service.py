"""Lets users and tools explore the knowledge graph of their tenant."""

from app.config.graph import GraphSettings
from app.core.exceptions import AppError
from app.graph.normalization import find_codes
from app.graph.repository import GraphRepository, Row
from app.graph.schema import EntityType, RelationType
from app.retrieval.tokenizer import tokenize
from app.schemas.graph import (
    ConnectionResponse,
    EntityResponse,
    FactResponse,
    IncidentResponse,
    SharedFailureResponse,
)

CONNECTION_MAX_HOPS = 6


class GraphService:
    def __init__(
        self, repository: GraphRepository | None, *, tenant_id: str, settings: GraphSettings
    ) -> None:
        self._optional_repository = repository
        self._tenant_id = tenant_id
        self._settings = settings

    @property
    def _repository(self) -> GraphRepository:
        if self._optional_repository is None:
            raise AppError(
                "The knowledge graph is switched off.", code="graph_disabled", status_code=503
            )
        return self._optional_repository

    async def search_entities(self, text: str) -> list[EntityResponse]:
        rows = await self._repository.find_entities(
            self._tenant_id, keys=find_codes(text), terms=tokenize(text)
        )
        return [EntityResponse.model_validate(row) for row in rows]

    async def list_relationships(
        self, key: str, relation: RelationType | None = None
    ) -> list[FactResponse]:
        rows = await self._repository.find_relationships(self._tenant_id, key, relation=relation)
        return _to_facts(rows)

    async def explore_incident(self, key: str) -> IncidentResponse:
        """Collect what is known about an incident, including its machine and its repair."""
        rows = await self._repository.find_connected_facts(
            self._tenant_id, [key], max_hops=min(2, self._settings.max_hops)
        )
        direct = [row for row in rows if key in (row["source"], row["target"])]
        if not direct:
            raise AppError(
                "The incident is not in the knowledge graph.",
                code="incident_not_found",
                status_code=404,
            )
        return IncidentResponse(
            incident=key,
            machines=_names(direct, EntityType.MACHINE),
            components=_names(direct, EntityType.COMPONENT),
            maintenance_records=_names(direct, EntityType.MAINTENANCE_RECORD),
            facts=_to_facts(rows),
        )

    async def find_connection(self, first_key: str, second_key: str) -> ConnectionResponse:
        rows = await self._repository.find_connection(
            self._tenant_id, first_key, second_key, max_hops=CONNECTION_MAX_HOPS
        )
        return ConnectionResponse(connected=bool(rows), facts=_to_facts(rows))

    async def find_shared_failures(self) -> list[SharedFailureResponse]:
        rows = await self._repository.find_shared_failures(self._tenant_id)
        return [SharedFailureResponse.model_validate(row) for row in rows]


def _to_facts(rows: list[Row]) -> list[FactResponse]:
    return [FactResponse.model_validate(row) for row in rows]


def _names(rows: list[Row], entity_type: EntityType) -> list[str]:
    return sorted(
        {
            row[f"{side}_name"]
            for row in rows
            for side in ("source", "target")
            if row[f"{side}_type"] == entity_type
        }
    )
