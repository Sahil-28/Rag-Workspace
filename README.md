# RAG Workspace

A full-stack document question-answering application. Sign in, organize documents into workspaces, upload PDF, Markdown, or text files, and ask questions in natural language. It is designed to answer using retrieved content from your documents, and every answer includes source references.

![License](https://img.shields.io/badge/license-MIT-green)
![Angular](https://img.shields.io/badge/Angular-DD0031?logo=angular&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Celery](https://img.shields.io/badge/Celery-37814A?logo=celery&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-DC382D?logo=redis&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

<!-- Add a screenshot or GIF of the app here, e.g.:
![Demo](docs/demo.gif)
-->

## Features

- **Authentication**: email/password registration and login, plus Google sign-in, with bearer-token (JWT) protected API routes
- **Workspaces**: user-owned workspaces and documents, with retrieval across a single document or a whole workspace
- **Local document upload**: PDF, Markdown, and text files uploaded from your computer, with indexing status tracking
- **Background indexing**: extraction, chunking, embedding, and indexing run asynchronously in a Celery worker, so the API stays responsive
- **Semantic search**: questions are embedded and matched against stored chunks by similarity
- **Answers with sources**: LLM-generated answers are returned with references to the source chunks
- **Rate limiting**: Redis-backed counters protect the authentication endpoints
- **Observability**: Prometheus/Grafana metrics, Flower for Celery monitoring, and optional Sentry error reporting
- **Persistent vector storage**: ChromaDB data is kept on disk between restarts

## How It Works

```mermaid
flowchart LR
    L[Sign in<br/>email/password or Google] --> API[FastAPI API<br/>bearer-token auth]
    API --> A[Upload file to workspace]
    A --> FS[(Local filesystem<br/>backend/data/uploads/)]
    A --> PG[(PostgreSQL<br/>users, workspaces,<br/>indexing-job metadata)]
    A --> Q[Queue indexing job in Redis]
    Q --> W[Celery worker]
    W --> B[Extract text]
    B --> C[Chunk text]
    C --> D[Generate embeddings<br/>OpenAI API]
    D --> E[(ChromaDB<br/>vectors, chunk text<br/>and metadata)]

    U[User question] --> QE[Embed query<br/>OpenAI API]
    QE --> S[Find similar chunks]
    E --> S
    S --> T[Top-ranked chunks]
    U --> L2[LLM with question<br/>and retrieved chunks]
    T --> L2
    L2 --> R[Answer + sources]
```

1. **Sign in**: the user logs in with email/password or Google. The API returns a token, which the frontend stores in session storage and sends as a bearer token on protected requests. Redis counters rate-limit authentication attempts.
2. **Upload**: the user uploads files into a workspace. The API saves them to the local filesystem (`backend/data/uploads/`) and creates an indexing-job record in PostgreSQL. The file itself is not stored in the database.
3. **Queue**: the indexing job is queued through Redis.
4. **Index**: a Celery worker picks up the job, extracts the text, splits it into chunks, generates embeddings via the OpenAI API, stores the vectors in ChromaDB, and updates the job status.
5. **Track**: the frontend polls the job status until indexing finishes.
6. **Ask**: a question sent to a document or workspace retrieval endpoint is embedded, matched against ChromaDB, and passed with the top-ranked chunks to the OpenAI chat model. The response includes the answer and its sources.

> LLMs can still produce inaccurate or unsupported statements even when given retrieved context. Use the cited sources to verify important answers.

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Angular, TypeScript |
| Backend | Python, FastAPI, SQLAlchemy, Pydantic |
| Authentication | JWT, password hashing, Google OAuth sign-in |
| Background jobs | Celery, Redis (broker and rate-limit counters) |
| Vector store | ChromaDB (persistent) |
| Relational DB | PostgreSQL |
| AI / LLM | OpenAI API (embeddings + chat completion) |
| Observability | Prometheus, Grafana, Flower, Sentry (optional) |
| Tooling | Docker Compose, GitHub Actions, Semgrep |

## Project Structure

```text
backend/
├── rag_backend/
│   ├── app.py                 # FastAPI setup, middleware, health checks
│   ├── auth/                  # JWT and password security
│   ├── core/                  # database, metrics, observability
│   ├── models/                # SQLAlchemy entities
│   ├── routers/               # auth, workspaces, documents endpoints
│   ├── schemas/               # Pydantic request/response schemas
│   ├── services/              # authorization and shared application logic
│   ├── rag/                   # ingestion, retrieval, Chroma locking
│   └── tasks.py               # Celery document-indexing tasks
├── data/                      # Local uploads, assets, and vector stores (ignored by Git)
├── docker-compose.yml         # PostgreSQL, Redis, Prometheus, Grafana, Flower
└── requirements.txt

frontend/src/app/
├── core/                      # API service and auth guard
├── features/                  # login, workspaces, uploads, retrieval UI
└── shared/                    # reusable UI components
```

## Getting Started

The commands below are for Windows PowerShell. On macOS/Linux, activate the virtual environment with `source .venv/bin/activate` and drop `--pool=solo` from the Celery command.

### Prerequisites

- Python 3.12+
- Node.js and npm
- Docker Desktop with Docker Compose
- An [OpenAI API key](https://platform.openai.com/api-keys)
- A Google OAuth Web client ID (only if using Google sign-in)

### 1. Clone the repository

```powershell
git clone https://github.com/Sahil-28/<your-repo-name>.git
Set-Location <your-repo-name>
```

### 2. Configure backend settings

Create `backend/.env` locally. This file is ignored by Git:

```env
OPENAI_API_KEY=your-openai-api-key
GOOGLE_CLIENT_ID=your-google-oauth-client-id.apps.googleusercontent.com
POSTGRES_PASSWORD=your-local-postgres-password
DATABASE_URL=postgresql+psycopg://rag_user:${POSTGRES_PASSWORD}@localhost:5432/rag_app
JWT_SECRET=your-generated-secret-of-at-least-32-bytes
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/1
SENTRY_DSN=
SENTRY_TRACES_SAMPLE_RATE=0.05
APP_ENV=development
LOG_LEVEL=INFO
INGESTION_STALE_MINUTES=20
GRAFANA_ADMIN_PASSWORD=your-local-grafana-password
```

`DATABASE_URL` is required, either from this file or from the deployment environment. The code contains no database username or password.

Generate a JWT secret with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

For Google sign-in, add `http://localhost:4200` as an authorized JavaScript origin on your OAuth client. The frontend client ID is set in `frontend/src/environments/environment.ts`.

### 3. Start the infrastructure

```powershell
Set-Location backend
docker compose up -d postgres redis
```

Optional monitoring tools are in the same Compose file. Run `docker compose up -d` to start them too:

| Tool | URL |
|---|---|
| Grafana | `http://localhost:3001` |
| Prometheus | `http://localhost:9090` |
| Flower (Celery) | `http://localhost:5555` |

### 4. Install and start the API

In a new terminal:

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn rag_backend.app:app --reload
```

The API runs at `http://localhost:8000`. Interactive docs are at `http://localhost:8000/docs`.

### 5. Start the Celery worker

In another terminal, with the backend environment activated:

```powershell
Set-Location backend
.\.venv\Scripts\Activate.ps1
celery -A rag_backend.celery_app:celery_app worker --loglevel=info --pool=solo
```

`--pool=solo` is recommended for local Windows development. The worker is required for uploaded documents to be indexed.

### 6. Start the Angular frontend

In another terminal:

```powershell
Set-Location frontend
npm ci
npm start
```

Open `http://localhost:4200`. The frontend currently calls the API at `http://localhost:8000/api`.

## API Overview

All routes are prefixed with `/api`. Protected routes require a bearer token in the `Authorization` header. The full, up-to-date schema is in the interactive docs at `http://localhost:8000/docs`.

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/auth/register` | Create an account |
| `POST` | `/api/auth/login` | Sign in with email/password |
| `POST` | `/api/auth/google` | Validate a Google sign-in credential |
| `GET`, `POST`, `DELETE` | `/api/workspaces` | List or create workspaces; delete uses `/api/workspaces/{id}` |
| `POST` | `/api/documents/upload` | Upload documents to a workspace |
| `GET` | `/api/documents/indexing/{job_id}` | Check indexing status |
| `GET` | `/api/documents/indexing/{job_id}/details` | Fetch extracted ingestion details |
| `GET` | `/api/workspaces/{workspace_id}/documents` | List a workspace's documents |
| `POST` | `/api/documents/{stored_name}/retrieval` | Ask a question about one document |
| `POST` | `/api/workspaces/{workspace_id}/retrieval` | Ask a question across a workspace |

## Where Data Is Stored

| Data | Location | Details |
|---|---|---|
| Uploaded files | Local filesystem: `backend/data/uploads/` | Not stored in PostgreSQL |
| Users, workspaces, indexing jobs | PostgreSQL | Job records hold the stored filename, workspace, status, and processing details |
| Chunks and embeddings | ChromaDB: `backend/data/chroma/active_per_document/` | Vectors, chunk text, and metadata for each document |
| Task queue and rate-limit counters | Redis | Pending indexing jobs and authentication rate limits |

Everything under `backend/data/` is local and not versioned. Back it up separately if you need to keep it.

## Design Notes

- **Asynchronous indexing**: the upload endpoint returns quickly after saving the file and creating a job record. Extraction, chunking, and embedding run in a Celery worker, so large documents do not block the API.
- **Chunking**: documents are split into chunks so retrieval returns focused passages instead of whole files.
- **Metadata and sources**: each chunk is stored with its source document metadata, so answers can be traced back to where they came from.
- **Ownership and access control**: documents and workspaces belong to users, and authorization checks sit in a shared services layer used by the routers.
- **Separation of concerns**: raw files live on the local filesystem, PostgreSQL tracks users, workspaces, and indexing job status, Redis queues work and counts requests, and ChromaDB handles vector storage and similarity search.
- **Per-document indexes**: vectors are stored per document in Chroma (`active_per_document/`), so each upload is indexed separately.

## Data and Secrets

- Do not commit `.env`, API keys, production credentials, uploaded documents, Chroma stores, or virtual environments.
- The root and backend `.gitignore` files exclude `.env` and local data. Check `git status` before committing.
- Use fresh, restricted credentials in production. The Docker Compose passwords are development defaults.

## Troubleshooting

- **Uploads remain queued:** make sure both Redis and the Celery worker are running.
- **API cannot connect to PostgreSQL or Redis:** run `docker compose ps` from `backend/` and check `DATABASE_URL` and `CELERY_BROKER_URL` in `backend/.env`.
- **Embedding or answer requests fail:** verify `OPENAI_API_KEY` and check the API and worker logs.
- **Google sign-in fails:** check the OAuth client ID and the authorized JavaScript origin (`http://localhost:4200`).

## CI & Security

GitHub Actions runs automated checks on every push and pull request:

| Workflow | What it does |
|---|---|
| **CI** (`.github/workflows/ci.yml`) | Lints and tests the backend, then lints, tests, and builds the Angular frontend |
| **Semgrep** (`.github/workflows/semgrep.yml`) | Static application security testing (SAST): scans the code for security issues and insecure patterns |

Semgrep findings appear in the workflow run logs (and in the repository's **Security** tab if SARIF upload is enabled).

## Roadmap

- [ ] Streaming responses in the chat UI
- [ ] Containerize the full stack (backend, worker, frontend)
- [ ] Automated tests for the ingestion and retrieval pipelines
- [ ] Move file storage to object storage (e.g. S3) for deployment

## Author

**Sahil Bansal**
[GitHub](https://github.com/Sahil-28) · [LinkedIn](https://linkedin.com/in/sahil-bansal-722009a7)

## License

This project is licensed under the [MIT License](LICENSE).
