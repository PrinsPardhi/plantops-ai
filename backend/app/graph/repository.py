"""Reads and writes the graph. The only module that contains Cypher.

Every query is written by us and receives values as parameters. Neither users nor models can
send Cypher. Reading uses a read-only session, so Neo4j itself refuses changes there.

    (:Section {id, document_id})-[:MENTIONS]->(:Machine {key, name, terms})
    (:Machine)-[:EXPERIENCED {section_id, document_id, quote, confidence}]->(:Incident)

A fact from two sections is stored as two relations. Deleting a document therefore removes
exactly its own statements, and what other documents say stays.
"""

import asyncio
import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from itertools import groupby
from typing import Any
from uuid import UUID

from neo4j import READ_ACCESS, AsyncDriver, AsyncManagedTransaction, Query
from neo4j.exceptions import DriverError, Neo4jError

from app.core.exceptions import AppError
from app.graph.schema import DocumentGraph, Entity, EntityType, RelationType

logger = logging.getLogger(__name__)

type Row = dict[str, Any]

# Half of a plant is located in "Hall 2". Following relations through such a node would
# connect everything with everything, so a path may only start or end there.
HUB_TYPES = [EntityType.PLANT, EntityType.TECHNICIAN, EntityType.PRODUCTION_PROCESS]
MAX_ROWS = 200


class GraphUnavailableError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "The knowledge graph is not available right now.",
            code="graph_unavailable",
            status_code=503,
        )


