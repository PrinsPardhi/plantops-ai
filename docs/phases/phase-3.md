# Phase 3 — GraphRAG with Neo4j

Continue from the existing PlantOps AI project.

## Objective

Introduce knowledge graph-based retrieval to answer questions involving relationships between machines, components, incidents and maintenance activities.

## 1. Neo4j integration

Add Neo4j Community using Docker Compose.

Implement:
- Database configuration
- Connection management
- Repository layer
- Safe Cypher query execution

## 2. Graph data model

Create entities:

Machine
Component
Incident
MaintenanceRecord
Technician
Plant
ProductionProcess

Create relationships such as:

Machine -HAS_COMPONENT-> Component
Machine -EXPERIENCED-> Incident
Incident -RELATED_TO-> Component
MaintenanceRecord -RESOLVED-> Incident
Technician -PERFORMED-> MaintenanceRecord
Machine -LOCATED_IN-> Plant

## 3. Entity extraction

Extract entities and relationships from ingested documents.

Use structured LLM outputs with Pydantic validation.

Implement:
- Entity normalization
- Duplicate entity detection
- Relationship validation
- Source document tracking
- Extraction confidence

Do not blindly insert LLM-generated relationships into Neo4j.

## 4. Graph indexing

Build graph ingestion pipelines.

Synchronize document updates and deletion with the graph.

## 5. Graph retrieval

Implement:
- Entity search
- Relationship search
- Connected component retrieval
- Multi-hop relationship retrieval
- Incident relationship exploration

Avoid unrestricted arbitrary Cypher generated directly by the LLM.

Use controlled, parameterized query templates.

## 6. Hybrid GraphRAG

Combine:
- Vector retrieval
- BM25 retrieval
- Knowledge graph retrieval

Merge evidence and pass it to the answer generation service.

Preserve source references.

## 7. Example scenario

User asks:

"Which machines experienced cooling failures, and what common component caused them?"

The system should:
1. Find relevant incidents.
2. Identify machines.
3. Find related components.
4. Retrieve supporting documents.
5. Generate a grounded answer.

## 8. Testing

Test:
- Entity extraction
- Relationship extraction
- Duplicate detection
- Graph ingestion
- Graph retrieval
- Multi-hop retrieval
- Vector + graph evidence merging

## Acceptance criteria

Demonstrate a question that cannot be answered as effectively using isolated document similarity alone but can be answered through relationships in the graph.

Document the graph schema and example Cypher queries.

Stop after Phase 3.
