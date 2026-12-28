"""Graph agent: reads relations between machines, components, incidents and repairs.

It needs no language model: the codes in the task decide what is looked up.
"""

from collections.abc import Sequence

from app.agents.state import AgentContext, Evidence, WorkerInput
from app.core.exceptions import AppError
from app.schemas.graph import FactResponse, SharedFailureResponse

MAX_ENTITIES = 5
MAX_FACTS = 25


async def gather_relations(work: WorkerInput, context: AgentContext) -> list[Evidence]:
    graph = context.graph
    if graph is None:
        raise AppError("The knowledge graph is switched off.", code="graph_disabled")
    entities = (await graph.search_entities(work["task"]["instruction"]))[:MAX_ENTITIES]
    evidence = [
        _facts_evidence(f"relations:{entity.key}", f"Relations of {entity.name}", facts)
        for entity in entities
        if (facts := await graph.list_relationships(entity.key))
    ]
    if len(entities) >= 2:
        first, second = entities[0], entities[1]
        connection = await graph.find_connection(first.key, second.key)
        if connection.connected:
            evidence.append(
                _facts_evidence(
                    f"connection:{first.key}:{second.key}",
                    f"Connection between {first.name} and {second.name}",
                    connection.facts,
                )
            )
    keys = {entity.key for entity in entities}
    shared = [
        failure
        for failure in await graph.find_shared_failures()
        if not keys or keys & {*failure.machines, *failure.incidents}
    ]
    if shared:
        evidence.append(_shared_evidence(shared))
    return evidence


def _facts_evidence(name: str, title: str, facts: Sequence[FactResponse]) -> Evidence:
    lines = [
        f'{fact.source_name} {fact.relation} {fact.target_name} (written as: "{fact.quote}")'
        for fact in facts[:MAX_FACTS]
    ]
    return _to_evidence(name, title, lines)


def _shared_evidence(shared: list[SharedFailureResponse]) -> Evidence:
    lines = [
        f"Machines {', '.join(item.machines)} had incidents {', '.join(item.incidents)} related "
        f"to the same kind of component: {', '.join(item.components)}"
        for item in shared
    ]
    # Two tasks can find different failures, so the ID names the incidents.
    incidents = sorted({number for item in shared for number in item.incidents})
    return _to_evidence(f"shared:{':'.join(incidents)}", "Failures on several machines", lines)


def _to_evidence(name: str, title: str, lines: list[str]) -> Evidence:
    return Evidence(
        id=f"graph:{name}",
        kind="graph",
        title=title,
        location="Knowledge graph",
        text="\n".join(dict.fromkeys(lines)),
        document_id=None,
    )
