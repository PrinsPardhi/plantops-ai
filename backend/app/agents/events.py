"""What the page is told while the agents are working."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.agents.state import AgentName, Intent, ReviewStatus
from app.schemas.error import ErrorDetail


class StepStatus(StrEnum):
    RUNNING = "running"
    RETRYING = "retrying"
    DONE = "done"
    FAILED = "failed"


class StartedEvent(BaseModel):
    type: Literal["started"] = "started"
    # Needed to approve or to continue this run.
    run_id: UUID


class PlanEvent(BaseModel):
    type: Literal["plan"] = "plan"
    intent: Intent
    agents: list[AgentName]


class StepEvent(BaseModel):
    type: Literal["step"] = "step"
    agent: AgentName
    # Tells apart several tasks of the same agent that run at the same time.
    task_id: str = ""
    # Name of the MCP tool that the agent uses.
    tool: str | None = None
    status: StepStatus
    message: str
    # Titles of the evidence that was found.
    sources: list[str] = []


class ApprovalEvent(BaseModel):
    """The run is paused until the user has decided."""

    type: Literal["approval"] = "approval"
    machine: str
    title: str
    description: str


class TableResponse(BaseModel):
    columns: list[str]
    rows: list[list[str]]


class SourceResponse(BaseModel):
    """The evidence behind a number such as [1] in the answer."""

    number: int
    kind: Literal["document", "data", "graph"]
    title: str
    location: str | None
    excerpt: str
    document_id: UUID | None
    # Only manufacturing data has rows, which the page can draw.
    table: TableResponse | None = None


class AgentAnswer(BaseModel):
    answer: str
    grounded: bool
    review_status: ReviewStatus
    citations: list[SourceResponse]
    # Agents that failed. The answer may be incomplete because of them.
    problems: list[str]


class AnswerEvent(BaseModel):
    type: Literal["done"] = "done"
    response: AgentAnswer


class FailedEvent(BaseModel):
    type: Literal["error"] = "error"
    error: ErrorDetail


AgentEvent = StartedEvent | PlanEvent | StepEvent | ApprovalEvent | AnswerEvent | FailedEvent
