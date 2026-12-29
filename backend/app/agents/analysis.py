"""Analysis agent: compares the evidence of all agents and writes separate findings."""

from html import escape
from typing import Any

from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from app.agents.events import StepEvent, StepStatus
from app.agents.evidence import EVIDENCE_RULES, format_evidence
from app.agents.state import AgentContext, AgentName, AgentState, Finding
from app.ai.interfaces import Prompt
from app.ai.structured import generate_structured

SYSTEM_PROMPT = f"""You analyse evidence about a factory to answer a question.

Write findings that together answer the question:
- Each finding is one or two complete sentences that can be understood on their own.
- Only state what the evidence says. Never guess and never use outside knowledge.
- List the numbers of all evidence that supports the finding. Do not write them in the text.
- If several machines or incidents have something in common, add a finding about that pattern.
- If sources contradict each other, describe the difference in a finding.
- If the evidence does not answer the question, return no findings.
- Use the language of the question, without Markdown.

{EVIDENCE_RULES}"""


class ProposedFinding(BaseModel):
    statement: str = Field(min_length=1, max_length=1500)
    evidence: list[int] = Field(default_factory=list)


class Analysis(BaseModel):
    findings: list[ProposedFinding] = Field(default_factory=list, max_length=12)


async def analysis(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    if not state["evidence"]:
        # Without evidence there is nothing to analyse, so the model is not even asked.
        return {"findings": [], "stage": "answering"}
    runtime.stream_writer(
        StepEvent(
            agent=AgentName.ANALYSIS,
            status=StepStatus.RUNNING,
            message=f"Comparing the evidence. Sources: {len(state['evidence'])}",
        )
    )
    prompt = Prompt(
        name="analysis",
        system=SYSTEM_PROMPT,
        user=f"{format_evidence(state['evidence'])}\n\n"
        f"<question>\n{escape(state['question'], quote=False)}\n</question>",
    )
    result = await generate_structured(runtime.context.chat, prompt, Analysis)
    findings = [
        Finding(statement=item.statement, evidence=sorted(set(item.evidence)))
        for item in result.findings
    ]
    runtime.stream_writer(
        StepEvent(
            agent=AgentName.ANALYSIS,
            status=StepStatus.DONE,
            message=f"Findings: {len(findings)}",
        )
    )
    return {"findings": findings, "stage": "reviewing"}
