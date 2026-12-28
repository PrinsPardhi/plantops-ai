"""Agent endpoints. Both answer with server-sent events, see app/agents/events.py."""

from collections.abc import AsyncIterator
from uuid import UUID, uuid4

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.agents.events import AgentEvent
from app.dependencies.services import AgentServiceFactoryDep
from app.schemas.agent import AgentRequest, ResumeRequest

router = APIRouter(prefix="/agents/runs", tags=["agents"])


@router.post("", response_class=StreamingResponse)
async def start_run(request: AgentRequest, create: AgentServiceFactoryDep) -> StreamingResponse:
    """Let the agents answer a question."""
    return _to_response(create(uuid4()).start(request.question, request.document_ids))


@router.post("/{run_id}/resume", response_class=StreamingResponse)
async def resume_run(
    run_id: UUID, request: ResumeRequest, create: AgentServiceFactoryDep
) -> StreamingResponse:
    """Approve or reject a proposed task, or continue a run after an error."""
    service = create(run_id)
    await service.check_resume(request.approved)
    return _to_response(service.resume(request.approved))


def _to_response(events: AsyncIterator[AgentEvent]) -> StreamingResponse:
    async def encode() -> AsyncIterator[str]:
        async for event in events:
            yield f"data: {event.model_dump_json()}\n\n"

    return StreamingResponse(
        encode(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
