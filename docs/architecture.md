# Architecture

PlantOps AI is a modular monolith: one backend application, divided into modules with clear
responsibilities. This keeps development simple while leaving room to separate modules later.

```
Browser (Angular) --HTTP/JSON--> FastAPI --(later phases)--> PostgreSQL, Redis, Qdrant
```

## Backend: `backend/app/`

| Folder | Responsibility | Used by |
| --- | --- | --- |
| `main.py` | Creates the application and connects its parts | Uvicorn, tests |
| `api/` | Routes. They translate HTTP to service calls and contain no business logic | `main.py` |
| `schemas/` | Shape of API requests and responses (Pydantic) | `api/`, `core/` |
| `dependencies/` | Objects that FastAPI injects into routes, such as settings | `api/` |
| `config/` | Typed settings read from the environment | `main.py`, `dependencies/` |
| `core/` | Logging, error handling and request IDs | `main.py` |
| `services/` | Business logic, unaware of HTTP. Empty in Phase 0 | `api/` |
| `repositories/` | Database access. Empty in Phase 0 | `services/` |
| `models/` | Database tables (SQLAlchemy). Empty in Phase 0 | `repositories/` |

Calls go in one direction: `api -> services -> repositories -> models`. A service can therefore be
tested without HTTP, and a database can change without touching the routes.

### What happens to a request

1. The CORS middleware checks whether the browser origin is allowed.
2. `RequestContextMiddleware` assigns a request ID, which appears in every log line and in the
   `X-Request-ID` response header.
3. The route runs and returns a schema.
4. If something fails, the client receives the same JSON structure every time:

```json
{
  "error": {
    "code": "not_found",
    "message": "Not Found",
    "request_id": "0f8c...",
    "fields": []
  }
}
```

Unexpected errors are logged in full, but the client only sees a generic message.

### Adding an endpoint

1. Describe the response in `schemas/`.
2. Write the logic in `services/`.
3. Add a route file in `api/v1/` and include it in `api/v1/router.py`.

## Frontend: `frontend/src/`

| Folder | Responsibility |
| --- | --- |
| `environments/` | Public settings for development and production |
| `app/core/` | Services used once across the app: API access and backend health |
| `app/shared/layout/` | The frame around each page: shell, sidebar and header |
| `app/shared/ui/` | Small reusable components without business logic |
| `app/features/` | One folder per page, downloaded when the page is first opened |

Features use `core` and `shared`, but never import from each other.

Every request goes through `ApiService`, which adds the base URL and converts failures to `ApiError`.
`HealthService` shows the pattern: RxJS handles the polling, and a signal gives components the result.

## Decisions

| Decision | Reason |
| --- | --- |
| Application code runs outside Docker during development | Faster reloads, easier debugging, less memory |
| The health check does not query the databases | The backend does not use them yet. A separate readiness check follows with the first connection |
| Plain ASGI middleware | Works with streamed responses, which chat will need |
| Python's standard `logging` with a small JSON formatter | No extra dependency for a simple need |
| Database ports are only reachable from this machine | Redis and Qdrant run without a password locally |
