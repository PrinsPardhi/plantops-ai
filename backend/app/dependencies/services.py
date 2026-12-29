"""Builds services for each request from the shared resources.

A route only declares what it needs, e.g. ``service: DocumentServiceDep``.
"""

from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import BackgroundTasks, Depends

from app.agents.state import AgentContext
from app.auth.permissions import Permission
from app.dependencies.auth import CurrentUserDep
from app.dependencies.resources import ResourcesDep, SessionDep
from app.dependencies.settings import SettingsDep
from app.jobs.queue import CeleryQueue, InlineQueue, JobQueue
from app.services.agent_service import AgentService
from app.services.document_service import DocumentService
from app.services.graph_service import GraphService
from app.services.manufacturing_service import ManufacturingService
from app.services.quality_service import QualityService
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
        job_timeout_seconds=settings.queue.job_timeout_seconds,
    )


def get_job_queue(resources: ResourcesDep, background_tasks: BackgroundTasks) -> JobQueue:
    if resources.celery:
        return CeleryQueue(resources.celery)
    return InlineQueue(background_tasks, resources.jobs)


def get_rag_service(resources: ResourcesDep, tenant_id: TenantIdDep) -> RagService:
    return RagService(retrieval=resources.retrieval, chat=resources.chat, tenant_id=tenant_id)


def get_graph_service(
    resources: ResourcesDep, tenant_id: TenantIdDep, settings: SettingsDep
) -> GraphService:
    return GraphService(resources.graph, tenant_id=tenant_id, settings=settings.graph)


def get_user_service(session: SessionDep, tenant_id: TenantIdDep) -> UserService:
    return UserService(session, tenant_id=tenant_id)


def get_quality_service(session: SessionDep, user: CurrentUserDep) -> QualityService:
    return QualityService(session, tenant_id=user.tenant_id, user_id=user.id)


type AgentServiceFactory = Callable[[UUID], AgentService]


def get_agent_service_factory(
    resources: ResourcesDep, user: CurrentUserDep, settings: SettingsDep
) -> AgentServiceFactory:
    """Agents only get tools that are limited to the tenant and permissions of the user."""

    def create(run_id: UUID) -> AgentService:
        context = AgentContext(
            run_id=run_id,
            tenant_id=user.tenant_id,
            user_id=user.id,
            can_create_tasks=Permission.CREATE_TASKS in user.permissions,
            chat=resources.chat,
            retrieval=resources.retrieval,
            graph=GraphService(resources.graph, tenant_id=user.tenant_id, settings=settings.graph)
            if resources.graph
            else None,
            manufacturing=ManufacturingService(resources.session_factory, user.tenant_id),
            tools=resources.mcp_client.for_user(user.token.get_secret_value())
            if resources.mcp_client
            else None,
            settings=settings.agents,
        )
        return AgentService(resources.agent_workflow, context)

    return create


AgentServiceFactoryDep = Annotated[AgentServiceFactory, Depends(get_agent_service_factory)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
GraphServiceDep = Annotated[GraphService, Depends(get_graph_service)]
DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
JobQueueDep = Annotated[JobQueue, Depends(get_job_queue)]
QualityServiceDep = Annotated[QualityService, Depends(get_quality_service)]
RagServiceDep = Annotated[RagService, Depends(get_rag_service)]
