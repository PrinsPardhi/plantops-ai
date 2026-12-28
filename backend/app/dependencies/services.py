"""Builds services for each request from the shared resources.

A route only declares what it needs, e.g. ``service: DocumentServiceDep``.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.resources import Resources
from app.dependencies.settings import SettingsDep
from app.ingestion.pipeline import IngestionPipeline
from app.services.document_service import DocumentService
from app.services.graph_service import GraphService
from app.services.rag_service import RagService


def get_resources(request: Request) -> Resources:
    resources: Resources = request.app.state.resources
    return resources


ResourcesDep = Annotated[Resources, Depends(get_resources)]


async def get_session(resources: ResourcesDep) -> AsyncIterator[AsyncSession]:
    async with resources.session_factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_tenant_id(settings: SettingsDep) -> str:
    """The only place that decides whose documents a request may see.

    Once sign-in exists, this must return the tenant of the signed-in user. It must never
    come from an unchecked header or parameter, because anyone could change that.
    """
    return settings.default_tenant_id


TenantIdDep = Annotated[str, Depends(get_tenant_id)]


def get_document_service(
    session: SessionDep,
    resources: ResourcesDep,
    tenant_id: TenantIdDep,
    settings: SettingsDep,
) -> DocumentService:
    return DocumentService(
        session,
        tenant_id=tenant_id,
        search_index=resources.search_index,
        graph=resources.graph,
        max_upload_bytes=settings.max_upload_bytes,
    )


def get_ingestion_pipeline(resources: ResourcesDep) -> IngestionPipeline:
    return resources.ingestion


def get_rag_service(resources: ResourcesDep, tenant_id: TenantIdDep) -> RagService:
    return RagService(retrieval=resources.retrieval, chat=resources.chat, tenant_id=tenant_id)


def get_graph_service(
    resources: ResourcesDep, tenant_id: TenantIdDep, settings: SettingsDep
) -> GraphService:
    return GraphService(resources.graph, tenant_id=tenant_id, settings=settings.graph)


GraphServiceDep = Annotated[GraphService, Depends(get_graph_service)]
DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
IngestionPipelineDep = Annotated[IngestionPipeline, Depends(get_ingestion_pipeline)]
RagServiceDep = Annotated[RagService, Depends(get_rag_service)]
