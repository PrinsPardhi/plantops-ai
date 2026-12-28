"""Graph retrieval: finds sections because they are connected, not because they are similar.

1. Find the entities the question names. If there are none, use the entities of the best text
   results: "cooling failures" is found as text, and its incidents lead into the graph.
2. Follow the relations from there, over several documents.
3. Return the sections in which these facts are written, so every fact keeps its source.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config.graph import GraphSettings
from app.graph.normalization import find_codes
from app.graph.repository import GraphRepository, Row
from app.graph.schema import EntityType
from app.repositories.section_repository import SectionRepository
from app.retrieval.tokenizer import tokenize
from app.retrieval.types import ChunkRecord, RetrievedChunk, ScoreType, SearchFilter

SEED_TYPES = (EntityType.INCIDENT, EntityType.MAINTENANCE_RECORD, EntityType.COMPONENT)


@dataclass
class _SectionEvidence:
    distance: int
    facts: list[str] = field(default_factory=list)


class GraphRetriever:
    def __init__(
        self,
        repository: GraphRepository,
        session_factory: async_sessionmaker[AsyncSession],
        settings: GraphSettings,
    ) -> None:
        self._repository = repository
        self._session_factory = session_factory
        self._settings = settings

    async def retrieve(
        self, question: str, text_results: list[RetrievedChunk], *, filters: SearchFilter
    ) -> list[RetrievedChunk]:
        """Return the sections with the closest facts first."""
        seeds = await self._find_seeds(question, text_results, filters.tenant_id)
        if not seeds:
            return []
        facts = await self._repository.find_connected_facts(
            filters.tenant_id,
            seeds,
            max_hops=self._settings.max_hops,
            document_ids=filters.document_ids,
        )
        incidents = _find_incidents(facts)
        shared = (
            await self._repository.find_shared_failures(
                filters.tenant_id, incident_keys=incidents, document_ids=filters.document_ids
            )
            if incidents
            else []
        )
        # The same cause on another machine is usually not connected to the seeds by a path.
        # Load its facts as well, so the model can see why that section matters.
        others = sorted({key for row in shared for key in row["incidents"]} - set(incidents))
        if others:
            facts += await self._repository.find_connected_facts(
                filters.tenant_id, others, max_hops=1, document_ids=filters.document_ids
            )
        return await self._load(_collect_evidence(facts, shared), filters)

    async def _find_seeds(
        self, question: str, text_results: list[RetrievedChunk], tenant_id: str
    ) -> list[str]:
        named = await self._repository.find_entities(
            tenant_id, keys=find_codes(question), terms=tokenize(question)
        )
        if named:
            return [row["key"] for row in named]
        section_ids = list(dict.fromkeys(chunk.record.parent_id for chunk in text_results))
        rows = await self._repository.find_entities_in_sections(tenant_id, section_ids, SEED_TYPES)
        keys_by_section = {UUID(row["section_id"]): row["keys"] for row in rows}
        # General texts such as procedures name no entities, so they must not use up the limit.
        best = [section_id for section_id in section_ids if section_id in keys_by_section]
        return [
            key
            for section_id in best[: self._settings.seed_sections]
            for key in keys_by_section[section_id]
        ]

    async def _load(
        self, evidence: dict[UUID, _SectionEvidence], filters: SearchFilter
    ) -> list[RetrievedChunk]:
        ranked = sorted(evidence.items(), key=lambda item: (item[1].distance, -len(item[1].facts)))
        async with self._session_factory() as session:
            # Checks tenant and filters again in PostgreSQL, which decides who owns a document.
            rows = await SectionRepository(session).find_with_documents(
                [section_id for section_id, _ in ranked], filters
            )
        chunks = []
        for section_id, item in ranked:
            if section_id not in rows:
                continue
            section, document = rows[section_id]
            record = ChunkRecord(
                # A whole section takes the place of a chunk here.
                id=section.id,
                parent_id=section.id,
                tenant_id=document.tenant_id,
                document_id=document.id,
                file_name=document.file_name,
                file_type=document.file_type,
                chunk_index=section.section_index,
                location=section.location,
                text=section.text,
                context=section.context,
            )
            scores = {ScoreType.GRAPH: 1 / item.distance}
            chunks.append(
                RetrievedChunk(record, scores, parent_text=section.text, facts=tuple(item.facts))
            )
        return chunks[: self._settings.top_k]


def _find_incidents(facts: list[Row]) -> list[str]:
    return sorted(
        {
            fact[side]
            for fact in facts
            for side in ("source", "target")
            if fact[f"{side}_type"] == EntityType.INCIDENT
        }
    )


def _collect_evidence(facts: list[Row], shared: list[Row]) -> dict[UUID, _SectionEvidence]:
    facts_by_section: defaultdict[UUID, list[Row]] = defaultdict(list)
    for fact in facts:
        facts_by_section[UUID(fact["section_id"])].append(fact)
    evidence = {
        section_id: _SectionEvidence(
            distance=min(row["distance"] for row in rows),
            facts=list(dict.fromkeys(_describe(row) for row in rows)),
        )
        for section_id, rows in facts_by_section.items()
    }
    # A cause that several machines share is as important as a direct fact.
    for row in shared:
        for section_id in map(UUID, row["section_ids"]):
            evidence.setdefault(section_id, _SectionEvidence(distance=1)).distance = 1
    return evidence


def _describe(row: Row) -> str:
    return f"{row['source_name']} {row['relation']} {row['target_name']}"
