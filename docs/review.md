# Engineering review

State on 29 December 2026, version 0.9.0.

**Conclusion:** the application is complete enough for a demonstration and for a pilot with harmless
documents. It is **not proven to be ready for production**: a real language model has only answered a small
number of questions about short, fictional documents, and it has never run on a public server.

## What is implemented?

| Area | Content |
| --- | --- |
| RAG | Upload of PDF, Word, Excel, CSV, Markdown and text files, hybrid search, reranking, checked citations |
| GraphRAG | Facts with an exact quote as proof, questions across several documents |
| Agents | Supervisor, three evidence agents, analysis, review, tasks with approval |
| MCP | Four read-only servers, used by the agents and open to other clients |
| Access | Sign-in, three roles, separate tenants in all databases |
| Reliability | Queue with retries, versions, limits, token budget, second language model, readiness check |
| Operation | Metrics, traces, logs, dashboards, images, HTTPS proxy, backup, CI workflow |

## What is tested?

| Kind | Where |
| --- | --- |
| Unit and API tests | `backend/tests/`, most of them through the whole application |
| Integration with PostgreSQL, Redis, Qdrant, Neo4j | `test_agents.py`, `test_jobs.py`, `test_limits.py`, `test_graph_neo4j.py` |
| Security | `test_auth.py` (every route without a token), `test_untrusted_text.py`, `test_limits.py` |
| Tenant isolation | `test_auth.py`, `test_regression.py`, `test_mcp.py`, `test_search_index.py`, `test_graph_neo4j.py` |
| End to end | `test_end_to_end.py`: real processes and databases, from the sign-in to the deletion |
| Failure recovery | `test_end_to_end.py` (API and worker crash), `test_jobs.py`, `test_regression.py`, `test_fallback.py` |
| Deployment | By hand, see [Deployment](deployment.md#what-was-tested) |
| Quality of the search | [Evaluation](evaluation.md), with 30 questions |
| Speed | [Performance](performance.md) |

## What remains incomplete?

- **Real documents.** With `google/gemma-4-26B-A4B-it`, chat, knowledge graph, agents and approval worked
  for the sample documents, and [30 answers were measured](evaluation.md#results). Long, real manuals and
  other models were not tried. The automatic tests use an imitated model.
- **Repeatability.** The same document does not always lead to the same facts in the knowledge graph. In one
  of four runs, a document with 8 facts returned none, without an error.
- **Langfuse and LangSmith** have not been tried with an account.
- **The CI workflow** has never run on GitHub.
- **Browser tests.** Components have unit tests, but no automatic test clicks through the pages.

## What are the known limitations?

- The reranker limits one process to about 2.4 searches per second on a laptop.
- One server without a replacement. Up to a day of changes can be lost.
- Scanned documents are rejected, and the word search is made for English.
- A model can be deceived by instructions in a document. Permissions, citations and approval limit the
  damage, but cannot prevent a wrong answer.
- A citation proves that a source exists, not that it supports the sentence.
- The token budget uses estimates, not the numbers of the provider.
- Tokens cannot be revoked one by one. A new password or blocking the user ends all of them.

## What would a real enterprise deployment need?

1. An evaluation with a real model, real documents and people who know the machines
2. Sign-in through the company directory (OIDC or SAML) with a second factor
3. An audit log: who read, asked, changed and approved what
4. A penetration test, and a scan of dependencies and images in the CI workflow
5. A decision about which documents may be sent to an external AI provider, and a contract with it
6. Databases with replicas and recovery to any point in time, on more than one server
7. Alerts, somebody who receives them, and a practised recovery
8. A load test with realistic numbers of documents and users
9. Rules for how long documents, runs and ratings are kept
