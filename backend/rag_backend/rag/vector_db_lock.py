"""Serialize access to the local Chroma store across the API and Celery processes."""
import os
from contextlib import contextmanager

from redis import Redis


@contextmanager
def chroma_lock():
    client = Redis.from_url(
        os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
        socket_connect_timeout=5,
        socket_timeout=5,
    )
    lock = client.lock("rag:chroma:persistent-store", timeout=3600, blocking_timeout=3600)
    try:
        if not lock.acquire():
            raise TimeoutError("Timed out waiting for exclusive access to the vector database")
        yield
    finally:
        if lock.owned():
            lock.release()
        client.close()
