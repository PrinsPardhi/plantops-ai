# Knowledge graph

Text search finds passages that resemble the question. Some answers are spread over documents that do
not resemble it at all, and are only connected by a machine or a part number. The knowledge graph
stores those connections.

## Schema

```
(Technician)-[PERFORMED]->(MaintenanceRecord)-[RESOLVED]->(Incident)-[RELATED_TO]->(Component)
                          (MaintenanceRecord)-[REPLACED]->(Component)      ^
                          (MaintenanceRecord)-[SERVICED]->(Machine)        | EXPERIENCED
(Machine)-[HAS_COMPONENT]->(Component)                                 (Machine)
(Machine)-[LOCATED_IN]->(Plant)      (Machine)-[USED_FOR]->(ProductionProcess)
```

`backend/app/graph/schema.py` lists the allowed types and directions. Everything else is rejected.

| Property | On | Meaning |
| --- | --- | --- |
| `tenant_id` | Every node | Every query filters by it |
| `key` | Entities | Identifies the entity: `EL-8`. Unique per type and tenant |
| `name`, `terms` | Entities | "coolant filter F-80" and its words `coolant`, `filter` |
| `section_id`, `document_id` | Relations | The place that states the fact |
| `quote`, `confidence` | Relations | The exact words, and how certain the fact is |

A `Section` node connects each part of a document with the entities it mentions. If two sections state
the same fact, there are two relations. Deleting a document therefore removes exactly its own
statements.

## From document to graph

```
upload -> text is indexed -> model proposes facts -> we check them -> Neo4j
```

1. **Propose** (`extraction.py`): the language model returns entities and relations as JSON, each with
   a section number, an exact quote and a confidence.
2. **Normalise** (`normalization.py`): "machine EL-8" and "el-8" become the key `EL-8`. An incident
   without a number is never merged with one from another document.
3. **Check** (`validation.py`): a relation is only accepted if
   - its type and direction are allowed,
   - the quote really appears in that section,
   - both entities are named in the document, and at least one in the quote,
   - the confidence is at least `PLANTOPS_GRAPH__MIN_CONFIDENCE`. It is limited to 0.8 if the quote
     names only one of the two entities.
4. **Save** (`repository.py`): replaces the previous facts of the document in one transaction.

The graph has its own status. If the model or Neo4j is unavailable, the document can still be searched
as text. `POST /api/v1/documents/{id}/graph` tries again.

What the checks cannot prove is that the model understood the sentence correctly. That is why every
fact keeps its quote.

## Searching

The strategies `graph` and `advanced` use the graph (`retriever.py`):

1. Find the entities that the question names. If there are none, use the incidents, maintenance
   records and components of the best text results.
2. Follow relations for up to `PLANTOPS_GRAPH__MAX_HOPS` steps. A path never continues through a
   plant, technician or process, because "Hall 2" would connect everything with everything.
3. Look for kinds of components that caused incidents on several machines. F-80 and F-90 are different
   parts, but both are a "coolant filter".
4. Return the sections that state these facts. Text and graph results then take turns, and each source
   shows its relations to the model.

Because the graph returns sections and not bare facts, citations work as before.

## Example

*Which other machines contain the component that caused incident INC-2026-0140?*

| Step | Document | Fact |
| --- | --- | --- |
| 1 | Incident INC-2026-0140.txt | EL-6 EXPERIENCED INC-2026-0140. It does not name the cause |
| 2 | Maintenance record MR-2026-0911.txt | INC-2026-0140 RELATED_TO thermostatic valve TV-20 |
| 3 | Component register.txt | EL-10 and EL-12 HAS_COMPONENT TV-20. It does not name the incident |

The register shares almost no words with the question, so text search has no reason to prefer it.

### Measured result

`python -m app.evaluation.graph_demo` compares both strategies with the sample documents, the local
embedding model, the real reranker and a real Neo4j. Measured on 29 December 2026 with five results
per question:

| Question | `hybrid_rerank` | `graph` |
| --- | --- | --- |
| Which other machines contain the component that caused incident INC-2026-0140? | Misses the component register, so it cannot name EL-10 and EL-12 | Complete |
| Which machines experienced cooling failures, and what common component caused them? | Misses both incident reports | Complete: EL-8 and EL-9, both with a clogged coolant filter |

This shows that the idea works, not how often it helps: two questions, written for this purpose, with
fictional documents. **The facts were not extracted by a language model.** They are prepared replies
in `app/evaluation/data/graph_extractions.json`, because no API key was available. One of them is
wrong on purpose, and the check rejects it. With a key, `--live` extracts the facts for real.

## Example queries

Open http://localhost:7474 and sign in as `neo4j` with `NEO4J_PASSWORD`. The application uses the same
patterns with parameters.

```cypher
// Everything about one machine
MATCH (m:Machine {key: 'EL-8'})-[r]-(other:Entity)
RETURN m.key, type(r), other.name, r.quote, r.confidence;

// Which other machines contain the component that caused an incident?
MATCH (:Incident {key: 'INC-2026-0140'})-[:RELATED_TO]->(c:Component)<-[:HAS_COMPONENT]-(m:Machine)
RETURN DISTINCT c.name, m.key;

// Kinds of components that failed on several machines
MATCH (m:Machine)-[:EXPERIENCED]->(i:Incident)-[:RELATED_TO]->(c:Component)
WITH c.terms AS kind, collect(DISTINCT m.key) AS machines, collect(DISTINCT i.key) AS incidents
WHERE size(machines) > 1
RETURN kind, machines, incidents;

// How are two machines connected?
MATCH path = shortestPath((:Machine {key: 'EL-6'})-[*..6]-(:Machine {key: 'EL-12'}))
RETURN path;
```

## Safety

- **No free Cypher.** All queries are templates in `repository.py`. Users and models only supply
  parameters. Labels and relation types come from fixed lists, and path lengths are limited numbers.
- **Read-only sessions.** Neo4j itself refuses changes during a search.
- **Tenants.** Every query filters by tenant, and PostgreSQL checks the owner again before a section
  is returned.
- **Time limit.** `PLANTOPS_GRAPH__QUERY_TIMEOUT_SECONDS` stops slow queries.

## API

| Request | Purpose |
| --- | --- |
| `GET /api/v1/graph/entities?text=` | Find entities named in a text |
| `GET /api/v1/graph/relationships?key=EL-8` | All facts about one entity |
| `GET /api/v1/graph/incidents/{key}` | Machine, components and repairs of an incident |
| `GET /api/v1/graph/connection?first=&second=` | How two entities are connected |
| `GET /api/v1/graph/shared-failures` | Kinds of components that failed on several machines |
