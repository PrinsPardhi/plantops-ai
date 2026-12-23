# PlantOps AI

An agentic RAG and knowledge intelligence platform for manufacturing operations.

**Status: Phase 0, project foundation.** The Angular app shows the live status of the FastAPI
backend. There are no AI features yet, and the backend does not connect to the databases yet.

## Requirements

| Tool | Version |
| --- | --- |
| Python | 3.12 |
| Node.js | 22.22.3+, 24.15+ or 26+ |
| Docker Desktop | Compose v2 or newer |

Commands are for Windows PowerShell and start in the `plantops-ai` folder.

## First-time setup

```powershell
# 1. Configuration: afterwards, open .env and set POSTGRES_PASSWORD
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
# Databases (optional in Phase 0). --wait returns once every health check passes.
docker compose --env-file .env -f infrastructure/docker/docker-compose.yml up -d --wait
```

```powershell
# Backend
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --reload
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

Stop the databases and keep their data:

```powershell
docker compose --env-file .env -f infrastructure/docker/docker-compose.yml down
```

## Check the code

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```

This runs formatting, linting, type checks, tests, the production build and Compose validation.

## Folders

| Folder | Purpose |
| --- | --- |
| `frontend/` | Angular application |
| `backend/` | FastAPI application and its tests |
| `infrastructure/docker/` | Docker Compose file for PostgreSQL, Redis and Qdrant |
| `docs/` | [Architecture](docs/architecture.md): every important folder and how they interact |
| `scripts/` | Developer scripts |

## Configuration

- Backend settings come from environment variables or `.env`, and start with `PLANTOPS_`.
- Frontend settings are in `frontend/src/environments/`. They are public, so never put secrets there.
- `.env` is ignored by Git. Add new variables to `.env.example` without real values.
