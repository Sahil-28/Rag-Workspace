import json
import logging
import os
from datetime import datetime, timezone

import sentry_sdk
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.fastapi import FastApiIntegration
from celery.signals import setup_logging


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("job_id", "workspace_id", "stage", "progress", "task_id", "chunk_count", "duration_ms"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_json_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())


_sentry_initialized = False


@setup_logging.connect
def _configure_celery_logging(**kwargs):
    configure_json_logging()


def initialize_sentry() -> None:
    global _sentry_initialized
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn or _sentry_initialized:
        return
    sentry_sdk.init(
        dsn=dsn,
        integrations=[FastApiIntegration(), CeleryIntegration()],
        traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.05")),
        send_default_pii=False,
        environment=os.getenv("APP_ENV", "development"),
    )
    _sentry_initialized = True
