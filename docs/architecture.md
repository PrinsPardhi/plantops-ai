# Architecture

PlantOps AI is a modular monolith: one backend application, divided into modules with clear
responsibilities. This keeps development simple while leaving room to separate modules later.

```
Browser (Angular) --> FastAPI --> PostgreSQL   documents, their status and their sections
                              --> Qdrant       text chunks in a dense and a sparse index
                              --> Neo4j        machines, components, incidents and their relations
                              --> DeepInfra    embeddings, answers and query planning
                              --> reranker     runs inside the backend process
                              --> Redis        queue of documents that wait for processing
                                    |
                                    v
                                 worker        a second backend process that handles the queue
```

## How RAG works here

A language model knows nothing about your machines. Retrieval-augmented generation (RAG) therefore
searches your documents first, and gives the model only the matching text to answer from.

### Uploading a document

```
upload --> validate --> save as "pending" --> response to the browser
                             |
                             +--> worker: load --> split --> describe --> index --> "ready"
```

1. **Validate** (`ingestion/validation.py`): checks size, type and that the content matches the type.
2. **Detect duplicates** (`services/document_service.py`): compares the SHA-256 hash of the content.
3. **Load** (`ingestion/loaders.py`): extracts text in sections, each with a location like "Page 3".
4. **Split** (`ingestion/chunking.py`): cuts sections into parents of up to 2,000 characters, and
   each parent into overlapping chunks of up to 1,000 characters.
5. **Describe** (`ingestion/contextualization.py`): adds where each chunk belongs, next to its text.
6. **Index** (`retrieval/search_index.py`): saves every chunk in the dense and the sparse index.

`ingestion/pipeline.py` runs steps 3 to 6. If one fails, it removes partial chunks and saves the
reason, which the documents page shows.

### Background jobs

`jobs/queue.py` sends the ID of the document to Redis, and the worker in `jobs/worker.py` takes it from
there. The file itself is stored in PostgreSQL.

| Situation | What happens |
| --- | --- |
| Temporary error, for example Qdrant does not answer | The job runs again after 10, then 20 seconds. After three attempts the document is "Failed" |
| Permanent error, for example a damaged file | "Failed" at once |
| Failed document | **Try again** on the documents page. No new upload is needed |
| The same job arrives twice | Only the first one can claim the document. The other one stops |
| The worker crashes | Redis offers the job again after about 30 minutes. A new worker also sends lost jobs again when it starts |
| Redis is not available | The upload reports it, and the document can be tried again later |

**Versions.** Another file with the same name becomes the next version. As soon as it is ready, the old one
leaves the search and the knowledge graph, so answers never quote outdated rules. It stays in the list as
"Old version". Uploading it again makes it the newest version. Deleting the newest version does not bring
back the old one.

**Deleting** removes a document from the indexes first and from the database last. If an index does not
answer, the document stays visible and can be deleted again.

Afterwards, `graph/indexer.py` adds the facts of the document to the knowledge graph. See
[Knowledge graph](graph.md).

### Answering a question

```
question --> retrieve --> prompt with numbered sources --> model --> check citations
                 |
                 +--> nothing found: "insufficient evidence", no model call
```

1. **Retrieve** (`retrieval/pipeline.py`): finds the best chunks. [Retrieval](retrieval.md) explains
   every step with an example.
2. **Build the prompt** (`rag/prompt.py`): numbers the chunks and tells the model to use only them.
3. **Generate** (`ai/deepinfra.py`): the model answers and cites sources by number.
4. **Check citations** (`rag/citations.py`): removes numbers that do not exist. An answer without any
   valid citation is replaced by the "insufficient evidence" message.

`services/rag_service.py` connects these steps.

**Why citations cannot be made up:** the model only writes numbers. File names, locations and excerpts
come from our own data. What the check cannot prove is that a cited source really supports the
sentence, so readers can open the original text behind every number.

### Streaming

`POST /chat/stream` sends server-sent events: many `token` events, then one `done` or `error` event.
Citations can only be checked when the answer is complete, so `done` contains the checked answer and
replaces the streamed text. Errors need their own event because status 200 has already been sent.

## Backend: `backend/app/`