class GraphRepository:
    def __init__(self, driver: AsyncDriver, *, timeout_seconds: float) -> None:
        self._driver = driver
        self._timeout = timeout_seconds
        self._schema_ready = False
        self._schema_lock = asyncio.Lock()

    async def ensure_schema(self) -> None:
        """Create the uniqueness rules once. They also make looking up a key fast."""
        async with self._schema_lock:
            if self._schema_ready:
                return
            with _translate_errors():
                async with self._driver.session() as session:
                    for label in EntityType:
                        await session.run(
                            f"CREATE CONSTRAINT {label.lower()}_key IF NOT EXISTS "
                            f"FOR (n:{label}) REQUIRE (n.tenant_id, n.key) IS UNIQUE"
                        )
                    await session.run(
                        "CREATE CONSTRAINT section_id IF NOT EXISTS "
                        "FOR (s:Section) REQUIRE s.id IS UNIQUE"
                    )
                    await session.run(
                        "CREATE INDEX section_document IF NOT EXISTS "
                        "FOR (s:Section) ON (s.tenant_id, s.document_id)"
                    )
            self._schema_ready = True

    # --- Writing

    async def replace_document(
        self, tenant_id: str, document_id: UUID, graph: DocumentGraph
    ) -> None:
        """Save the facts of a document instead of its previous ones, all or nothing."""
        await self.ensure_schema()

        async def work(transaction: AsyncManagedTransaction) -> None:
            await _delete_document(transaction, tenant_id, document_id)
            await _save_mentions(transaction, tenant_id, document_id, graph)
            await _save_facts(transaction, tenant_id, document_id, graph)

        with _translate_errors():
            async with self._driver.session() as session:
                await session.execute_write(work)

    async def delete_document(self, tenant_id: str, document_id: UUID) -> None:
        with _translate_errors():
            async with self._driver.session() as session:
                await session.execute_write(_delete_document, tenant_id, document_id)

    # --- Reading

    async def find_entities(
        self, tenant_id: str, *, keys: Sequence[str] = (), terms: Sequence[str] = ()
    ) -> list[Row]:
        """Entity search: by exact key, or if all words of its name are among ``terms``."""
        return await self._read(
            """
            MATCH (n:Entity {tenant_id: $tenant_id})
            WHERE n.key IN $keys
               OR (size(n.terms) > 0 AND all(term IN n.terms WHERE term IN $terms))
            RETURN n.type AS type, n.key AS key, n.name AS name
            ORDER BY n.key IN $keys DESC, size(n.terms) DESC, n.key
            LIMIT 50
            """,
            tenant_id=tenant_id,
            keys=list(keys),
            terms=list(terms),
        )

    async def find_entities_in_sections(
        self, tenant_id: str, section_ids: Sequence[UUID], types: Sequence[EntityType]
    ) -> list[Row]:
        return await self._read(
            """
            MATCH (s:Section {tenant_id: $tenant_id})-[:MENTIONS]->(n:Entity)
            WHERE s.id IN $section_ids AND n.type IN $types
            RETURN s.id AS section_id, collect(DISTINCT n.key) AS keys
            """,
            tenant_id=tenant_id,
            section_ids=[str(section_id) for section_id in section_ids],
            types=list(types),
        )

    async def find_relationships(
        self, tenant_id: str, key: str, *, relation: RelationType | None = None
    ) -> list[Row]:
        """Relationship search: everything that is directly connected to one entity."""
        return await self._read(
            f"""
            MATCH (n:Entity {{tenant_id: $tenant_id, key: $key}})-[r]-(:Entity)
            WHERE $relation IS NULL OR type(r) = $relation
            WITH DISTINCT r
            RETURN {_FACT}
            ORDER BY confidence DESC, source, target LIMIT {MAX_ROWS}
            """,
            tenant_id=tenant_id,
            key=key,
            relation=relation,
        )

    async def find_connected_facts(
        self,
        tenant_id: str,
        keys: Sequence[str],
        *,
        max_hops: int,
        document_ids: Sequence[UUID] = (),
    ) -> list[Row]:
        """Multi-hop search: facts on the paths that start at the given entities.

        ``distance`` is 1 for a fact that touches a start entity, 2 for the next one, ...
        """
        # The length of a path cannot be a parameter, so it must be a harmless number.
        hops = min(max(int(max_hops), 1), 4)
        return await self._read(
            f"""
            MATCH path = (start:Entity {{tenant_id: $tenant_id}})-[*1..{hops}]-(:Entity)
            WHERE start.key IN $keys
              AND none(n IN nodes(path)[1..-1] WHERE n.type IN $hub_types OR n.key IN $keys)
              AND all(r IN relationships(path) WHERE {_ALLOWED_DOCUMENT})
            WITH relationships(path) AS steps
            UNWIND range(0, size(steps) - 1) AS position
            WITH steps[position] AS r, min(position + 1) AS distance
            RETURN {_FACT}, distance
            ORDER BY distance, confidence DESC, source, target LIMIT {MAX_ROWS}
            """,
            tenant_id=tenant_id,
            keys=list(keys),
            hub_types=HUB_TYPES,
            document_ids=[str(document_id) for document_id in document_ids],
        )

    async def find_connection(
        self, tenant_id: str, first_key: str, second_key: str, *, max_hops: int
    ) -> list[Row]:
        """The shortest chain of facts between two entities, or nothing."""
        hops = min(max(int(max_hops), 1), 6)
        return await self._read(
            f"""
            MATCH (a:Entity {{tenant_id: $tenant_id, key: $first_key}}),
                  (b:Entity {{tenant_id: $tenant_id, key: $second_key}})
            WHERE a <> b
            MATCH path = shortestPath((a)-[*..{hops}]-(b))
            WHERE none(n IN nodes(path) WHERE n:Section)
            UNWIND range(0, size(relationships(path)) - 1) AS position
            WITH relationships(path)[position] AS r, position + 1 AS distance
            RETURN {_FACT}, distance ORDER BY distance
            """,
            tenant_id=tenant_id,
            first_key=first_key,
            second_key=second_key,
        )

    async def find_shared_failures(
        self,
        tenant_id: str,
        *,
        incident_keys: Sequence[str] = (),
        document_ids: Sequence[UUID] = (),
    ) -> list[Row]:
        """Kinds of component that are related to incidents on at least two machines.

        F-80 and F-90 are different parts, but both are a "coolant filter". With
        ``incident_keys``, only kinds that one of these incidents is related to are returned,
        including the other machines that had the same problem.
        """
        return await self._read(
            f"""
            MATCH (m:Machine {{tenant_id: $tenant_id}})-[e:EXPERIENCED]->(i:Incident)
                  -[c:RELATED_TO]->(k:Component)
            WHERE all(r IN [e, c] WHERE {_ALLOWED_DOCUMENT})
            WITH CASE WHEN size(k.terms) > 0
                      THEN reduce(kind = '', t IN k.terms | kind + ' ' + t) ELSE k.key END AS kind,
                 m, i, k, e, c
            // Fixes the order inside the lists: the same question then gives the same text.
            ORDER BY m.key, i.key, k.name
            WITH kind, collect(DISTINCT m.key) AS machines, collect(DISTINCT i.key) AS incidents,
                 collect(DISTINCT k.name) AS components,
                 collect(DISTINCT e.section_id) + collect(DISTINCT c.section_id) AS section_ids
            WHERE size(machines) >= 2
              AND (size($incident_keys) = 0 OR any(key IN incidents WHERE key IN $incident_keys))
            RETURN components, machines, incidents, section_ids
            ORDER BY size(machines) DESC, size(incidents) DESC LIMIT 20
            """,
            tenant_id=tenant_id,
            incident_keys=list(incident_keys),
            document_ids=[str(document_id) for document_id in document_ids],
        )

    async def _read(self, cypher: str, **parameters: object) -> list[Row]:
        query = Query(cypher, timeout=self._timeout)
        with _translate_errors():
            async with self._driver.session(default_access_mode=READ_ACCESS) as session:
                result = await session.run(query, dict(parameters))
                return [record.data() async for record in result]


