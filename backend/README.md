# RAG backend

## Layout

- `rag_backend/app.py` — FastAPI application setup, middleware, health checks, and startup.
- `rag_backend/auth/` — password/JWT security.
- `rag_backend/core/` — database engine, metrics, and observability.
- `rag_backend/models/` and `schemas/` — SQLAlchemy entities and Pydantic API schemas.
- `rag_backend/routers/` — auth, workspace, and document endpoints.
- `rag_backend/services/` — shared authorization and application helpers.
- `rag_backend/rag/` — ingestion, retrieval, and vector-store utilities.
- `static/` — backend-served UI assets.
- `data/` — local uploads, extracted ingestion assets, and persistent Chroma stores. Runtime data is intentionally excluded from version control.
- `grafana/`, `prometheus.yml`, `docker-compose.yml` — local infrastructure and observability configuration.
- `examples/` — standalone experiments, not imported by the application.

## Run locally (PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn rag_backend.app:app --reload
```

Create and maintain your private `backend/.env` file with the required credentials, then install dependencies with `pip install -r requirements.txt`. The `.env` file is excluded by Git. Start the Celery worker from `backend` with:

```powershell
celery -A rag_backend.celery_app:celery_app worker --loglevel=info
```

Run infrastructure services from this directory with `docker compose up -d`.

## Run backend tests

Install the development dependencies and run the test suite from `backend`:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests cover password/JWT helpers, document parsing/chunking/metadata, API liveness and auth, upload validation/persistence/queueing, and Celery task success/failure handling. Database sessions and the Celery queue are faked; tests use temporary files and do not call OpenAI or require PostgreSQL/Redis.

Existing vector stores were relocated, not merged: `data/chroma/active_per_document` is the configured active store; the `legacy_*` folders are preserved for recovery/reference.
