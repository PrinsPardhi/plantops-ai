"""Graph MCP server: explore relations in the knowledge graph. No tool accepts Cypher."""

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from app.core.exceptions import AppError
from app.graph.schema import EntityType
from app.mcp.schemas import MachineCode, MachineConnections, RelatedComponents
from app.mcp.services import ToolServices
from app.schemas.graph import EntityResponse, IncidentResponse
from app.services.graph_service import GraphService

EntityName = Annotated[
    str,
    Field(min_length=1, max_length=200, description="Code or name, for example EL-8 or F-80"),
]
IncidentNumber = Annotated[
    str, Field(min_length=1, max_length=40, description="For example INC-2026-0127")
]


def register_tools(server: MCPServer, services: ToolServices) -> None:
    @server.tool()
    async def find_related_components(entity: EntityName) -> RelatedComponents:
        """Find components that are directly related to a machine, incident or repair."""
        async with services.open() as tenant:
            found = await _find_entity(tenant.graph, entity)
            facts = [
                fact
                for fact in await tenant.graph.list_relationships(found.key)
                if EntityType.COMPONENT in (fact.source_type, fact.target_type)
            ]
            names = {
                name
                for fact in facts
                for entity_type, name in (
                    (fact.source_type, fact.source_name),
                    (fact.target_type, fact.target_name),
                )
                if entity_type is EntityType.COMPONENT
            }
            return RelatedComponents(
                entity=found.name, components=sorted(names - {found.name}), facts=facts
            )

    @server.tool()
    async def find_incident_relationships(incident: IncidentNumber) -> IncidentResponse:
        """Find the machine, the components and the repair that belong to an incident."""
        async with services.open() as tenant:
            found = await _find_entity(tenant.graph, incident, EntityType.INCIDENT)
            return await tenant.graph.explore_incident(found.key)

    @server.tool()
    async def find_machine_connections(
        first_machine: MachineCode, second_machine: MachineCode
    ) -> MachineConnections:
        """Find out how two machines are connected, including failures that both had."""
        async with services.open() as tenant:
            first = await _find_entity(tenant.graph, first_machine, EntityType.MACHINE)
            second = await _find_entity(tenant.graph, second_machine, EntityType.MACHINE)
            connection = await tenant.graph.find_connection(first.key, second.key)
            shared = await tenant.graph.find_shared_failures()
            return MachineConnections(
                connected=connection.connected,
                facts=connection.facts,
                shared_failures=[
                    failure for failure in shared if {first.key, second.key} <= {*failure.machines}
                ],
            )


async def _find_entity(
    graph: GraphService, name: str, entity_type: EntityType | None = None
) -> EntityResponse:
    for entity in await graph.search_entities(name):
        if entity_type is None or entity.type is entity_type:
            return entity
    raise AppError(
        f"The knowledge graph does not contain {name}.", code="entity_not_found", status_code=404
    )
