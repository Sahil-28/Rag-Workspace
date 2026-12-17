# RAG Workspace

![CI](https://github.com/Sahil-28/<your-repo-name>/actions/workflows/ci.yml/badge.svg)
![Semgrep](https://github.com/Sahil-28/<your-repo-name>/actions/workflows/semgrep.yml/badge.svg)
![License](https://img.shields.io/badge/license-MIT-green)
![Angular](https://img.shields.io/badge/Angular-DD0031?logo=angular&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Celery](https://img.shields.io/badge/Celery-37814A?logo=celery&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-DC382D?logo=redis&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

A full-stack document question-answering application. Users can sign in, organize documents into workspaces, upload PDF/text files, and ask questions grounded in the uploaded content. Document indexing runs asynchronously; answers include source references.

<!-- Add a screenshot or GIF of the app here, e.g.:
![Demo](docs/demo.gif)
-->

## Features

- Email/password registration and login, plus Google sign-in
- User-owned workspaces and documents
- PDF, Markdown, and text uploads
- Asynchronous extraction, chunking, embedding, and indexing with Celery
- Similarity retrieval and LLM-generated answers with sources
- PostgreSQL for users, workspaces, and indexing-job status
- Redis for Celery task queues and authentication rate limits
- Persistent Chroma vector storage
- Prometheus/Grafana metrics and optional Sentry reporting

## Architecture

```text
Angular frontend (localhost:4200)
        │ HTTP + bearer token
        ▼
FastAPI API (localhost:8000)
  ├── auth / workspace / document routers
  ├── PostgreSQL: users, workspaces, indexing jobs
  ├── Redis: rate-limit counters and Celery broker
  └── Celery worker
       └── extract → chunk → OpenAI embeddings → Chroma

Question → FastAPI → Chroma retrieval → OpenAI chat model → answer + sources
```

### Source layout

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

## Requirements

- Python 3.12+ (the current local backend environment uses Python 3.14.7)
- Node.js and npm
- Docker Desktop with Docker Compose
- An OpenAI API key
- A Google OAuth Web client ID if using Google sign-in

## Local setup (Windows PowerShell)

### 1. Configure backend settings

Create `backend/.env` locally and store your configuration there. This file is ignored by Git:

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

`backend/rag_backend/core/database.py` requires `DATABASE_URL` from this file or the deployment environment; it contains no database username or password.

Generate a JWT secret in PowerShell with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Configure your Google OAuth client with `http://localhost:4200` as an authorized JavaScript origin. The frontend client ID is in `frontend/src/environments/environment.ts`.

### 2. Start infrastructure

```powershell
Set-Location backend
docker compose up -d postgres redis
```

Optional monitoring tools are included in the same Compose file. Start them with `docker compose up -d` if desired. Grafana is available at `http://localhost:3001`, Prometheus at `http://localhost:9090`, and Flower at `http://localhost:5555`.

### 3. Install and start the API

In a new terminal:

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn rag_backend.app:app --reload
```

The API runs at `http://localhost:8000`. Interactive API documentation is at `http://localhost:8000/docs`.

### 4. Start the Celery worker

In another terminal, with the backend environment activated:

```powershell
Set-Location backend
.\.venv\Scripts\Activate.ps1
celery -A rag_backend.celery_app:celery_app worker --loglevel=info --pool=solo
```

`--pool=solo` is recommended for local Windows development. The worker is required for uploaded documents to be indexed.

### 5. Start the Angular frontend

In another terminal:

```powershell
Set-Location frontend
npm ci
npm start
```

Open `http://localhost:4200`. The frontend API service currently targets `http://localhost:8000/api`.

## Typical request flow

1. Login submits credentials to `POST /api/auth/login`; the returned token is stored in browser session storage.
2. The frontend API service attaches the token as a bearer token to protected requests.
3. The user creates or opens a workspace and uploads documents to `POST /api/documents/upload`.
4. The API saves the files under `backend/data/uploads/`, records an indexing job in PostgreSQL, and queues the job through Redis.
5. The Celery worker extracts and chunks content, creates embeddings, stores vectors in `backend/data/chroma/active_per_document/`, and updates the job status.
6. The frontend polls the job status. Questions are sent to a document or workspace retrieval endpoint; the backend retrieves matching chunks and returns an answer with sources.

## Main API endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `POST` | `/api/auth/register` | Create an account |
| `POST` | `/api/auth/login` | Sign in with email/password |
| `POST` | `/api/auth/google` | Validate Google sign-in credential |
| `GET`, `POST`, `DELETE` | `/api/workspaces` | List/create workspaces; delete uses `/api/workspaces/{id}` |
| `POST` | `/api/documents/upload` | Upload documents to a workspace |
| `GET` | `/api/documents/indexing/{job_id}` | Check indexing status |
| `GET` | `/api/documents/indexing/{job_id}/details` | Fetch extracted ingestion details |
| `GET` | `/api/workspaces/{workspace_id}/documents` | List workspace documents |
| `POST` | `/api/documents/{stored_name}/retrieval` | Ask about one document |
| `POST` | `/api/workspaces/{workspace_id}/retrieval` | Ask across a workspace |

See `/docs` for the complete interactive API schema.

## Data and secrets

- Do not commit `.env`, API keys, production credentials, uploaded documents, Chroma stores, or local virtual environments.
- The root and backend `.gitignore` files exclude `.env` and local data. Check `git status` before committing.
- Keep real credentials in your local `backend/.env`; never commit that file.
- Local uploads, derived assets, and Chroma databases are stored under `backend/data/` and are not versioned. Back them up separately if needed.
- Use fresh, restricted credentials for production. The Docker Compose passwords are development defaults.

## Troubleshooting

- **Uploads remain queued:** ensure both Redis and the Celery worker are running.
- **API cannot connect to PostgreSQL/Redis:** run `docker compose ps` from `backend` and check `DATABASE_URL` / `CELERY_BROKER_URL` in `backend/.env`.
- **Embedding or answer requests fail:** verify `OPENAI_API_KEY` and check the API/worker logs.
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