| Folder | Responsibility | Used by |
| --- | --- | --- |
| `main.py` | Creates the application and connects its parts | Uvicorn, tests |
| `api/` | Routes. They translate HTTP to service calls and contain no business logic | `main.py` |
| `schemas/` | Shape of API requests and responses (Pydantic) | `api/`, `services/`, `core/` |
| `agents/` | The team of agents. See [Agents](agents.md) | `services/agent_service.py` |
| `jobs/` | Background jobs, their queue and the Celery worker | `services/document_service.py` |
| `mcp/` | Offers services as tools and calls such tools. See [MCP](mcp.md) | `main.py`, `agents/` |
| `manufacturing/` | Prepared queries for machines, incidents and production figures | `agents/`, `services/` |
| `auth/` | Passwords, tokens, roles and their permissions | `dependencies/`, `services/` |
| `dependencies/` | Builds the services that FastAPI injects into routes | `api/` |
| `services/` | Business logic: managing documents and answering questions | `api/` |
| `ingestion/` | Turns a file into indexed chunks | `api/`, `services/` |
| `retrieval/` | Finds chunks. Only `chunk_collection.py` knows Qdrant | `services/`, `ingestion/` |
| `graph/` | Extracts facts, checks them and follows their relations. Only `repository.py` contains Cypher | `ingestion/`, `retrieval/`, `services/` |
| `evaluation/` | Measures search and answers with a fixed set of questions. See [Evaluation](evaluation.md) | Run by hand |
| `observability/` | Metrics, traces and model costs. See [Observability](observability.md) | All modules |
| `limits/` | Request limits and token budgets, counted in memory or Redis | `dependencies/`, `mcp/`, `core/` |
| `rag/` | Prompt and citation rules | `services/` |
| `ai/` | AI providers. The only module that knows DeepInfra | `ingestion/`, `retrieval/`, `services/` |
| `repositories/` | Database queries | `services/` |
| `models/` | Database tables (SQLAlchemy) | `repositories/`, `ingestion/` |
| `config/` | Typed settings read from the environment | `main.py`, `dependencies/` |
| `core/` | Logging, errors, request IDs. `resources.py` creates and connects all modules | `main.py` |

`backend/migrations/` contains the database migrations. After changing a model, create one with
`.venv\Scripts\python.exe -m alembic revision --autogenerate -m "description"` and review it.

### Replacing the AI provider

`ai/interfaces.py` describes what the application needs: `ChatProvider` and `EmbeddingProvider`. To add
a provider, write a class with the same methods, then add it to `ai/factory.py` and to the allowed
values in `config/settings.py`. Nothing else changes. The tests use the same idea for their fakes.

### When something fails

| Failure | What happens |
| --- | --- |
| First language model | The second one takes over, if configured. A started answer is never continued by another model |
| PostgreSQL | Status 503. Waiting for a connection and for a query is limited |
| Redis | Questions still work. Limits are counted per process, and uploads can be tried again later |
| Neo4j | Text search still works |
| Reranker | The order of the hybrid search is used |
| API or worker crash | Nothing is lost: a new worker looks for unfinished documents |

`/health` says whether the process runs, and `/ready` whether it can answer questions.

### What happens to a request

1. The CORS middleware checks whether the browser origin is allowed.
2. `RequestContextMiddleware` assigns a request ID, which appears in every log line and in the
   `X-Request-ID` response header.
3. The route runs and returns a schema.
4. If something fails, the client receives the same JSON structure every time:

```json
{
  "error": {
    "code": "document_not_found",
    "message": "The document does not exist.",
    "request_id": "0f8c...",
    "fields": []
  }
}
```

Unexpected errors are logged in full, but the client only sees a generic message.

## Frontend: `frontend/src/`

| Folder | Responsibility |
| --- | --- |
| `environments/` | Public settings for development and production |
| `app/core/` | Services used across the app: API access, documents and backend health |
| `app/shared/layout/` | The frame around each page: shell, sidebar and header |
| `app/shared/ui/` | Small reusable components without business logic |
| `styles.scss` | Colours, buttons, cards, tables and states that every page shares |

### How an answer becomes text, tables and charts

1. The prompt (`app/rag/prompt.py`) allows a small part of Markdown: bold text, lists and tables.
2. `cited-answer/answer-blocks.ts` turns it into typed blocks. Angular escapes their text, so an answer can
   never bring HTML, links or images into the page.
3. `data-chart/chart-data.ts` decides whether a table suits a chart. Named rows become bars, and values over
   time become lines. Tables with mixed units, codes or more than four lines stay tables.

The language model never provides data for a chart separately. In the chat, a chart shows the numbers of the
table in the answer. For agents, it shows the rows of the database (`SourceResponse.table`), which no model has
changed. The table is always near the chart. No chart library is used, because bars and lines need little code.
| `app/features/` | One folder per page, downloaded when the page is first opened |

Features use `core` and `shared`, but never import from each other.

Every request goes through `ApiService`, which adds the base URL and converts failures to `ApiError`.
RxJS handles requests, streams and polling; signals hold what the page shows.

## Security

| Risk | Protection |
| --- | --- |
| Disguised or malicious files | The content must match the type. Size and unpacked size are limited |
| Instructions hidden in a document | Documents are escaped, marked as sources and declared "not instructions" |
| HTML in an answer | Angular shows answers as text, never as HTML |
| Leaked API key | The key stays in the backend and is masked in settings |
| Sensitive data in logs | Questions, answers and document text are not written to the log |
| SQL injection | All queries use SQLAlchemy parameters |
| Guessed passwords | Failed sign-ins are limited per address and computer, also for the right password afterwards |
| Overload or a surprising bill | Limits per user, a size limit for prompts and a daily token budget per tenant |
| Insecure production setup | The start fails without passwords and the sign-in secret. Only the proxy is reachable |

