"""All Prometheus metrics in one place.

Metrics count and measure. They never contain IDs, names or texts: every new label value creates
a new time series, and anyone who may read the metrics would see them.

Example: ``rate(plantops_llm_requests_total{status!="ok"}[5m])`` shows failing model calls.
"""

from prometheus_client import Counter, Gauge, Histogram

# Seconds. A search takes milliseconds, an answer of several agents can take minutes.
FAST = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
SLOW = (0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 40, 60, 120, 180, 300)

# --- API ---
# "status" also tells failures from successful requests, so there is no separate error counter.
HTTP_REQUESTS = Counter(
    "plantops_http_requests", "Finished requests", ["method", "route", "status"]
)
HTTP_DURATION = Histogram(
    "plantops_http_request_duration_seconds",
    "Time until the last byte of the response",
    ["method", "route"],
    buckets=(*FAST, 20, 40, 60, 120, 300),
)
ACTIVE_REQUESTS = Gauge("plantops_http_active_requests", "Requests being answered right now")
DATABASE_ERRORS = Counter("plantops_database_errors", "Failed database calls", ["type"])

LIMITED_REQUESTS = Counter(
    "plantops_limited_requests", "Requests refused because of a limit", ["limit"]
)

# --- Background jobs ---
QUEUE_BACKLOG = Gauge("plantops_queue_backlog", "Jobs that wait for a worker")
JOBS = Counter("plantops_jobs", "Finished attempts of background jobs", ["task", "outcome"])
SUSPICIOUS_DOCUMENTS = Counter(
    "plantops_suspicious_documents", "Documents with text that looks like instructions for a model"
)
JOB_DURATION = Histogram(
    "plantops_job_duration_seconds", "Time of one attempt", ["task"], buckets=(*SLOW, 600, 900)
)

# --- Language model ---
LLM_REQUESTS = Counter("plantops_llm_requests", "Model calls", ["prompt", "model", "status"])
LLM_DURATION = Histogram(
    "plantops_llm_request_duration_seconds",
    "Time until the reply was complete",
    ["prompt", "model"],
    buckets=SLOW,
)
LLM_TOKENS = Counter("plantops_llm_tokens", "Tokens", ["model", "direction"])
LLM_COST = Counter("plantops_llm_cost_dollars", "Calculated from the configured prices", ["model"])

# --- Retrieval and answers ---
RETRIEVALS = Counter("plantops_retrievals", "Searches", ["strategy", "outcome"])
RETRIEVAL_DURATION = Histogram(
    "plantops_retrieval_duration_seconds", "Time of one search", ["strategy"], buckets=FAST
)
RETRIEVAL_STAGE_DURATION = Histogram(
    "plantops_retrieval_stage_duration_seconds", "Time of one step", ["stage"], buckets=FAST
)
ANSWERS = Counter("plantops_answers", "Answers in the chat", ["grounded"])
CITATION_COVERAGE = Histogram(
    "plantops_citation_coverage",
    "Share of sentences in an answer that cite a source",
    buckets=(0.25, 0.5, 0.75, 0.99, 1),
)
FEEDBACK = Counter("plantops_feedback", "Ratings by users", ["rating"])
EVALUATION_SCORE = Gauge("plantops_evaluation_score", "Latest saved evaluation", ["metric"])

# --- Agents ---
AGENT_RUNS = Counter("plantops_agent_runs", "Runs of the workflow", ["outcome"])
AGENT_RUN_DURATION = Histogram(
    "plantops_agent_run_duration_seconds", "Time of one run", buckets=SLOW
)
AGENT_STEP_DURATION = Histogram(
    "plantops_agent_step_duration_seconds", "Time of one step", ["agent"], buckets=SLOW
)
AGENT_RETRIES = Counter("plantops_agent_retries", "Steps that were tried again", ["agent"])
TOOL_CALLS = Counter("plantops_tool_calls", "MCP tool calls by agents", ["tool", "outcome"])
APPROVALS = Counter("plantops_approvals", "Decisions about proposed tasks", ["decision"])
