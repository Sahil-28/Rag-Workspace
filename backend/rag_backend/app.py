import logging
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent
load_dotenv(PROJECT_DIR / ".env")

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import make_asgi_app
from redis import Redis
from sqlalchemy import text

from rag_backend.core.database import Base, engine
from rag_backend.core.metrics import HTTP_REQUESTS, HTTP_REQUEST_DURATION
from rag_backend.core.observability import configure_json_logging, initialize_sentry
from rag_backend.routers.auth import router as auth_router
from rag_backend.routers.documents import router as documents_router
from rag_backend.routers.workspaces import router as workspaces_router

configure_json_logging()
initialize_sentry()
logger = logging.getLogger(__name__)

app = FastAPI(title="RAG Document Uploader")
app.include_router(auth_router)
app.include_router(workspaces_router)
app.include_router(documents_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=PROJECT_DIR / "static"), name="static")
app.mount("/metrics", make_asgi_app(), name="metrics")


@app.get("/")
def index():
    return FileResponse(PROJECT_DIR / "static" / "index.html")


@app.get("/health/live")
def health_live():
    return {"status": "ok"}


@app.get("/health/ready")
def health_ready():
    checks = {"postgres": False, "redis": False}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        checks["postgres"] = True
    except Exception:
        logger.exception("Postgres readiness check failed")

    try:
        redis_client = Redis.from_url(
            os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
            socket_connect_timeout=2,
        )
        checks["redis"] = bool(redis_client.ping())
        redis_client.close()
    except Exception:
        logger.exception("Redis readiness check failed")

    status_code = 200 if all(checks.values()) else 503
    return JSONResponse(
        {"status": "ready" if status_code == 200 else "not_ready", "checks": checks},
        status_code=status_code,
    )


@app.on_event("startup")
def initialize_database():
    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE indexing_jobs ADD COLUMN IF NOT EXISTS details JSON"))
        connection.execute(text("ALTER TABLE indexing_jobs ADD COLUMN IF NOT EXISTS stage VARCHAR(40) NOT NULL DEFAULT 'queued'"))
        connection.execute(text("ALTER TABLE indexing_jobs ADD COLUMN IF NOT EXISTS progress INTEGER NOT NULL DEFAULT 0"))
        connection.execute(text("ALTER TABLE indexing_jobs ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ"))
        connection.execute(text("ALTER TABLE indexing_jobs ADD COLUMN IF NOT EXISTS processing_duration_seconds DOUBLE PRECISION"))
        connection.execute(text("ALTER TABLE indexing_jobs ADD COLUMN IF NOT EXISTS files JSON"))
        connection.execute(text("ALTER TABLE indexing_jobs ADD COLUMN IF NOT EXISTS workspace_id INTEGER REFERENCES workspaces(id) ON DELETE CASCADE"))


def _metric_route(path: str) -> str:
    patterns = (
        (r"/api/documents/indexing/[^/]+/images/[^/]+", "/api/documents/indexing/{job_id}/images/{image_name}"),
        (r"/api/documents/indexing/[^/]+/details", "/api/documents/indexing/{job_id}/details"),
        (r"/api/documents/indexing/[^/]+", "/api/documents/indexing/{job_id}"),
        (r"/api/documents/file/[^/]+", "/api/documents/file/{stored_name}"),
        (r"/api/documents/[^/]+/pages/[0-9]+", "/api/documents/{stored_name}/pages/{page_number}"),
        (r"/api/documents/[^/]+/retrieval", "/api/documents/{stored_name}/retrieval"),
        (r"/api/documents/[^/]+", "/api/documents/{stored_name}"),
        (r"/api/workspaces/[0-9]+/documents", "/api/workspaces/{workspace_id}/documents"),
        (r"/api/workspaces/[0-9]+/retrieval", "/api/workspaces/{workspace_id}/retrieval"),
        (r"/api/workspaces/[0-9]+", "/api/workspaces/{workspace_id}"),
    )
    for pattern, template in patterns:
        if re.fullmatch(pattern, path):
            return template
    return path


@app.middleware("http")
async def add_coop(request: Request, call_next):
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
        return response
    finally:
        if not request.url.path.startswith("/metrics"):
            route_path = _metric_route(request.url.path)
            HTTP_REQUESTS.labels(request.method, route_path, str(status_code)).inc()
            HTTP_REQUEST_DURATION.labels(request.method, route_path).observe(time.perf_counter() - started)
