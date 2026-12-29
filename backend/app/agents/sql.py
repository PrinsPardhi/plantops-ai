"""SQL agent: chooses prepared queries for the manufacturing tables. It never writes SQL."""

from datetime import UTC, date, datetime
from html import escape

from pydantic import BaseModel, Field

from app.agents.state import AgentContext, Evidence, Table, WorkerInput
from app.ai.interfaces import Prompt
from app.ai.structured import generate_structured
from app.manufacturing.queries import DESCRIPTIONS, MAX_ROWS, DataQuery, DataTable

SYSTEM_PROMPT = f"""You choose database queries for a task.

Queries:
{chr(10).join(f"- {name}: {text}" for name, text in DESCRIPTIONS.items())}

Use one query if it is enough, and never more than three. Only fill in machines or dates that the
task mentions."""


class DataRequest(BaseModel):
    queries: list[DataQuery] = Field(min_length=1, max_length=3)


async def gather_data(work: WorkerInput, context: AgentContext) -> list[Evidence]:
    today = datetime.now(UTC).date()
    instruction = escape(work["task"]["instruction"], quote=False)
    prompt = Prompt(
        name="data_queries",
        system=SYSTEM_PROMPT,
        user=f"Today is {today}.\n<task>\n{instruction}\n</task>",
    )
    request = await generate_structured(context.chat, prompt, DataRequest)
    tables = [await context.manufacturing.run_query(query) for query in request.queries]
    return [_to_evidence(table) for table in tables if table.rows]


def _to_evidence(table: DataTable) -> Evidence:
    query = table.query
    rows = [[_format(value) for value in row] for row in table.rows]
    lines = [" | ".join(row) for row in [table.columns, *rows]]
    if len(table.rows) == MAX_ROWS:
        lines.append(f"Only the first {MAX_ROWS} rows are shown.")
    return Evidence(
        id=f"data:{query.model_dump_json()}",
        kind="data",
        title=f"Table: {query.name.replace('_', ' ')}",
        location=_describe_filters(query),
        text="\n".join(lines),
        document_id=None,
        table=Table(columns=table.columns, rows=rows),
    )


def _describe_filters(query: DataQuery) -> str | None:
    parts = [
        ", ".join(query.machine_codes),
        f"from {query.date_from}" if query.date_from else "",
        f"until {query.date_to}" if query.date_to else "",
    ]
    return " ".join(part for part in parts if part) or None


def _format(value: object) -> str:
    if value is None:
        return "unknown"
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return f"{value:g}" if isinstance(value, float) and value < 1e5 else str(value)
