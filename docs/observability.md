# Observability

How to find out what the application did, how long it took and what it cost.

```
API and worker --+--> traces  --> Tempo ----+
                 |            --> Langfuse  |
                 +--> logs    --> Loki -----+--> Grafana
                 +--> metrics <-- Prometheus+
```

| Signal | Question it answers | Example |
| --- | --- | --- |
| Metrics | Is something wrong, and since when? | 5 percent of the model calls fail |
| Traces | Where in this request? | The model call took 40 of 41 seconds |
| Logs | What exactly happened there? | `OpenAIAPIError` |

## Start it

It is optional and needs about 1 GB of memory. Set `GRAFANA_PASSWORD` in `.env` and remove the `#` in
front of the addresses under "Observability". Then:

```powershell
docker compose --env-file .env -f infrastructure/docker/docker-compose.observability.yml up -d
```

Restart the backend and the worker, and open http://localhost:3000 (user `admin`).

## One ID connects everything

Every request gets a **trace ID**. The worker and the MCP servers receive it as well (W3C
`traceparent`), so an upload and its processing are one trace.

| Where | How to find it |
| --- | --- |
| Chat and agents page | **Show how this was answered** under every answer, also under a failed one |
| Log lines | `trace_id` and `request_id` |
| Tempo | The trace ID. A request ID can be searched with `{ .plantops.request_id = "..." }` |
| Langfuse | The same trace ID, because it reads the same spans |
| Ratings | Stored with the trace ID in the table `feedback` |

LangSmith is different. It has its own run IDs, and is only used by
`app.evaluation.agent_experiment`.

## What is measured

| Part | Spans | Metrics |
| --- | --- | --- |
| API | One per request | Requests by route and status, duration, active requests |
| PostgreSQL | One per query, without values | Errors by type |
| Qdrant | `qdrant.search`, `qdrant.add`, `qdrant.delete` | In the search duration |
| Redis and Celery | Sending and running a job | Waiting jobs, attempts by outcome, duration |
| Search | `retrieval` and every step in it | Duration, searches without a result |
| Model | `llm.<prompt>` with model, version, tokens and cost | Calls by status, duration, tokens, cost |
| Answers | | Share of sentences with a source, ratings |
| Agents | `agent.<name>`, `tool.<name>` | Runs by outcome, duration, retries, tool failures, decisions |

All metrics are defined in `backend/app/observability/metrics.py`.

**Prompt versions** are the first 8 characters of a hash of the rules. They change with every edit, so
nobody can forget to raise them. Prompts that contain a list of tools or limits also change with those.

**Costs** are only calculated if you set the prices of your model. They are never estimated.

## Dashboards

| Dashboard | Shows |
| --- | --- |
| Application health | Traffic, errors, P50, P95 and P99 latency, waiting jobs, database errors |
| AI performance | Latency, tokens, cost and failures of the model |
| RAG quality | Latest evaluation, search latency, searches without a result, sources, ratings |
| Agent performance | Runs, duration, tool failures, retries, decisions by people |
| One request | A trace with its log lines |

They are files in `infrastructure/observability/grafana/dashboards/` and cannot be edited in Grafana.

## Example: why did this answer fail?

This is a real run with the PostgreSQL, Redis, Qdrant and Tempo servers. The language model was
replaced by a local server that answered with an error on purpose.

1. **The user** sees *The AI provider is not available right now* and clicks **Show how this was
   answered**.
2. **The trace** shows the whole request:

   | Step | Duration | |
   | --- | --- | --- |
   | `POST /api/v1/chat/stream` | 4115 ms | |
   | `SELECT` (user) | 2 ms | |
   | `retrieval` | 1195 ms | |
   | `retrieval.search`, with two `qdrant.search` at the same time | 545 ms | |
   | `retrieval.rerank` | 650 ms | |
   | `llm.answer` | 2909 ms | `ai_provider_unavailable` |

   The search worked. The model did not. Its step is much longer than one attempt, because the client
   tries again twice.
3. **The log lines** below name the technical reason: `AI provider call failed`, `OpenAIAPIError`.
4. **AI performance** shows whether this is one failure or many: *Failures by reason*.

Conclusion: nothing is wrong with the documents or the question. Check the status of the provider.

## Privacy

- Questions, answers, document text and generated queries are not in metrics, logs or traces. SQL
  spans contain the statement, but not its values.
- `PLANTOPS_OBSERVABILITY__CAPTURE_CONTENT=true` adds prompts and answers to the traces. This makes
  Langfuse much more useful, but the text then leaves the application, also to Tempo. Only use it with
  documents that may be stored there.
- `/metrics` has no sign-in. It contains no names or texts, but a reverse proxy must not publish it.

## Langfuse and LangSmith

**Langfuse** receives the AI steps of normal requests: set `PLANTOPS_OBSERVABILITY__LANGFUSE_PUBLIC_KEY`
and `..._SECRET_KEY`. It shows every model call with its prompt, version, tokens and cost, and the
ratings and evaluation scores of a trace. Database queries are left out.

**LangSmith** compares versions of the agents on the golden dataset:

```powershell
$env:LANGSMITH_API_KEY = "..."
.venv\Scripts\python.exe -m app.evaluation.agent_experiment --limit 5
```

LangChain would report to LangSmith on its own as soon as `LANGSMITH_TRACING` is set on a computer. The
application switches this off, so no request is recorded twice or sent somewhere by accident.

## Limits

- Langfuse and LangSmith have not been tried with a real account. Tests check the spans and which of
  them Langfuse would get.
- Celery starts several processes on Linux without `--pool=solo`. The metrics port then only shows the
  main process. Start several workers with `--pool=solo` instead.
- There are no alerts yet.
