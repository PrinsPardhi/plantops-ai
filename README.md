# PlantOps AI

An agentic RAG and knowledge intelligence platform for manufacturing operations.

**Status: Phase 1, basic RAG.** Upload manufacturing documents, ask questions and get answers that
are based only on those documents, with citations. If the documents do not contain the answer, the
assistant says so.

> There is no sign-in yet: everyone who can reach the API can see all documents. Run it only on your
> own machine and do not upload confidential files.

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
# 1. Configuration: afterwards, open .env and set DEEPINFRA_API_KEY and POSTGRES_PASSWORD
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

## Try it

1. Open http://localhost:4200/documents and upload the files from `sample-data/`.
2. Wait until every document is "Ready".
3. Open **Chat** and ask: *Why did machine EL-8 overheat?*
4. Click a number in the answer to read the source text.
5. Ask something the documents do not cover, such as *What does the canteen serve on Friday?* The
   assistant should answer that it cannot find sufficient evidence.

The sample documents are fictional. `scripts/create_sample_data.py` creates them.

## API

| Request | Purpose |
| --- | --- |
| `POST /api/v1/documents/upload` | Upload a file. Processing continues in the background |
| `GET /api/v1/documents` | List documents with their status |
| `GET /api/v1/documents/{document_id}` | Read one document |
| `DELETE /api/v1/documents/{document_id}` | Delete a document and its chunks |
| `POST /api/v1/chat` | Get the answer in one piece |
| `POST /api/v1/chat/stream` | Get the answer while it is written (server-sent events) |
| `GET /api/v1/health` | Check that the API is running |

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/chat -ContentType application/json `
  -Body '{"question": "Why did machine EL-8 overheat?", "file_types": ["pdf"], "top_k": 3}'
```

## Check the code

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```

This runs formatting, linting, type checks, tests, the production build and Compose validation. The
tests need neither Docker nor an API key: they use SQLite, an in-memory Qdrant and a fake provider.

## Folders

| Folder | Purpose |
| --- | --- |
| `frontend/` | Angular application |
| `backend/` | FastAPI application, database migrations and tests |
| `infrastructure/docker/` | Docker Compose file for PostgreSQL, Redis and Qdrant |
| `sample-data/` | Fictional documents to try the application |
| `docs/` | [Architecture](docs/architecture.md): every important folder and how they interact |
| `scripts/` | Developer scripts |

## Configuration

- `.env.example` explains every variable. Backend variables start with `PLANTOPS_`, except the ones
  shared with Docker Compose (`POSTGRES_`) and the DeepInfra ones.
- Frontend settings are in `frontend/src/environments/`. They are public, so never put secrets there.
- `.env` is ignored by Git. Add new variables to `.env.example` without real values.

## Known limits

- Scanned PDFs are rejected, because text recognition (OCR) is not included.
- Each question is answered on its own. Earlier questions are not remembered.
- Processing is lost when the backend restarts. Such documents are marked as failed; upload them again.
