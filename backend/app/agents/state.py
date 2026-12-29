"""What the agents share during a run.

LangGraph saves this state after every step. It therefore only contains plain values, no
services and no secrets. The tenant and user IDs are used to check who may continue a run;
the tools get the tenant from ``AgentContext``, which is built from the signed-in user.
"""

from dataclasses import dataclass
from enum import StrEnum
from operator import add
from typing import Annotated, NotRequired, TypedDict
from uuid import UUID

from app.ai.interfaces import ChatProvider
from app.config.agents import AgentSettings
from app.mcp.client import UserTools
from app.retrieval.pipeline import RetrievalPipeline
from app.services.graph_service import GraphService
from app.services.manufacturing_service import ManufacturingService


class AgentName(StrEnum):
    SUPERVISOR = "supervisor"
    RESEARCH = "research"
    SQL = "sql"
    GRAPH = "graph"
    ANALYSIS = "analysis"
    REVIEWER = "reviewer"
    TASK_PLANNER = "task_planner"


class Intent(StrEnum):
    DOCUMENT_QUESTION = "document_question"
    DATA_QUESTION = "data_question"
    RELATIONSHIP_QUESTION = "relationship_question"
    INVESTIGATION = "investigation"
    CREATE_TASK = "create_task"


class ReviewStatus(StrEnum):
    # The run needed no review, or did not reach it.
    NONE = "none"
    APPROVED = "approved"
    # Some findings were removed because the evidence does not support them.
    PARTIAL = "partial"
    REJECTED = "rejected"
    NEEDS_MORE = "needs_more"


class Task(TypedDict):
    """Work for one of the agents that gather evidence."""

    agent: str
    instruction: str
    # Name of an MCP tool. None: the agent uses its own search.
    tool: str | None


class Table(TypedDict):
    columns: list[str]
    rows: list[list[str]]


class Evidence(TypedDict):
    # The same source always has the same ID, so finding it twice stores it once.
    id: str
    kind: str
    title: str
    location: str | None
    text: str
    document_id: str | None
    # The rows behind the text, so the page can show a table and a chart. The model never sees or
    # changes them. Runs that were saved by an older version do not have this field.
    table: NotRequired[Table]


class Finding(TypedDict):
    statement: str
    # Positions in the evidence list, starting at 1.
    evidence: list[int]


class AgentError(TypedDict):
    agent: str
    message: str


class TaskDraft(TypedDict):
    machine: str
    title: str
    description: str


def merge_evidence(known: list[Evidence], new: list[Evidence]) -> list[Evidence]:
    """Only appends. The numbers of known evidence must stay valid in later rounds."""
    merged = {item["id"]: item for item in known}
    for item in new:
        merged.setdefault(item["id"], item)
    return list(merged.values())


def merge_names(known: list[str], new: list[str]) -> list[str]:
    return list(dict.fromkeys([*known, *new]))


class AgentState(TypedDict):
    """``Annotated`` fields can be written by parallel agents: the function combines them."""

    request_id: str | None
    user_id: str
    tenant_id: str
    question: str
    # Limits the research to these documents. Empty means all.
    document_ids: list[str]

    stage: str
    intent: str
    tasks: list[Task]
    round: int
    selected_agents: Annotated[list[str], merge_names]
    # One line per finished agent, for example "research: 4 sources".
    outputs: Annotated[list[str], add]
    evidence: Annotated[list[Evidence], merge_evidence]
    errors: Annotated[list[AgentError], add]

    findings: list[Finding]
    review_status: str
    draft: TaskDraft | None
    approved: bool | None

    answer: str
    # Numbers of the evidence that the answer refers to.
    citations: list[int]


class WorkerInput(TypedDict):
    """What an evidence agent receives instead of the whole state."""

    task: Task
    document_ids: list[str]


@dataclass(frozen=True)
class AgentContext:
    """The tools and permissions of this request. LangGraph does not save it."""

    run_id: UUID
    tenant_id: str
    user_id: UUID
    can_create_tasks: bool
    chat: ChatProvider
    retrieval: RetrievalPipeline
    # None if the knowledge graph is switched off.
    graph: GraphService | None
    manufacturing: ManufacturingService
    # None if MCP is switched off.
    tools: UserTools | None
    settings: AgentSettings
