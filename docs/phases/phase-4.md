# Phase 4 — Multi-Agent System Using LangGraph

Continue from the existing PlantOps AI implementation.

Do not replace existing RAG and GraphRAG services. Agents must reuse them.

## Objective

Build a multi-agent enterprise assistant using LangGraph.

## 1. Agent architecture

Implement the following agents:

### Supervisor Agent
- Understand user intent.
- Classify the question.
- Decide which agents are required.
- Route tasks.
- Coordinate execution.

### Research Agent
- Use the advanced RAG pipeline.
- Retrieve relevant documents.
- Return evidence with citations.

### SQL Agent
- Query authorized manufacturing data.
- Use controlled SQL templates or validated read-only query execution.
- Return structured results.

Never permit unrestricted write SQL.

### Graph Agent
- Query Neo4j.
- Retrieve machine and incident relationships.
- Return structured graph evidence.

### Analysis Agent
- Compare evidence from multiple agents.
- Identify common patterns.
- Produce structured findings.

### Reviewer Agent
- Verify claims against evidence.
- Check citation coverage.
- Identify unsupported claims.
- Request additional retrieval when necessary.

## 2. LangGraph implementation

Demonstrate:
- StateGraph
- Typed state
- Nodes
- Edges
- Conditional edges
- Parallel execution where appropriate
- Checkpointing
- Workflow persistence
- Streaming
- Human-in-the-loop interrupts
- Retry and failure handling

Keep agent implementations in separate modules.

## 3. Workflow

Example question:

"Compare EL-8 and EL-9 maintenance incidents and identify the common failure pattern."

Expected workflow:

User
 -> Supervisor
 -> Research Agent
 -> SQL Agent
 -> Graph Agent
 -> Analysis Agent
 -> Reviewer Agent
 -> Final Answer

The Research, SQL and Graph agents should run in parallel when their tasks are independent.

The supervisor should not invoke every agent for every question.

## 4. State design

Use typed LangGraph state.

Track:
- Request ID
- User ID
- Tenant ID
- Original question
- Intent
- Selected agents
- Agent outputs
- Retrieved evidence
- Citations
- Errors
- Current workflow stage
- Review status

Avoid storing unnecessary sensitive data in checkpoints.

## 5. Human approval

Implement approval before sensitive write operations.

For this initial version, agents should not autonomously modify production records.

## 6. Frontend

Display:
- Current workflow status
- Selected agents
- Agent execution progress
- Retrieved evidence
- Final answer
- Citations
- Errors and retries

Use SSE or another suitable streaming approach.

## 7. Tests

Test:
- Simple RAG-only questions
- SQL-only questions
- Graph-only questions
- Multi-agent questions
- Parallel execution
- Reviewer rejection
- Insufficient evidence
- Tool failure
- Workflow resumption
- Maximum iteration limits

## Acceptance criteria

Demonstrate at least three different workflow patterns:
1. Simple document research.
2. Structured SQL-based analysis.
3. Multi-agent investigation involving RAG, SQL and GraphRAG.

Explain the complete LangGraph execution flow with state examples.

Stop after Phase 4.
