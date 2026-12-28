# Phase 6 — AI Observability, Monitoring and Evaluation

Continue from the existing PlantOps AI project.

## Objective

Build an observability and evaluation system that makes the application measurable and debuggable.

## 1. Langfuse

Integrate Langfuse as the primary LLM observability platform.

Track:
- LLM requests
- Prompt versions
- Model names
- Input/output tokens
- Token cost when pricing data is available
- Latency
- Errors
- User feedback
- Evaluation scores

Trace RAG and agent execution.

## 2. LangSmith

Integrate LangSmith selectively for:
- LangGraph workflow debugging
- Tool execution inspection
- Agent experiments
- Dataset-based experiments
- Regression analysis

Avoid accidentally tracing the same operation twice without a reason.

Document how trace correlation works across the observability platforms.

## 3. OpenTelemetry

Instrument:
- FastAPI
- Database calls
- Qdrant calls
- Redis calls
- Background tasks
- Agent workflows

Use trace IDs and request IDs for correlation.

## 4. Prometheus

Expose application metrics.

Track:
- Request count
- Error count
- API latency
- P50/P95/P99 latency
- Active requests
- Queue backlog
- Database errors
- LLM request failures
- LLM latency

## 5. Grafana

Create dashboards for:

Application Health:
- API traffic
- Errors
- Latency

AI Performance:
- LLM latency
- Token usage
- Cost
- Model failures

RAG Quality:
- Recall@K
- MRR
- Retrieval latency
- Empty retrieval rate
- Citation coverage

Agent Performance:
- Workflow completion
- Agent execution time
- Tool failures
- Retry count
- Human approval count

## 6. Logs and traces

Add:
- Loki for logs
- Tempo for distributed traces

Keep logs structured and avoid sensitive information.

## 7. RAG evaluation

Create a golden evaluation dataset with manufacturing questions, expected answers and relevant source documents.

Implement:
- Recall@K
- Precision@K
- MRR
- Faithfulness
- Answer relevance
- Citation correctness

Use RAGAS where appropriate.

Do not fabricate evaluation results.

## 8. Regression tests

Add scenarios:
- Missing documents
- Conflicting documents
- Outdated SOPs
- Unauthorized document access
- LLM timeout
- Qdrant unavailable
- MCP tool failure
- Reviewer rejection

## Acceptance criteria

I should be able to inspect a question from the frontend and trace its execution through retrieval, LLM calls and agent tools.

Show the dashboards, evaluation results and an example failed request investigation.

Stop after Phase 6.
