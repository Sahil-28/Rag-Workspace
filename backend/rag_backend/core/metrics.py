import os

from prometheus_client import Counter, Histogram, REGISTRY
from prometheus_client.core import GaugeMetricFamily, HistogramMetricFamily

HTTP_REQUESTS = Counter(
    "rag_http_requests_total",
    "HTTP requests served by the RAG API",
    ("method", "route", "status"),
)
HTTP_REQUEST_DURATION = Histogram(
    "rag_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ("method", "route"),
)
RETRIEVAL_REQUESTS = Counter(
    "rag_retrieval_requests_total",
    "Document/workspace retrieval requests",
    ("scope", "outcome"),
)
RETRIEVAL_DURATION = Histogram(
    "rag_retrieval_duration_seconds",
    "Retrieval request duration in seconds",
    ("scope",),
)


class CeleryQueueCollector:
    def collect(self):
        metric = GaugeMetricFamily(
            "rag_celery_queue_length",
            "Number of tasks waiting in the default Celery queue (-1 means Redis is unavailable)",
        )
        try:
            from redis import Redis

            client = Redis.from_url(
                os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            metric.add_metric([], client.llen("celery"))
            client.close()
        except Exception:
            metric.add_metric([], -1)
        yield metric


class IngestionDatabaseCollector:
    def collect(self):
        from sqlalchemy import func, select

        from rag_backend.core.database import SessionLocal
        from rag_backend.models.entities import IndexingJob

        jobs_metric = GaugeMetricFamily(
            "rag_ingestion_jobs_by_status",
            "Current ingestion job count by status, collected from PostgreSQL",
            labels=["status"],
        )
        duration_metric = HistogramMetricFamily(
            "rag_ingestion_duration_seconds",
            "Ingestion processing duration, collected from PostgreSQL",
        )
        try:
            with SessionLocal() as session:
                counts = session.execute(
                    select(IndexingJob.status, func.count()).group_by(IndexingJob.status)
                ).all()
                for status, count in counts:
                    jobs_metric.add_metric([status], count)

                durations = session.scalars(
                    select(IndexingJob.processing_duration_seconds).where(
                        IndexingJob.processing_duration_seconds.is_not(None)
                    )
                ).all()
                bounds = [1, 5, 15, 30, 60, 180, 300, 1200]
                buckets = [
                    (str(bound), sum(value <= bound for value in durations))
                    for bound in bounds
                ]
                buckets.append(("+Inf", len(durations)))
                duration_metric.add_metric([], buckets, sum(durations))
        except Exception:
            jobs_metric.add_metric(["metrics_error"], 1)
            duration_metric.add_metric([], [("+Inf", 0)], 0)
        yield jobs_metric
        yield duration_metric


REGISTRY.register(CeleryQueueCollector())
REGISTRY.register(IngestionDatabaseCollector())
