"""Document endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, UploadFile, status

from app.auth.permissions import Permission
from app.dependencies.auth import require
from app.dependencies.resources import ResourcesDep
from app.dependencies.services import DocumentServiceDep, IngestionPipelineDep
from app.dependencies.settings import SettingsDep
from app.schemas.document import DocumentListResponse, DocumentResponse

router = APIRouter(prefix="/documents", tags=["documents"])

CAN_MANAGE = [Depends(require(Permission.MANAGE_DOCUMENTS))]


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED, dependencies=CAN_MANAGE)
async def upload_document(
    file: UploadFile,
    service: DocumentServiceDep,
    pipeline: IngestionPipelineDep,
    settings: SettingsDep,
    background_tasks: BackgroundTasks,
) -> DocumentResponse:
    """Accept a file and process it in the background. Poll the document for its status."""
    # One extra byte is enough to notice that a file is too large without reading all of it.
    content = await file.read(settings.max_upload_bytes + 1)
    document = await service.register_upload(file.filename, content)
    background_tasks.add_task(pipeline.run, document.id, content)
    return DocumentResponse.model_validate(document)


@router.get("")
async def list_documents(
    service: DocumentServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentListResponse:
    documents, total = await service.list_page(limit=limit, offset=offset)
    items = [DocumentResponse.model_validate(document) for document in documents]
    return DocumentListResponse(items=items, total=total)


@router.get("/{document_id}")
async def read_document(document_id: UUID, service: DocumentServiceDep) -> DocumentResponse:
    return DocumentResponse.model_validate(await service.get(document_id))


@router.post("/{document_id}/graph", status_code=status.HTTP_202_ACCEPTED, dependencies=CAN_MANAGE)
async def rebuild_graph(
    document_id: UUID,
    service: DocumentServiceDep,
    resources: ResourcesDep,
    background_tasks: BackgroundTasks,
) -> DocumentResponse:
    """Build the knowledge graph of a document again, for example after an error."""
    document = await service.start_graph_rebuild(document_id)
    if resources.graph_indexer:
        background_tasks.add_task(resources.graph_indexer.run, document.id)
    return DocumentResponse.model_validate(document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=CAN_MANAGE)
async def delete_document(document_id: UUID, service: DocumentServiceDep) -> None:
    """Remove the document and all its chunks."""
    await service.delete(document_id)
