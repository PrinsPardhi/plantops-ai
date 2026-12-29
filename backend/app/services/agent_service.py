"""Starts, pauses and continues runs of the agent workflow."""

import logging
import time
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from app.agents.events import (
    AgentAnswer,
    AgentEvent,
    AnswerEvent,
    ApprovalEvent,
    FailedEvent,
    SourceResponse,
    StartedEvent,
)
from app.agents.state import AgentContext, AgentState, ReviewStatus
from app.agents.workflow import AgentWorkflow
from app.core.exceptions import AppError
from app.core.request_context import request_id_var
from app.observability.metrics import AGENT_RUN_DURATION, AGENT_RUNS, APPROVALS
from app.schemas.error import ErrorDetail

logger = logging.getLogger(__name__)

# A second safety net next to max_rounds: LangGraph stops after this many steps.
MAX_STEPS = 30


class AgentService:
    """Works for one run of one user. The context contains the tools and permissions."""

    def __init__(self, workflow: AgentWorkflow, context: AgentContext) -> None:
        self._workflow = workflow
        self._context = context
        self._config: RunnableConfig = {
            "configurable": {"thread_id": str(context.run_id)},
            "recursion_limit": MAX_STEPS,
        }

    async def start(self, question: str, document_ids: list[UUID]) -> AsyncIterator[AgentEvent]:
        state = AgentState(
            request_id=request_id_var.get(),
            user_id=str(self._context.user_id),
            tenant_id=self._context.tenant_id,
            question=question,
            document_ids=[str(document_id) for document_id in document_ids],
            stage="planning",
            intent="",
            tasks=[],
            round=0,
            selected_agents=[],
            outputs=[],
            evidence=[],
            errors=[],
            findings=[],
            review_status=ReviewStatus.NONE.value,
            draft=None,
            approved=None,
            answer="",
            citations=[],
        )
        yield StartedEvent(run_id=self._context.run_id)
        async for event in self._run(state):
            yield event

    async def check_resume(self, approved: bool | None) -> None:
        """Raise an error before the response starts if this run cannot be continued."""
        snapshot = await self._workflow.aget_state(self._config)
        state = snapshot.values
        is_owner = (
            state.get("user_id") == str(self._context.user_id)
            and state.get("tenant_id") == self._context.tenant_id
        )
        # The same answer for a foreign run and a missing one: neither is any of their business.
        if not is_owner or not snapshot.next:
            raise AppError(
                "This run does not exist or is already finished.",
                code="run_not_found",
                status_code=404,
            )
        if "wait_for_approval" in snapshot.next and approved is None:
            raise AppError(
                "This run is waiting for your decision.", code="decision_required", status_code=409
            )

    async def resume(self, approved: bool | None) -> AsyncIterator[AgentEvent]:
        """Continue after a decision, or repeat the step that failed."""
        # None makes LangGraph continue from the last saved step.
        command = None if approved is None else Command[Any](resume=approved)
        if approved is not None:
            APPROVALS.labels("approved" if approved else "rejected").inc()
        async for event in self._run(command):
            yield event

    async def _run(self, run_input: AgentState | Command[Any] | None) -> AsyncIterator[AgentEvent]:
        """End with exactly one answer, one error, or a request for approval."""
        started_at = time.perf_counter()
        # Stays like this if the user closes the page.
        outcome = "stopped"
        try:
            stream: AsyncIterator[Any] = self._workflow.astream(
                run_input,
                self._config,
                context=self._context,
                # "custom" are our own events, "updates" also reports a pause.
                stream_mode=["custom", "updates"],
                # Every step is saved before the next one starts.
                durability="sync",
            )
            async for mode, chunk in stream:
                if mode == "custom":
                    yield chunk
                elif "__interrupt__" in chunk:
                    yield ApprovalEvent.model_validate(chunk["__interrupt__"][0].value)
            snapshot = await self._workflow.aget_state(self._config)
            if snapshot.next:
                outcome = "waiting_for_approval"
                return
            outcome = "completed"
            self._log_result(snapshot.values)
            yield AnswerEvent(response=_to_answer(snapshot.values))
            await self._forget()
        except AppError as error:
            outcome = "failed"
            yield _to_failure(error.code, error.message)
        except TimeoutError:
            outcome = "failed"
            yield _to_failure("agent_timeout", "The agents took too long.")
        except Exception:
            outcome = "failed"
            # Status 200 is already sent, so the central exception handlers cannot help here.
            logger.exception("The agent workflow failed")
            yield _to_failure("internal_error", "An unexpected error occurred.")
        finally:
            AGENT_RUNS.labels(outcome).inc()
            AGENT_RUN_DURATION.observe(time.perf_counter() - started_at)

    async def _forget(self) -> None:
        """A finished run is not needed any more, and it contains text from documents."""
        checkpointer = self._workflow.checkpointer
        if checkpointer is not None and not isinstance(checkpointer, bool):
            await checkpointer.adelete_thread(str(self._context.run_id))

    def _log_result(self, state: dict[str, Any]) -> None:
        # Neither the question nor the answer is logged: they are user data.
        logger.info(
            "Agent run finished",
            extra={
                "context": {
                    "run_id": str(self._context.run_id),
                    "intent": state["intent"],
                    "agents": state["selected_agents"],
                    "outputs": state["outputs"],
                    "rounds": state["round"],
                    "review": state["review_status"],
                }
            },
        )


def _to_answer(state: dict[str, Any]) -> AgentAnswer:
    evidence = state["evidence"]
    return AgentAnswer(
        answer=state["answer"],
        grounded=bool(state["citations"]),
        review_status=ReviewStatus(state["review_status"]),
        citations=[
            SourceResponse(
                number=number,
                kind=evidence[number - 1]["kind"],
                title=evidence[number - 1]["title"],
                location=evidence[number - 1]["location"],
                excerpt=evidence[number - 1]["text"],
                document_id=evidence[number - 1]["document_id"],
                table=evidence[number - 1].get("table"),
            )
            for number in state["citations"]
        ],
        problems=[f"{error['agent']}: {error['message']}" for error in state["errors"]],
    )


def _to_failure(code: str, message: str) -> FailedEvent:
    return FailedEvent(
        error=ErrorDetail(code=code, message=message, request_id=request_id_var.get())
    )
