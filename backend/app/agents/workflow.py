"""Connects the agents to one LangGraph workflow.

START -> supervisor -> research, sql, graph (in parallel, only those needed)
                           -> analysis -> reviewer -> answer -> END
                                ^            |
                                |            v  evidence is missing (limited rounds)
                                +--- research, sql, graph

         supervisor -> draft_task -> wait_for_approval -> save_task -> END
"""

import functools
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy, Send

from app.agents.analysis import analysis
from app.agents.answer import answer
from app.agents.graph import gather_relations
from app.agents.research import gather_documents
from app.agents.reviewer import reviewer
from app.agents.sql import gather_data
from app.agents.state import (
    AgentContext,
    AgentName,
    AgentState,
    Intent,
    ReviewStatus,
    WorkerInput,
)
from app.agents.supervisor import supervisor
from app.agents.task_planner import draft_task, save_task, wait_for_approval
from app.agents.worker import Gather, create_worker, is_temporary
from app.observability.metrics import AGENT_STEP_DURATION
from app.observability.tracing import agent_span, mark_failed

type AgentWorkflow = CompiledStateGraph[AgentState, AgentContext, AgentState, AgentState]

WORKERS: dict[AgentName, Gather] = {
    AgentName.RESEARCH: gather_documents,
    AgentName.SQL: gather_data,
    AgentName.GRAPH: gather_relations,
}


def create_workflow(
    checkpointer: BaseCheckpointSaver[str],
    *,
    step_timeout_seconds: float,
    workers: Mapping[AgentName, Gather] = WORKERS,
) -> AgentWorkflow:
    # Steps that call the model directly. The workers have their own retries.
    retry = RetryPolicy(max_attempts=2, retry_on=is_temporary)
    builder = StateGraph(AgentState, context_schema=AgentContext)
    builder.add_node("supervisor", _observed("supervisor", supervisor), retry_policy=retry)
    for agent, gather in workers.items():
        worker = _observed(agent.value, create_worker(agent, gather))
        builder.add_node(agent.value, worker, input_schema=WorkerInput)
    builder.add_node("analysis", _observed("analysis", analysis), retry_policy=retry)
    builder.add_node("reviewer", _observed("reviewer", reviewer), retry_policy=retry)
    builder.add_node("answer", answer)
    builder.add_node("draft_task", _observed("task_planner", draft_task), retry_policy=retry)
    builder.add_node("wait_for_approval", wait_for_approval)
    builder.add_node("save_task", _observed("save_task", save_task))

    worker_names = [agent.value for agent in workers]
    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges("supervisor", _start_work, [*worker_names, "draft_task"])
    for name in worker_names:
        # All parallel agents belong to the same step, so the analysis runs once after them.
        builder.add_edge(name, "analysis")
    builder.add_conditional_edges("analysis", _after_analysis, ["reviewer", "answer"])
    builder.add_conditional_edges("reviewer", _after_review, [*worker_names, "answer"])
    builder.add_edge("answer", END)
    builder.add_conditional_edges("draft_task", _after_draft, ["wait_for_approval", END])
    builder.add_edge("wait_for_approval", "save_task")
    builder.add_edge("save_task", END)

    workflow = builder.compile(checkpointer=checkpointer)
    workflow.step_timeout = step_timeout_seconds
    return workflow


def _observed[**Args](
    name: str, step: Callable[Args, Awaitable[dict[str, Any]]]
) -> Callable[Args, Awaitable[dict[str, Any]]]:
    """Measure a step. LangGraph still sees the parameters of the original function."""

    @functools.wraps(step)
    async def run(*args: Args.args, **kwargs: Args.kwargs) -> dict[str, Any]:
        started_at = time.perf_counter()
        with agent_span(name):
            try:
                result = await step(*args, **kwargs)
                for error in result.get("errors", []):
                    # Workers report their errors instead of raising them.
                    mark_failed(RuntimeError(error["agent"]))
                return result
            except Exception as error:
                mark_failed(error)
                raise
            finally:
                AGENT_STEP_DURATION.labels(name).observe(time.perf_counter() - started_at)

    return run


def _start_work(state: AgentState) -> list[Send] | Literal["draft_task"]:
    if state["intent"] == Intent.CREATE_TASK:
        return "draft_task"
    return _send_tasks(state)


def _send_tasks(state: AgentState) -> list[Send]:
    """One parallel branch per task. Each agent only receives its own task."""
    return [
        Send(task["agent"], WorkerInput(task=task, document_ids=state["document_ids"]))
        for task in state["tasks"]
    ]


def _after_analysis(state: AgentState) -> Literal["reviewer", "answer"]:
    return "reviewer" if state["evidence"] else "answer"


def _after_review(state: AgentState) -> list[Send] | Literal["answer"]:
    if state["review_status"] == ReviewStatus.NEEDS_MORE:
        return _send_tasks(state)
    return "answer"


def _after_draft(state: AgentState) -> str:
    return "wait_for_approval" if state["draft"] else END
