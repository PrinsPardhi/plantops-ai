"""Reviewer agent: removes findings that the evidence does not support, or asks for more."""

import json
from html import escape
from typing import Any

from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from app.agents.events import StepEvent, StepStatus
from app.agents.evidence import EVIDENCE_RULES, format_evidence
from app.agents.state import AgentContext, AgentName, AgentState, Finding, ReviewStatus, Task
from app.agents.supervisor import PlannedTask, select_tasks
from app.ai.interfaces import Prompt
from app.ai.structured import generate_structured

SYSTEM_PROMPT = f"""You review findings about a factory before a user sees them. Be strict.

For each finding, read the evidence it lists. It is supported only if that evidence states
everything in it, including names, numbers and causes. Give a verdict for every finding.

If findings are unsupported, or an important part of the question is not answered, describe in
follow_up what to look for:
- research: searches documents.
- sql: reads tables with incidents, downtime, scrap, production figures and maintenance tasks.
- graph: follows connections between machines, components, incidents and repairs.
Leave follow_up empty if more searching is unlikely to help.

{EVIDENCE_RULES}"""


class Verdict(BaseModel):
    finding: int
    supported: bool


class Review(BaseModel):
    verdicts: list[Verdict] = Field(default_factory=list)
    follow_up: list[PlannedTask] = Field(default_factory=list)


async def reviewer(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    context = runtime.context
    runtime.stream_writer(
        StepEvent(
            agent=AgentName.REVIEWER,
            status=StepStatus.RUNNING,
            message="Checking the findings against the evidence",
        )
    )
    # Our own check comes first: a finding without a real source is never acceptable.
    cited = [item for item in state["findings"] if _has_valid_sources(item, state)]
    review = await _review(state, cited, context)
    # A finding without a verdict was not checked, so it does not count as supported.
    approved_numbers = {verdict.finding for verdict in review.verdicts if verdict.supported}
    supported = [item for number, item in enumerate(cited, 1) if number in approved_numbers]

    is_complete = bool(supported) and len(supported) == len(state["findings"])
    follow_up = select_tasks(review.follow_up, context)
    if not is_complete and follow_up and state["round"] < context.settings.max_rounds:
        return _ask_for_more(state, follow_up, runtime)

    if is_complete:
        status = ReviewStatus.APPROVED
    else:
        status = ReviewStatus.PARTIAL if supported else ReviewStatus.REJECTED
    runtime.stream_writer(
        StepEvent(
            agent=AgentName.REVIEWER,
            status=StepStatus.DONE,
            message=f"Confirmed findings: {len(supported)} of {len(state['findings'])}",
        )
    )
    return {"findings": supported, "review_status": status.value, "stage": "answering"}


def _ask_for_more(
    state: AgentState, tasks: list[Task], runtime: Runtime[AgentContext]
) -> dict[str, Any]:
    runtime.stream_writer(
        StepEvent(
            agent=AgentName.REVIEWER,
            status=StepStatus.DONE,
            message="The evidence is not sufficient yet. Searching again.",
        )
    )
    return {
        "review_status": ReviewStatus.NEEDS_MORE.value,
        "tasks": tasks,
        "round": state["round"] + 1,
        "stage": "gathering",
        "selected_agents": [task["agent"] for task in tasks],
    }


def _has_valid_sources(finding: Finding, state: AgentState) -> bool:
    numbers = finding["evidence"]
    return bool(numbers) and all(1 <= number <= len(state["evidence"]) for number in numbers)


async def _review(state: AgentState, findings: list[Finding], context: AgentContext) -> Review:
    numbered = [{"finding": number, **item} for number, item in enumerate(findings, start=1)]
    prompt = Prompt(
        name="reviewer",
        system=SYSTEM_PROMPT,
        user=f"{format_evidence(state['evidence'])}\n\n"
        f"<question>\n{escape(state['question'], quote=False)}\n</question>\n\n"
        f"<findings>\n{escape(json.dumps(numbered, ensure_ascii=False), quote=False)}\n</findings>",
    )
    return await generate_structured(context.chat, prompt, Review)
