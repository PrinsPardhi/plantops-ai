"""Turns a function that gathers evidence into a node of the workflow.

Adds what all of them need: progress, a time limit, retries, and an error that does not stop
the other agents.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any, Protocol
from uuid import uuid4

from langgraph.runtime import Runtime
from sqlalchemy.exc import SQLAlchemyError

from app.agents.events import StepEvent, StepStatus
from app.agents.state import AgentContext, AgentError, AgentName, Evidence, WorkerInput
from app.agents.tools import gather_with_tool
from app.core.exceptions import AppError
from app.observability.metrics import AGENT_RETRIES

logger = logging.getLogger(__name__)

type Gather = Callable[[WorkerInput, AgentContext], Awaitable[list[Evidence]]]


class WorkerNode(Protocol):
    async def __call__(
        self, state: WorkerInput, runtime: Runtime[AgentContext]
    ) -> dict[str, Any]: ...


def is_temporary(error: Exception) -> bool:
    """Repeating a request that was refused as wrong would only waste time."""
    return not isinstance(error, AppError) or error.status_code >= 500


def create_worker(agent: AgentName, gather: Gather) -> WorkerNode:
    async def worker(state: WorkerInput, runtime: Runtime[AgentContext]) -> dict[str, Any]:
        settings = runtime.context.settings
        tool = state["task"]["tool"]
        task_id = uuid4().hex

        def report(status: StepStatus, message: str, sources: list[str] | None = None) -> None:
            runtime.stream_writer(
                StepEvent(
                    agent=agent,
                    task_id=task_id,
                    tool=tool,
                    status=status,
                    message=message,
                    sources=sources or [],
                )
            )

        report(StepStatus.RUNNING, state["task"]["instruction"])
        attempt = 1
        last_error: str | None = None
        while True:
            try:
                async with asyncio.timeout(settings.tool_timeout_seconds):
                    if tool:
                        evidence = await gather_with_tool(
                            tool, state, runtime.context, last_error=last_error
                        )
                    else:
                        evidence = await gather(state, runtime.context)
                break
            # TimeoutError is an OSError.
            except (AppError, SQLAlchemyError, OSError) as error:
                message = error.message if isinstance(error, AppError) else "It did not respond."
                logger.warning(
                    "Agent failed",
                    extra={
                        "context": {
                            "agent": agent,
                            "attempt": attempt,
                            "error": type(error).__name__,
                        }
                    },
                )
                if attempt >= settings.tool_attempts or not is_temporary(error):
                    report(StepStatus.FAILED, message)
                    return {
                        "errors": [AgentError(agent=agent, message=message)],
                        "outputs": [f"{agent}: failed"],
                    }
                AGENT_RETRIES.labels(agent).inc()
                report(StepStatus.RETRYING, message)
                await asyncio.sleep(settings.retry_delay_seconds * attempt)
                attempt += 1
                last_error = message
        report(
            StepStatus.DONE, f"Sources found: {len(evidence)}", [item["title"] for item in evidence]
        )
        return {"evidence": evidence, "outputs": [f"{agent}: {len(evidence)} sources"]}

    return worker
