"""Chat endpoints."""

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.api.server_sent_events import to_event_stream
from app.dependencies.services import RagServiceDep
from app.dependencies.settings import SettingsDep
from app.schemas.chat import ChatRequest, ChatResponse

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("")
async def ask_question(request: ChatRequest, service: RagServiceDep) -> ChatResponse:
    """Answer in one piece."""
    return await service.answer(request)


@router.post("/stream", response_class=StreamingResponse)
async def stream_answer(
    request: ChatRequest, service: RagServiceDep, settings: SettingsDep
) -> StreamingResponse:
    """Answer as server-sent events: "trace", many "token" events, then one "done" or "error"."""
    return to_event_stream(service.stream(request), settings)