**Instructions hidden in documents** are answered in layers, because no single one is certain:

1. Invisible characters are removed (`ingestion/untrusted_text.py`), and suspicious text is reported in the
   log and as a metric. It is not blocked: a security manual may contain such sentences.
2. The prompt marks documents as data. This is a request to the model, not a protection.
3. An answer without a valid citation is not shown.
4. The model has no rights. Searches are limited to the tenant, tools to the role of the user, and a person
   approves every change. This layer also works when the others fail.

Every document, chunk and search carries a tenant ID, and both indexes and all document queries filter
by it. `get_tenant_id` in `dependencies/services.py` is the only place that decides the tenant of a
request, and it takes it from the signed-in user.

### Sign-in and permissions

```
request with token -> signature and expiry -> load user -> permission of the route -> tenant filter
```

- **Everything is locked by default.** `api/v1/router.py` puts all routes except the sign-in and the
  health check behind a permission. A test calls every route without a token to prove it.
- **The token only contains the user ID.** Role, tenant and blocking are read from the database for
  every request, so changes apply immediately. The price is one short query per request.
- **A new password ends all sign-ins** of that user, because it raises `token_version`.
- **Passwords** are stored as scrypt hashes. An unknown address takes as long as a wrong password.
- **The browser keeps the token in `sessionStorage`** and sends it as a header. Other websites cannot
  misuse it as they could a cookie, but a script injected into our own page could read it. Angular
  escapes all displayed text to prevent that.
- **Signing out reloads the page**, so no answers stay in memory for the next person.
- **Hidden buttons are not security.** The API checks every permission itself.

## Decisions

| Decision | Reason |
| --- | --- |
| Agents choose prepared queries instead of writing SQL | A wrong or manipulated model cannot read other tables or change data |
| MCP servers are part of the backend and use HTTP | No extra processes to run, and moving them only changes an address |
| Agents call MCP tools with the token of the user | A tool can never do more than the user may do |
| The final agent answer is not written by a model | Only reviewed statements reach the user |
| Unfinished agent runs are saved with LangGraph's synchronous PostgreSQL saver in threads | The asynchronous one does not work with the event loop on Windows |
| Neo4j 5.26 instead of the newest version | Long-term support release |
| The graph returns document sections, not bare facts | Every answer can still cite and show its source |
| Facts are only saved with an exact quote | Prevents the model from inventing relations unnoticed |
| Text and graph results are not reranked together | A connected section often does not resemble the question, so the reranker would drop it |
| A failed graph does not fail the document | Text search still works, and the graph can be built again |
| DeepInfra also provides the embeddings | It has an embeddings endpoint. A local model is available as an alternative |
| BM25 vectors are stored in Qdrant | No separate search server, and the same filters as the dense index. Our own code calculates the word weights |
| `fastembed` runs the reranker | It uses ONNX instead of PyTorch, which would need several hundred MB more |
| One Qdrant collection per embedding model | Vectors from different models cannot be compared |
| Celery with Redis processes documents, and an `inline` mode works without a worker | Jobs survive a restart of the API. Tests and small setups need no extra process |
| Original files are stored in PostgreSQL | The worker needs no shared folder, and one backup contains everything |
| The document status is the result of a job, not a Celery result | One place to look, and nothing extra in Redis |
| OpenTelemetry creates the traces, and Tempo and Langfuse both read them | Measured once, the same IDs everywhere, and each tool can be replaced |
| Traces and logs go directly to Tempo and Loki, without a collector | One service less. The addresses are settings, so a collector can be added |
| The latest evaluation is stored in PostgreSQL | The page and Prometheus read the same numbers |
| The file name is embedded together with each chunk | A chunk like "the flow was too low" does not say which machine it is about |
| Application code runs outside Docker during development | Faster reloads, easier debugging, less memory |
| The health check does not query the databases | It answers "is the process running?", even when a database is down. `/ready` asks them |
| Limits also work without Redis | Each process then counts alone. Neither the application nor the protection stops |
| Token budgets use estimates | They work for every provider and before a call. The price is less precision |
| Caddy is the reverse proxy | It gets HTTPS certificates by itself and also serves the Angular files |
| Only PostgreSQL is backed up | It contains the original files, so `jobs/reindex.py` can rebuild Qdrant and Neo4j |
| Plain ASGI middleware | Passes streamed answers through without delay |
| Python's standard `logging` with a small JSON formatter | No extra dependency for a simple need |
| Database ports are only reachable from this machine | Redis and Qdrant run without a password locally |
