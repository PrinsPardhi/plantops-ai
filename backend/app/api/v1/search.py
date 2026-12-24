"""Search endpoint: shows what retrieval finds, without asking the model for an answer."""

from fastapi import APIRouter

from app.dependencies.services import RagServiceDep
from app.schemas.search import SearchRequest, SearchResponse

router = APIRouter(prefix="/search", tags=["search"])


@router.post("")
async def search_documents(request: SearchRequest, service: RagServiceDep) -> SearchResponse:
    """Return the chunks with all their scores and the diagnostics of every stage."""
    return await service.search(request)
