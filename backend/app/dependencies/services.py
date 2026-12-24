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
from app.retrieval.retriever import Retriever
from app.services.document_service import DocumentService
from app.services.rag_service import RagService


def get_resources(request: Request) -> Resources:
    resources: Resources = request.app.state.resources
    return resources


ResourcesDep = Annotated[Resources, Depends(get_resources)]


async def get_session(resources: ResourcesDep) -> AsyncIterator[AsyncSession]:
    async with resources.session_factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_document_service(
    session: SessionDep, resources: ResourcesDep, settings: SettingsDep
) -> DocumentService:
    return DocumentService(
        session,
        vector_store=resources.vector_store,
        max_upload_bytes=settings.max_upload_bytes,
    )


def get_ingestion_pipeline(resources: ResourcesDep, settings: SettingsDep) -> IngestionPipeline:
    return IngestionPipeline(
        session_factory=resources.session_factory,
        embeddings=resources.embeddings,
        vector_store=resources.vector_store,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )


def get_rag_service(resources: ResourcesDep, settings: SettingsDep) -> RagService:
    retriever = Retriever(
        embeddings=resources.embeddings,
        vector_store=resources.vector_store,
        default_top_k=settings.retrieval_top_k,
        score_threshold=settings.retrieval_score_threshold,
    )
    return RagService(retriever=retriever, chat=resources.chat)


DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
IngestionPipelineDep = Annotated[IngestionPipeline, Depends(get_ingestion_pipeline)]
RagServiceDep = Annotated[RagService, Depends(get_rag_service)]
