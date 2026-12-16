import logging
import os
import time
from datetime import datetime, timedelta, timezone

import sentry_sdk
from rag_backend.celery_app import celery_app
from rag_backend.core.database import SessionLocal
from rag_backend.models.entities import IndexingJob
from rag_backend.rag.ingestion_pipeline import (
    DEFAULT_DB_DIR,
    create_vector_database,
    process_ingestion_files,
)

logger = logging.getLogger(__name__)


def _update_job(job_id: str, *, status=None, stage=None, progress=None, error=None, details=None, started_at=None, processing_duration_seconds=None):
    with SessionLocal() as session:
        job = session.get(IndexingJob, job_id)
        if job is None:
            return
        if status is not None:
            job.status = status
        if stage is not None:
            job.stage = stage
        if progress is not None:
            job.progress = progress
        if error is not None:
            job.error = error
        if details is not None:
            job.details = details
        if started_at is not None:
            job.started_at = started_at
        if processing_duration_seconds is not None:
            job.processing_duration_seconds = processing_duration_seconds
        session.commit()


@celery_app.task(name="tasks.index_uploaded_documents")
def index_uploaded_documents(job_id: str, file_paths: list[str], workspace_id: int) -> None:
    """Extract, chunk, and index uploaded files in a Celery worker."""
    started_at = time.perf_counter()
    _update_job(
        job_id,
        status="processing",
        stage="extracting",
        progress=5,
        error="",
        started_at=datetime.now(timezone.utc),
        processing_duration_seconds=None,
    )
    logger.info("Ingestion started", extra={"job_id": job_id, "workspace_id": workspace_id, "stage": "extracting", "progress": 5})
    try:
        chunks, details = process_ingestion_files(job_id, file_paths, workspace_id)
        _update_job(job_id, stage="embedding_and_indexing", progress=60)
        logger.info("Document extraction complete", extra={
            "job_id": job_id,
            "workspace_id": workspace_id,
            "stage": "embedding_and_indexing",
            "progress": 60,
            "chunk_count": len(chunks),
        })
        if chunks:
            create_vector_database(chunks, persist_directory=DEFAULT_DB_DIR)
        elapsed = time.perf_counter() - started_at
        _update_job(
            job_id,
            status="completed",
            stage="completed",
            progress=100,
            details=details,
            processing_duration_seconds=elapsed,
        )
        logger.info("Ingestion completed", extra={"job_id": job_id, "workspace_id": workspace_id, "stage": "completed", "progress": 100, "duration_ms": round(elapsed * 1000)})
    except Exception as exc:
        error = str(exc)[:4000]
        elapsed = time.perf_counter() - started_at
        _update_job(job_id, status="failed", stage="failed", error=error, processing_duration_seconds=elapsed)
        logger.exception("Ingestion failed", extra={"job_id": job_id, "workspace_id": workspace_id, "stage": "failed", "duration_ms": round(elapsed * 1000)})
        raise


@celery_app.task(name="tasks.mark_stale_jobs")
def mark_stale_jobs() -> int:
    """Fail jobs left processing after their worker disappeared or crashed."""
    stale_minutes = int(os.getenv("INGESTION_STALE_MINUTES", "20"))
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=stale_minutes)
    with SessionLocal() as session:
        stale_jobs = session.query(IndexingJob).filter(
            IndexingJob.status == "processing",
            IndexingJob.updated_at < cutoff,
        ).all()
        for job in stale_jobs:
            job.status = "failed"
            job.stage = "stale"
            job.error = f"Ingestion stopped updating for more than {stale_minutes} minutes. Check the Celery worker logs and retry the upload."
            if job.started_at is not None:
                job.processing_duration_seconds = max(0, (datetime.now(timezone.utc) - job.started_at).total_seconds())
        if stale_jobs:
            session.commit()
            for job in stale_jobs:
                logger.error("Marked ingestion job stale", extra={
                    "job_id": job.id,
                    "workspace_id": job.workspace_id,
                    "stage": "stale",
                })
                sentry_sdk.capture_message(
                    f"Ingestion job {job.id} was stale for over {stale_minutes} minutes",
                    level="error",
                )
        return len(stale_jobs)
