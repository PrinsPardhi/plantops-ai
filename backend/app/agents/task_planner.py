"""Drafts a maintenance task, waits for a person, and saves it only after approval.

These are three separate steps, because LangGraph repeats a paused step from its beginning.
"""

from html import escape
from typing import Any

from langgraph.runtime import Runtime
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from app.agents.events import StepEvent, StepStatus
from app.agents.state import AgentContext, AgentName, AgentState, TaskDraft
from app.ai.interfaces import Prompt
from app.ai.structured import generate_structured

SYSTEM_PROMPT = """You draft a maintenance task from a request.

Use only what the request says. Copy the machine code exactly. The title is short, the description
says what to do and when. Use the language of the request."""


class ProposedTask(BaseModel):
    machine: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=2000)


async def draft_task(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    context = runtime.context
    if not context.can_create_tasks:
        return _finish("Your role does not allow you to create maintenance tasks.")
    _report(runtime, StepStatus.RUNNING, "Drafting a maintenance task")
    prompt = Prompt(
        name="task_planner",
        system=SYSTEM_PROMPT,
        user=f"<request>\n{escape(state['question'], quote=False)}\n</request>",
    )
    proposal = await generate_structured(context.chat, prompt, ProposedTask)
    machine = proposal.machine.strip().upper()
    if not await context.manufacturing.has_machine(machine):
        _report(runtime, StepStatus.FAILED, "The machine is unknown")
        return _finish(f"There is no machine {machine} in the machine list. Nothing was saved.")
    _report(runtime, StepStatus.DONE, "Waiting for your approval")
    draft = TaskDraft(machine=machine, title=proposal.title, description=proposal.description)
    return {"draft": draft, "stage": "waiting_for_approval"}


async def wait_for_approval(state: AgentState) -> dict[str, Any]:
    # interrupt() saves the run and stops it. When it continues, it returns the decision.
    return {"approved": interrupt(state["draft"]) is True, "stage": "saving"}


async def save_task(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    draft, context = state["draft"], runtime.context
    # The permission is checked again: it may have been removed while the run was waiting.
    if draft is None or not state["approved"] or not context.can_create_tasks:
        return _finish("The task was not approved. Nothing was saved.")
    await context.manufacturing.create_task(context.run_id, **draft, approved_by=context.user_id)
    return _finish(f"The maintenance task “{draft['title']}” was saved for {draft['machine']}.")


def _finish(message: str) -> dict[str, Any]:
    return {"answer": message, "citations": [], "stage": "finished"}


def _report(runtime: Runtime[AgentContext], status: StepStatus, message: str) -> None:
    runtime.stream_writer(StepEvent(agent=AgentName.TASK_PLANNER, status=status, message=message))
