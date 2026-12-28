"""Knowledge graph endpoints. They only read; documents are the only way to add facts."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.dependencies.services import GraphServiceDep
from app.graph.schema import RelationType
from app.schemas.graph import (
    ConnectionResponse,
    EntityResponse,
    FactResponse,
    IncidentResponse,
    SharedFailureResponse,
)

router = APIRouter(prefix="/graph", tags=["graph"])

Text = Annotated[str, Query(min_length=1, max_length=200)]


@router.get("/entities")
async def search_entities(text: Text, service: GraphServiceDep) -> list[EntityResponse]:
    """Find machines, components, incidents and so on that are named in a text."""
    return await service.search_entities(text)


@router.get("/relationships")
async def list_relationships(
    key: Text, service: GraphServiceDep, relation: RelationType | None = None
) -> list[FactResponse]:
    """List all facts about one entity."""
    return await service.list_relationships(key, relation)


@router.get("/incidents/{key}")
async def explore_incident(key: str, service: GraphServiceDep) -> IncidentResponse:
    """Show the machine, components and maintenance records of an incident."""
    return await service.explore_incident(key)


@router.get("/connection")
async def find_connection(
    first: Text, second: Text, service: GraphServiceDep
) -> ConnectionResponse:
    """Show how two entities are connected."""
    return await service.find_connection(first, second)


@router.get("/shared-failures")
async def list_shared_failures(service: GraphServiceDep) -> list[SharedFailureResponse]:
    """List kinds of components that caused incidents on more than one machine."""
    return await service.find_shared_failures()
