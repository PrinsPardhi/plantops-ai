"""Agent endpoints. Both answer with server-sent events, see app/agents/events.py."""

from uuid import UUID, uuid4

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.api.server_sent_events import to_event_stream
from app.dependencies.services import AgentServiceFactoryDep
from app.dependencies.settings import SettingsDep
from app.schemas.agent import AgentRequest, ResumeRequest

router = APIRouter(prefix="/agents/runs", tags=["agents"])


@router.post("", response_class=StreamingResponse)
async def start_run(
    request: AgentRequest, create: AgentServiceFactoryDep, settings: SettingsDep
) -> StreamingResponse:
    """Let the agents answer a question."""
    events = create(uuid4()).start(request.question, request.document_ids)
    return to_event_stream(events, settings)


@router.post("/{run_id}/resume", response_class=StreamingResponse)
async def resume_run(
    run_id: UUID,
    request: ResumeRequest,
    create: AgentServiceFactoryDep,
    settings: SettingsDep,
) -> StreamingResponse:
    """Approve or reject a proposed task, or continue a run after an error."""
    service = create(run_id)
    await service.check_resume(request.approved)
    return to_event_stream(service.resume(request.approved), settings)
