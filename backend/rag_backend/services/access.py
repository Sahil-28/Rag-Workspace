from fastapi import HTTPException
from sqlalchemy import select

from rag_backend.core.database import SessionLocal
from rag_backend.models.entities import IndexingJob, User, Workspace

def require_owned_job(job_id: str, user: User) -> IndexingJob:
    with SessionLocal() as session:
        job = session.scalar(
            select(IndexingJob)
            .join(Workspace, IndexingJob.workspace_id == Workspace.id)
            .where(IndexingJob.id == job_id, Workspace.user_id == user.id)
        )
        if job is None:
            raise HTTPException(404, "Indexing job not found")
        return job

def require_owned_document(stored_name: str, user: User) -> None:
    with SessionLocal() as session:
        jobs = session.scalars(
            select(IndexingJob)
            .join(Workspace, IndexingJob.workspace_id == Workspace.id)
            .where(Workspace.user_id == user.id)
        ).all()
        if not any(stored_name in (job.files or []) for job in jobs):
            raise HTTPException(404, "Document not found")

def attach_document_images(sources: list[dict]) -> None:
    images_by_page = {}
    with SessionLocal() as session:
        jobs = session.scalars(
            select(IndexingJob).where(IndexingJob.status == "completed")
        ).all()
        for job in jobs:
            for element in (job.details or {}).get("elements", []):
                if element.get("type") == "image":
                    key = (element.get("source"), element.get("page"))
                    images_by_page.setdefault(key, []).append(element.get("image_url"))

    for source in sources:
        if not source.get("images"):
            key = (source.get("source"), source.get("page"))
            source["images"] = images_by_page.get(key, [])
