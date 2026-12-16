# RAG Document Q&A

A full-stack Retrieval-Augmented Generation (RAG) application that lets you upload your own documents and ask questions about them in natural language. It is designed to answer using retrieved content from your documents rather than the model's general knowledge.

![Status](https://img.shields.io/badge/status-in%20development-yellow)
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

- **Local document upload**: pick files directly from your computer through the app and track indexing status
- **Background indexing**: uploads are queued in Redis and processed by a Celery worker, so the API stays responsive
- **Ingestion pipeline**: text extraction, chunking, embedding generation, and vector storage with chunk text and metadata
- **Semantic search**: user questions are embedded and matched against stored chunks by similarity
- **Answers with sources**: relevant chunks are passed to the LLM along with the question and conversation history, and answers come back with their sources
- **Users and workspaces**: documents and indexing jobs are organized by user and workspace
- **Authentication**: protected API routes require a bearer token
- **Conversational UI**: Angular frontend for uploading documents and chatting with them
- **REST API**: FastAPI backend with endpoints for upload, indexing status, and retrieval

## How It Works

```mermaid
flowchart LR
    A[Upload file] --> FS[(Local filesystem<br/>backend/data/uploads/)]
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
    U --> L[LLM with question,<br/>history and retrieved chunks]
    T --> L
    L --> R[Answer + sources]
```

1. **Upload**: the API saves the uploaded file to the local filesystem (`backend/data/uploads/`) and creates an indexing-job record in PostgreSQL. The file itself is not stored in the database.
2. **Queue**: the indexing job is queued through Redis.
3. **Index**: a Celery worker picks up the job in the background, extracts the text, splits it into chunks, generates embeddings via the OpenAI API, and stores the vectors, chunk text, and metadata in ChromaDB.
4. **Retrieve**: the user's question is embedded with the same model, and ChromaDB returns the most semantically similar chunks.
5. **Generate**: the LLM receives the question, the relevant chunks, and the conversation history, and produces an answer based on the retrieved content, with sources.

> LLMs can still produce inaccurate or unsupported statements even when given retrieved context. Use the cited sources to verify important answers.

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Angular, TypeScript |
| Backend | Python, FastAPI |
| Background jobs | Celery, Redis (queue/broker) |
| Vector store | ChromaDB |
| Relational DB | PostgreSQL (Docker) |
| AI / LLM | OpenAI API (embeddings + chat completion) |
| Tooling | Docker |

## Project Structure

```
.
├── backend/
│   ├── rag_backend/
│   │   ├── app.py             # FastAPI application
│   │   ├── celery_app.py      # Celery application
│   │   └── routers/
│   │       └── documents.py   # Document endpoints (sets UPLOAD_DIR)
│   ├── data/
│   │   ├── uploads/           # Uploaded files (local filesystem)
│   │   └── chroma/            # ChromaDB vector storage
│   ├── docker-compose.yml     # Docker services
│   └── .env.example           # Environment variable template
├── frontend/                  # Angular app (upload + chat UI)
└── README.md
```

> Some files and folders (`app.py`, `celery_app.py`, `frontend/`) are inferred from the commands below. Adjust the tree if your layout differs.

## Getting Started

### Prerequisites

- Python 3.10+
- Node.js 18+ and npm
- Angular CLI (`npm install -g @angular/cli`)
- Docker and Docker Compose
- An [OpenAI API key](https://platform.openai.com/api-keys)

### 1. Clone the repository

```bash
git clone https://github.com/Sahil-28/<your-repo-name>.git
cd <your-repo-name>
```

### 2. Configure environment variables

The environment template lives in `backend/`:

```bash
cd backend
cp .env.example .env
```

Key variables:

| Variable | Description |
|---|---|
| `OPENAI_API_KEY` | Your OpenAI API key |
| `DATABASE_URL` | PostgreSQL connection string |
| `CELERY_BROKER_URL` | Redis URL used by Celery as the message broker |
| `CELERY_RESULT_BACKEND` | Redis URL used by Celery to store task results |

See `backend/.env.example` for the full list. The embedding and chat model names are set in the RAG pipeline code, not through environment variables.

> Never commit your `.env` file. Make sure it is listed in `.gitignore`.

### 3. Start the Docker services

From the `backend/` folder:

```bash
docker compose up -d
```

### 4. Run the backend API

From the `backend/` folder:

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn rag_backend.app:app --reload
```

The API runs at `http://localhost:8000`. Interactive docs are available at `http://localhost:8000/docs`.

### 5. Run the Celery worker

In a second terminal (from `backend/`, with the virtual environment activated):

```bash
celery -A rag_backend.celery_app:celery_app worker --loglevel=info
```

On Windows, add the `solo` pool:

```bash
celery -A rag_backend.celery_app:celery_app worker --loglevel=info --pool=solo
```

The worker handles indexing in the background. Uploaded files stay queued until it is running.

### 6. Run the frontend

```bash
cd frontend
npm install
ng serve
```

The app runs at `http://localhost:4200`.

## API Overview

All routes are prefixed with `/api`. Protected routes require a bearer token in the `Authorization` header. The full, up-to-date list of routes is in the interactive docs at `http://localhost:8000/docs`.

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/documents/{stored_name}/retrieval` | Ask a question against a single document |
| `POST` | `/api/workspaces/{workspace_id}/retrieval` | Ask a question across a workspace |
| `GET` | `/api/documents/indexing/{job_id}` | Check the status of an indexing job |

**Example request**

```bash
curl -X POST http://localhost:8000/api/workspaces/<workspace_id>/retrieval \
  -H "Authorization: Bearer <your_access_token>" \
  -H "Content-Type: application/json" \
  -d '{"question": "What are the key points in these documents?"}'
```

> Check the request body schema in `/docs`, since the field names may differ from this example.

## Where Data Is Stored

| Data | Location | Details |
|---|---|---|
| Uploaded files | Local filesystem: `backend/data/uploads/` | Path set by `UPLOAD_DIR` in `backend/rag_backend/routers/documents.py` |
| Users, workspaces, indexing jobs | PostgreSQL | Job records hold the stored filename, workspace, status, and processing details |
| Chunks and embeddings | ChromaDB: `backend/data/chroma/active_per_document/` | Vectors, chunk text, and metadata for each document |
| Indexing queue | Redis | Pending indexing jobs picked up by the Celery worker |

Uploaded documents are **not** stored in PostgreSQL. The database only tracks users, workspaces, and metadata about each upload.

> `backend/data/` holds user-uploaded files and local vector data, so it should be listed in `.gitignore`.

## Design Notes

- **Asynchronous indexing**: the upload endpoint returns quickly after saving the file and creating a job record. Extraction, chunking, and embedding run in a Celery worker, so large documents do not block the API.
- **Chunking**: documents are split into chunks so retrieval returns focused passages instead of whole files.
- **Metadata and sources**: each chunk is stored with its source document metadata, so answers can be traced back to where they came from.
- **Conversation history**: the LLM receives the chat history along with the question and retrieved chunks, so follow-up questions work naturally.
- **Separation of concerns**: raw files live on the local filesystem, PostgreSQL tracks users, workspaces, and indexing job status, Redis queues work, and ChromaDB handles vector storage and similarity search.
- **Per-document indexes**: vectors are stored per document in Chroma (`active_per_document/`), so each upload is indexed separately.

## Roadmap

- [ ] Streaming responses in the chat UI
- [ ] Support more file types
- [ ] Containerize the full stack (backend, worker, frontend)
- [ ] Automated tests for the ingestion and retrieval pipelines
- [ ] Move file storage to object storage (e.g. S3) for deployment

## Author

**Sahil Bansal**
[GitHub](https://github.com/Sahil-28) · [LinkedIn](https://linkedin.com/in/sahil-bansal-722009a7)

## License

This project is licensed under the [MIT License](LICENSE).
