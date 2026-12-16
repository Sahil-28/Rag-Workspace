import os
from pathlib import Path
from datetime import timedelta

from dotenv import load_dotenv
from celery import Celery

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from rag_backend.core.observability import configure_json_logging, initialize_sentry

configure_json_logging()
initialize_sentry()

celery_app = Celery(
    "rag_ingestion",
    broker=os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
    backend=os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/1"),
    include=["rag_backend.tasks"],
)
celery_app.conf.update(
    task_track_started=True,
    result_expires=3600,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "mark-stale-ingestion-jobs": {
            "task": "tasks.mark_stale_jobs",
            "schedule": timedelta(seconds=60),
        },
    },
)
