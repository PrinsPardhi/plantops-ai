"""Research agent: finds document sections with the advanced RAG pipeline."""

from uuid import UUID

from app.agents.state import AgentContext, Evidence, WorkerInput
from app.config.retrieval import RetrievalStrategy
from app.retrieval.types import RetrievedChunk, SearchFilter


async def gather_documents(work: WorkerInput, context: AgentContext) -> list[Evidence]:
    result = await context.retrieval.retrieve(
        work["task"]["instruction"],
        filters=SearchFilter(
            tenant_id=context.tenant_id,
            document_ids=[UUID(document_id) for document_id in work["document_ids"]],
        ),
        strategy=RetrievalStrategy.ADVANCED,
        top_k=context.settings.evidence_per_task,
    )
    return [_to_evidence(chunk) for chunk in result.chunks]


def _to_evidence(chunk: RetrievedChunk) -> Evidence:
    record = chunk.record
    relations = f"\nRelations: {'; '.join(chunk.facts)}" if chunk.facts else ""
    source_id = record.parent_id if chunk.parent_text else record.id
    return Evidence(
        id=f"document:{source_id}",
        kind="document",
        title=record.file_name,
        location=record.location,
        text=f"{chunk.evidence}{relations}",
        document_id=str(record.document_id),
    )
