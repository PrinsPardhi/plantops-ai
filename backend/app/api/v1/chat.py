"""Chat endpoints."""

from collections.abc import AsyncIterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.dependencies.services import RagServiceDep
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.rag_service import RagService

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("")
async def ask_question(request: ChatRequest, service: RagServiceDep) -> ChatResponse:
    """Answer in one piece."""
    return await service.answer(request)


@router.post("/stream", response_class=StreamingResponse)
async def stream_answer(request: ChatRequest, service: RagServiceDep) -> StreamingResponse:
    """Answer as server-sent events: many "token" events, then one "done" or "error" event."""
    return StreamingResponse(
        _to_server_sent_events(service, request),
        media_type="text/event-stream",
        # Proxies such as nginx would otherwise collect the events before passing them on.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _to_server_sent_events(service: RagService, request: ChatRequest) -> AsyncIterator[str]:
    async for event in service.stream(request):
        yield f"data: {event.model_dump_json()}\n\n"
