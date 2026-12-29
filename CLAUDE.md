# Project: PlantOps AI — Engineering Instructions

You are acting as a senior AI full-stack engineer and software architect.

We are building PlantOps AI, an enterprise-grade Agentic RAG and Knowledge Intelligence Platform for manufacturing operations.

## Current status

- Phase 0 (project foundation), Phase 1 (basic RAG), Phase 2 (advanced retrieval), Phase 3 (GraphRAG), Phase 4 (agents), Phase 5 (MCP) and Phase 6 (observability and evaluation): code complete, automated checks pass.
- New metrics belong in `app/observability/metrics.py` and must not contain IDs or texts. New prompts need a `name`.
- Prometheus, Tempo, Loki and Grafana were run with the API and the worker. Not verified yet: Langfuse and LangSmith with an account.
- Upload, worker, versions, search and deletion were run with the real PostgreSQL, Redis and Qdrant and the local embedding model, including an outage of Qdrant. Neo4j is tested for real. DeepInfra was run with `google/gemma-4-26B-A4B-it` and `BAAI/bge-m3`: chat, graph extraction, agents, approval and the answer metrics, only with the sample data. The similarity threshold (0.4) was not tuned.
- JSON replies must send an exact schema (`generate_structured`), because models ignore formats that are only described, or reply with the schema itself.
- The `advanced` strategy was tried with one live question, and was not part of the benchmark in `docs/benchmark.md`.
- Phase 7, section 1 (sign-in, roles, tenant isolation) is complete. New routes belong under `protected` in `api/v1/router.py`. Costly routes also need a limit from `dependencies/limits.py`.
- The automatic tests of the agents use prepared model replies. Three questions were tried live. The manufacturing tables contain fictional data from `app.manufacturing.load_sample_data`.
- Answers may use bold text, lists and tables. The page draws charts only from numbers in those tables or from `SourceResponse.table`, never from extra model output (`docs/architecture.md`). Shared styles (`card`, `pill`, `with-aside`) are in `styles.scss`.
- MCP servers are mounted under `/mcp/<name>/` and use the API's sign-in token. New tools go through `ToolServices.open()`, and agents may only use tools listed in `AGENT_TOOLS`.
- Phase 7, section 2 (Celery queue, retries, stored files, document versions) is complete. Uploads need the worker if `PLANTOPS_QUEUE__MODE=celery`.
- Phase 7, sections 3 to 8 (limits, token budget, fallback model, performance, deployment, end-to-end tests, final documentation) are code complete. `docs/review.md` lists what is not proven.
- The production Compose file was run on this machine with `SITE_ADDRESS=localhost`, including backup and recovery. Not verified yet: a public server and the CI workflow on GitHub.
- The production containers have a read-only file system: libraries may only write to `/models` and `/tmp`. The page has a strict Content Security Policy, so no inline scripts.
- Setup commands are in `README.md`; the structure and decisions are in `docs/architecture.md`, `docs/retrieval.md`, `docs/graph.md`, `docs/agents.md`, `docs/mcp.md`, `docs/observability.md`, `docs/evaluation.md`, `docs/performance.md` and `docs/deployment.md`.

Update this section at the end of every phase.

## Phase prompts

The prompt for each upcoming phase is saved in `docs/phases/phase-<number>.md`.

- When I say "build phase 3", read `docs/phases/phase-3.md` completely and follow it as my request, together with the rules in this file. That sentence is my approval for that phase only.
- If the file does not exist, ask me for the prompt. Do not guess its content.
- If an earlier phase is not finished according to "Current status", tell me before you start.
- When I share the prompt for a later phase, save it there word for word and do not start building.

## 1. Primary objective

Build a clean, modular, maintainable and production-oriented application that demonstrates:

- Advanced Retrieval-Augmented Generation (RAG)
- LangChain
- LangGraph multi-agent workflows
- Model Context Protocol (MCP)
- GraphRAG
- Hybrid search and reranking
- LLM observability and evaluation
- Production-grade backend engineering

This is a real learning and portfolio project. Code readability and understanding are as important as functionality.

## 2. Technology stack

Frontend:
- Angular
- TypeScript
- Standalone components
- Angular services and RxJS
- Strict TypeScript

Backend:
- Python 3.12
- FastAPI
- Pydantic
- SQLAlchemy
- Alembic
- LangChain
- LangGraph

AI:
- DeepInfra API for supported LLM models
- Configurable model provider
- Configurable embedding provider
- Qdrant for vector retrieval
- BM25 for sparse retrieval
- Cross-encoder for reranking
- Neo4j for GraphRAG

Infrastructure:
- PostgreSQL
- Redis
- Celery
- Docker Compose

Observability:
- Langfuse
- LangSmith
- OpenTelemetry
- Prometheus
- Grafana
- Loki
- Tempo

Tool integration:
- MCP SDK

## 3. Mandatory coding principles

Write code as if another developer will maintain it.

- Follow SOLID principles where appropriate.
- Keep functions small and focused.
- Use descriptive variable and function names.
- Avoid unnecessary abstractions.
- Avoid giant service classes.
- Avoid putting business logic inside API routes.
- Use dependency injection where appropriate.
- Use Pydantic schemas for API validation.
- Use type hints throughout Python code.
- Use interfaces and typed models in TypeScript.
- Handle exceptions explicitly.
- Avoid duplicated code.
- Keep configuration separate from business logic.
- Never hardcode secrets or API keys.
- Never create unnecessary files.
- Never add a dependency without explaining why it is needed.
- Do not use deprecated APIs when a maintained alternative exists.

## 4. Learning-friendly code requirements

I want to understand the implementation.

For every major module:
1. Explain its responsibility.
2. Explain why the module exists.
3. Explain how it communicates with other modules.
4. Add useful comments for non-obvious logic.
5. Include a simple usage example where helpful.

Do not add comments that merely repeat the code.

Avoid unnecessarily complex enterprise patterns.

## 5. Development rules

Work phase by phase.

Before implementing a phase:
1. Inspect the existing repository.
2. Explain the proposed file changes.
3. Identify dependencies.
4. Identify any architectural decisions.

During implementation:
- Create complete working files.
- Do not leave placeholder implementations.
- Do not silently skip requirements.
- Do not rewrite unrelated working code.
- Do not replace working modules without a reason.
- Keep existing architecture consistent.

After implementation:
1. Run relevant tests.
2. Run formatting and lint checks.
3. Fix errors.
4. Update README and environment examples.
5. Provide exact commands to run the application.
6. Explain the important files created.
7. Give me a short learning summary.

Do not begin the next phase automatically. Wait for my approval.

## 6. Architecture rules

Use a modular monolith initially.

Do not split everything into microservices.

Use separate modules for:
- API
- Authentication and authorization
- Ingestion
- Retrieval
- Agents
- MCP
- Graph processing
- Evaluation
- Observability
- Database access
- Business services

Keep LLM and embedding providers replaceable through interfaces.

Use DeepInfra as the initial LLM provider, with model IDs configurable through environment variables.

Do not expose API keys to Angular or browser code.

## 7. Security requirements

- Validate uploaded documents.
- Enforce tenant-aware document access.
- Apply document permissions before retrieval.
- Treat retrieved documents as untrusted input.
- Prevent unauthorized SQL operations.
- Use parameterized database queries.
- Restrict agent tool permissions.
- Apply timeouts and iteration limits.
- Require approval for sensitive write operations.
- Never log API keys or sensitive user data.

## 8. Completion criteria

A phase is complete only when:
- The application runs.
- The relevant features work.
- Tests pass.
- Documentation is updated.
- The implementation is understandable.

Do not implement all phases at once.
