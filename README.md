# PlantOps AI

An agentic RAG and knowledge intelligence platform for manufacturing operations.

**Status: Phase 7, production hardening.** The [engineering review](docs/review.md) says honestly what works, what is
tested and what is missing. Upload manufacturing documents, ask questions and get
answers that are based only on those documents, with citations. If the documents do not contain the
answer, the assistant says so. The search combines meaning and exact words, reranks the results and
can split complex questions. A knowledge graph connects machines, components and incidents across
documents.

For harder questions, a team of agents searches documents, manufacturing data and the graph, and
reviews the answer. Agents can propose maintenance tasks, which are only saved after your approval.

The same services are also available as tools through the Model Context Protocol (MCP), for the agents
and for other MCP clients.

Every answer can be traced from the page through search, model calls and agent tools. Grafana shows
metrics, traces and logs, and a golden dataset measures the quality.

Users sign in and have a role. Each plant (tenant) only sees its own documents.

> This is a learning project. Read the [known limits](#known-limits) before you make it available to
> others or upload confidential files.

## Architecture

```mermaid
flowchart LR
    Browser[Angular] --> API[FastAPI]
    Client[Other MCP clients] --> MCP
    subgraph Backend
        API --> RAG[RAG pipeline]
        API --> Agents[LangGraph agents]
        Agents --> MCP[MCP servers]
        Agents --> RAG
        MCP --> Services[Tenant-limited services]
        RAG --> Services
    end
    API --> Redis[(Redis queue)] --> Worker[Celery worker]
    Services --> PostgreSQL[(PostgreSQL)] & Qdrant[(Qdrant)] & Neo4j[(Neo4j)]
    Worker --> PostgreSQL & Qdrant & Neo4j
    RAG & Agents & Worker --> LLM[DeepInfra, optional second model]
    API & Worker -.-> Monitoring[Prometheus, Tempo, Loki, Grafana]
```

| Topic | In short | More |
| --- | --- | --- |
| RAG pipeline | Find sections by meaning and words, rerank them, answer only from them, check every citation | [Architecture](docs/architecture.md#how-rag-works-here), [retrieval](docs/retrieval.md) |
| LangGraph workflow | A supervisor sends tasks to research, data and graph agents. Analysis and review follow | [Agents](docs/agents.md#workflow) |
| MCP | Services as read-only tools, for our agents and other clients | [MCP](docs/mcp.md) |
| Observability | One trace ID connects the page, the model calls, the logs and the worker | [Observability](docs/observability.md) |
| Evaluation | 30 questions with known sources and answers. A drop in quality fails the check | [Evaluation](docs/evaluation.md) |
| Security | Permissions before every search and tool, limits, approval of changes | [Security](docs/architecture.md#security) |

**Technology:** Angular, TypeScript, Python 3.12, FastAPI, SQLAlchemy, LangChain, LangGraph, MCP SDK, Celery,
PostgreSQL, Redis, Qdrant, Neo4j, OpenTelemetry, Prometheus, Grafana, Loki, Tempo, Langfuse, LangSmith,
Docker Compose and Caddy.

## Requirements

| Tool | Version |
| --- | --- |
| Python | 3.12 |
| Node.js | 22.22.3+, 24.15+ or 26+ |
| Docker Desktop | Compose v2 or newer |
| DeepInfra account | An [API key](https://deepinfra.com/dash/api_keys). Usage is billed by DeepInfra |

Commands are for Windows PowerShell and start in the `plantops-ai` folder.

## First-time setup

```powershell
# 1. Configuration: afterwards, open .env and set DEEPINFRA_API_KEY,
#    POSTGRES_PASSWORD, NEO4J_PASSWORD and PLANTOPS_AUTH__JWT_SECRET
Copy-Item .env.example .env

# 2. Backend
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt

# 3. Frontend
cd frontend
npm.cmd ci
cd ..
```

If `backend\.venv` already exists and was created by `uv`, it has no `pip`. Use this instead:
`uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements-dev.txt`

## Run

Use a separate terminal for each part.

```powershell
# Databases. --wait returns once every health check passes.
docker compose --env-file .env -f infrastructure/docker/docker-compose.yml up -d --wait
```

```powershell
# Backend. The first command creates or updates the database tables.
cd backend
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Start the worker that processes uploaded documents in another terminal. Without it, documents stay
"Waiting". You do not need it with `PLANTOPS_QUEUE__MODE=inline`.

```powershell
cd backend
.venv\Scripts\python.exe -m celery -A app.jobs.worker worker --pool=solo
```

```powershell
# Only once: create your own account. The command asks for a password.
cd backend
.venv\Scripts\python.exe -m app.auth.create_admin you@example.com
# Optional: fictional machines, incidents and production figures for the agents
.venv\Scripts\python.exe -m app.manufacturing.load_sample_data
```

```powershell
# Frontend
cd frontend
npm.cmd start
```

| What | Address |
| --- | --- |
| Application | http://localhost:4200 |
| API documentation | http://localhost:8000/docs |
| Health check | http://localhost:8000/api/v1/health |
| Qdrant dashboard | http://localhost:6333/dashboard |
| Neo4j browser | http://localhost:7474 |
| Grafana, if you started [the monitoring](docs/observability.md) | http://localhost:3000 |

Stop the databases and keep their data:

```powershell
docker compose --env-file .env -f infrastructure/docker/docker-compose.yml down
```

## Try it

1. Open http://localhost:4200/documents, sign in, and upload the files from `sample-data/`.
2. Wait until every document is "Ready".
3. Open **Chat** and ask: *Why did machine EL-8 overheat?*
4. Click a number in the answer to read the source text.
5. Ask something the documents do not cover, such as *What does the canteen serve on Friday?* The
   assistant should answer that it cannot find sufficient evidence.

The first question downloads the reranker model (about 90 MB) to `.models/`, so it takes longer.

Documents show the number of facts found for the knowledge graph. To see it at work, choose **Hybrid +
knowledge graph** and ask: *Which other machines contain the component that caused incident
INC-2026-0140?*

Open **Agents** to let several agents work on a question. The page suggests examples, and
[Agents](docs/agents.md) explains what happens.

**After updating from Phase 1**, run `alembic upgrade head` and upload your documents again: the new
search needs new indexes.

The sample documents are fictional. `scripts/create_sample_data.py` creates them.

## Users and roles

| Role | Read, search, ask | Documents and maintenance tasks | Manage users |
| --- | --- | --- | --- |
| Viewer | x | | |
| Engineer | x | x | |
| Admin | x | x | x |

Admins add and block users under **Settings**. Changes apply to the next request of that user.
`create_admin --tenant plant-b` creates the first admin of another plant.

## Search methods

Choose one under the question on the chat page, or send `strategy` with a request. The default is
`PLANTOPS_RETRIEVAL__STRATEGY`.

| Strategy | What it does | Good for |
| --- | --- | --- |
| `dense` | Compares meaning | Questions that use other words than the document |
| `sparse` | BM25, compares words | Codes such as P-802 or E-311 |
| `hybrid` | Both, merged with Reciprocal Rank Fusion | Both, very fast |
| `hybrid_rerank` | `hybrid`, then a cross-encoder sorts the candidates | Default |
| `graph` | `hybrid_rerank` plus sections that are [connected in the knowledge graph](docs/graph.md) | Questions about connections between machines, parts and incidents |
| `advanced` | Also rewrites or splits the question and gives the model whole sections | Comparisons, questions with several parts |

`/search` shows the found chunks, all scores and the duration of each step, without an answer:

```powershell
# Sign in first. The API needs the token with every request.
$account = Get-Credential
$login = @{ email = $account.UserName; password = $account.GetNetworkCredential().Password }
$token = (Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/auth/login `
  -ContentType application/json -Body ($login | ConvertTo-Json)).access_token
$headers = @{ Authorization = "Bearer $token" }

$body = @{ question = "Compare EL-8 and EL-9"; strategy = "advanced"; top_k = 3 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/search -ContentType application/json `
  -Headers $headers -Body $body | ConvertTo-Json -Depth 5
```

## Deployment

`infrastructure/docker/docker-compose.production.yml` runs everything on one server, behind HTTPS.
[Deployment](docs/deployment.md) explains installation, secrets, backup, recovery, updates and options for AWS.

## Evaluation and benchmark

Measure the current search, and the answers if a model is configured. [More](docs/evaluation.md)

```powershell
cd backend
.venv\Scripts\python.exe -m app.evaluation.evaluate --provider local --check --save
```

Compare all search methods:

```powershell
cd backend
.venv\Scripts\python.exe -m app.evaluation.benchmark
```

It needs neither Docker nor an API key. See [the results and their limits](docs/benchmark.md).

Measure the speed. [Results and the bottleneck](docs/performance.md)

```powershell
.venv\Scripts\python.exe -m app.evaluation.performance --copies 2 --requests 40
```

This compares text search with the knowledge graph. It needs Neo4j, but no API key:

```powershell
.venv\Scripts\python.exe -m app.evaluation.graph_demo
```

## API

All requests except the sign-in and the health checks need a token. Too many requests get status 429 with a
`Retry-After` header. All details are at http://localhost:8000/docs, except in production.

| Request | Purpose |
| --- | --- |
| `POST /api/v1/auth/login` | Get a token for an e-mail address and password |
| `GET /api/v1/auth/me` | Read the signed-in user and their permissions |
| `POST /api/v1/auth/password` | Change the own password |
| `GET`, `POST /api/v1/users`, `PATCH /api/v1/users/{user_id}` | Manage users |
| `POST /api/v1/documents/upload` | Upload a file. Processing continues in the background |
| `POST /api/v1/documents/{document_id}/retry` | Process a failed document again |
| `GET /api/v1/documents` | List documents with their status |
| `GET /api/v1/documents/{document_id}` | Read one document |
| `DELETE /api/v1/documents/{document_id}` | Delete a document and its chunks |
| `POST /api/v1/chat` | Get the answer in one piece |
| `POST /api/v1/chat/stream` | Get the answer while it is written (server-sent events) |
| `POST /api/v1/agents/runs` | Let the agents answer a question (server-sent events) |
| `POST /api/v1/agents/runs/{run_id}/resume` | Approve or reject a task, or continue after an error |
| `/mcp/{server}/` | MCP servers `documents`, `database`, `graph` and `maintenance`. See [MCP](docs/mcp.md) |
| `POST /api/v1/documents/{document_id}/graph` | Build the knowledge graph of a document again |
| `GET /api/v1/graph/...` | [Explore the knowledge graph](docs/graph.md#api) |
| `POST /api/v1/search` | Get the matching chunks with scores and diagnostics |
| `POST /api/v1/feedback` | Say whether an answer helped |
| `GET /api/v1/quality` | Ratings and the latest evaluation |
| `GET /api/v1/health` | Check that the API is running |
| `GET /api/v1/ready` | Check that the databases answer |
| `GET /metrics` | Metrics for Prometheus |

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/chat -ContentType application/json `
  -Headers $headers -Body '{"question": "Why did machine EL-8 overheat?", "file_types": ["pdf"], "top_k": 3}'
```

## Check the code

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```

This runs formatting, linting, type checks, tests, the production build and Compose validation. The
tests need no API key: they use SQLite, an in-memory Qdrant and a fake provider. Some tests need the
running databases and are skipped without them, among them the end-to-end tests with real processes. They
remove what they create. Set `$env:REQUIRE_SERVICES = "1"` to make them fail instead of being skipped.

GitHub runs the same checks with `.github/workflows/ci.yml`.

## Folders

| Folder | Purpose |
| --- | --- |
| `frontend/` | Angular application |
| `backend/` | FastAPI application, database migrations and tests |
| `infrastructure/docker/` | Docker Compose files for the databases, the monitoring and production |
| `infrastructure/observability/` | Settings and dashboards of the monitoring |
| `sample-data/` | Fictional documents to try the application |
| `docs/` | [Architecture](docs/architecture.md), [retrieval](docs/retrieval.md), [knowledge graph](docs/graph.md), [agents](docs/agents.md), [MCP](docs/mcp.md), [observability](docs/observability.md), [evaluation](docs/evaluation.md), [benchmark](docs/benchmark.md), [performance](docs/performance.md), [deployment](docs/deployment.md) and [engineering review](docs/review.md) |
| `scripts/` | Code checks, sample data and backup |

## Configuration

- `.env.example` explains every variable. A double underscore marks a group: `PLANTOPS_RETRIEVAL__`. Backend variables start with `PLANTOPS_`, except the ones
  shared with Docker Compose (`POSTGRES_`) and the DeepInfra ones.
- Frontend settings are in `frontend/src/environments/`. They are public, so never put secrets there.
- `.env` is ignored by Git. Add new variables to `.env.example` without real values.

## Known limits

The most important ones. The [engineering review](docs/review.md) has the complete list.

- A real language model was only tried with the sample documents and [30 test questions](docs/evaluation.md#results).
- The knowledge graph can miss facts, and differs a little each time it is built.
- Only the production setup uses HTTPS. Do not make the development setup reachable from outside.
- The reranker allows about 2.4 searches per second on a laptop. See [performance](docs/performance.md).
- The word search (BM25) treats word forms and very common words as English.
- Scanned PDFs are rejected, because text recognition (OCR) is not included.
- Each question is answered on its own. Earlier questions are not remembered.
- The answers were judged by the same model that wrote them.
