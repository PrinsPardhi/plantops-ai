"""Builds services for each request from the shared resources.

A route only declares what it needs, e.g. ``service: DocumentServiceDep``.
"""

from typing import Annotated

from fastapi import Depends

from app.dependencies.auth import CurrentUserDep
from app.dependencies.resources import ResourcesDep, SessionDep
from app.dependencies.settings import SettingsDep
from app.ingestion.pipeline import IngestionPipeline
from app.services.document_service import DocumentService
from app.services.graph_service import GraphService
from app.services.rag_service import RagService
from app.services.user_service import UserService


def get_tenant_id(user: CurrentUserDep) -> str:
    """The only place that decides whose documents a request may see.

    It must never come from a header or parameter, because anyone could change that.
    """
    return user.tenant_id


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


def get_user_service(session: SessionDep, tenant_id: TenantIdDep) -> UserService:
    return UserService(session, tenant_id=tenant_id)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]
GraphServiceDep = Annotated[GraphService, Depends(get_graph_service)]
DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
IngestionPipelineDep = Annotated[IngestionPipeline, Depends(get_ingestion_pipeline)]
RagServiceDep = Annotated[RagService, Depends(get_rag_service)]
