"""Sends events to the browser while they happen."""

from collections.abc import AsyncIterator
from typing import Literal

from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.config.settings import Settings
from app.observability.tracing import get_trace_id


class TraceEvent(BaseModel):
    """Always the first event, so a failed answer can be examined as well."""

    type: Literal["trace"] = "trace"
    trace_id: str
    # Where an engineer can open the trace. None if no trace tool is configured.
    url: str | None


def to_event_stream(events: AsyncIterator[BaseModel], settings: Settings) -> StreamingResponse:
    async def encode() -> AsyncIterator[str]:
        if trace_id := get_trace_id():
            page = settings.observability.trace_page_url
            url = page.replace("{trace_id}", trace_id) if page else None
            yield _format(TraceEvent(trace_id=trace_id, url=url))
        async for event in events:
            yield _format(event)

    return StreamingResponse(
        encode(),
        media_type="text/event-stream",
        # Proxies such as nginx would otherwise collect the events before passing them on.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _format(event: BaseModel) -> str:
    return f"data: {event.model_dump_json()}\n\n"