# The columns that describe the relation r.
_FACT = """startNode(r).type AS source_type, startNode(r).key AS source,
            type(r) AS relation, endNode(r).type AS target_type, endNode(r).key AS target,
            endNode(r).name AS target_name, startNode(r).name AS source_name,
            r.section_id AS section_id, r.document_id AS document_id,
            r.quote AS quote, r.confidence AS confidence"""
_ALLOWED_DOCUMENT = (
    "r.document_id IS NOT NULL AND (size($document_ids) = 0 OR r.document_id IN $document_ids)"
)


async def _save_mentions(
    transaction: AsyncManagedTransaction, tenant_id: str, document_id: UUID, graph: DocumentGraph
) -> None:
    mentions = sorted(graph.mentions, key=lambda mention: mention.entity.type)
    for label, group in groupby(mentions, key=lambda mention: mention.entity.type):
        await transaction.run(
            f"""
                UNWIND $rows AS row
                MERGE (n:{label} {{tenant_id: $tenant_id, key: row.key}})
                ON CREATE SET n:Entity, n.type = '{label}', n.name = row.name, n.terms = row.terms
                // A longer name, such as "coolant filter F-80" instead of "F-80", says more.
                WITH n, row, size(row.terms) > size(n.terms) AS is_better
                SET n.name = CASE WHEN is_better THEN row.name ELSE n.name END,
                    n.terms = CASE WHEN is_better THEN row.terms ELSE n.terms END
                MERGE (s:Section {{id: row.section_id}})
                ON CREATE SET s.tenant_id = $tenant_id, s.document_id = $document_id
                MERGE (s)-[:MENTIONS]->(n)
                """,
            tenant_id=tenant_id,
            document_id=str(document_id),
            rows=[{**_to_row(m.entity), "section_id": str(m.section_id)} for m in group],
        )


async def _save_facts(
    transaction: AsyncManagedTransaction, tenant_id: str, document_id: UUID, graph: DocumentGraph
) -> None:
    facts = sorted(graph.facts, key=lambda fact: fact.relation)
    for relation, group in groupby(facts, key=lambda fact: fact.relation):
        rows = list(group)
        source, target = rows[0].source.type, rows[0].target.type
        await transaction.run(
            f"""
                UNWIND $rows AS row
                MATCH (a:{source} {{tenant_id: $tenant_id, key: row.source}})
                MATCH (b:{target} {{tenant_id: $tenant_id, key: row.target}})
                MERGE (a)-[r:{relation} {{section_id: row.section_id}}]->(b)
                SET r.document_id = $document_id, r.quote = row.quote,
                    r.confidence = row.confidence
                """,
            tenant_id=tenant_id,
            document_id=str(document_id),
            rows=[
                {
                    "source": fact.source.key,
                    "target": fact.target.key,
                    "section_id": str(fact.section_id),
                    "quote": fact.quote,
                    "confidence": fact.confidence,
                }
                for fact in rows
            ],
        )


async def _delete_document(
    transaction: AsyncManagedTransaction, tenant_id: str, document_id: UUID
) -> None:
    await transaction.run(
        """
        MATCH (s:Section {tenant_id: $tenant_id, document_id: $document_id})
        OPTIONAL MATCH (s)-[:MENTIONS]->(n:Entity)
        WITH collect(DISTINCT s) AS sections, collect(DISTINCT n) AS entities
        CALL (entities) {
            UNWIND entities AS n
            MATCH (n)-[r]-(:Entity) WHERE r.document_id = $document_id
            WITH DISTINCT r DELETE r
        }
        FOREACH (s IN sections | DETACH DELETE s)
        WITH entities
        UNWIND entities AS n
        // Entities that no other document mentions are gone, too.
        WITH n WHERE NOT EXISTS { (:Section)-[:MENTIONS]->(n) }
        DETACH DELETE n
        """,
        tenant_id=tenant_id,
        document_id=str(document_id),
    )


def _to_row(entity: Entity) -> Row:
    return {"key": entity.key, "name": entity.name, "terms": list(entity.terms)}


@contextmanager
def _translate_errors() -> Iterator[None]:
    try:
        yield
    except (DriverError, Neo4jError, OSError) as error:
        logger.warning("Neo4j call failed", extra={"context": {"error": type(error).__name__}})
        raise GraphUnavailableError from error
