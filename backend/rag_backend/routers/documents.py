from pathlib import Path
import logging
import os
import time
from uuid import uuid4

import fitz
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from rag_backend.auth.security import create_access_token, hash_password, verify_password
from rag_backend.core.database import SessionLocal
from rag_backend.core.metrics import RETRIEVAL_DURATION, RETRIEVAL_REQUESTS
from rag_backend.models.entities import IndexingJob, User, Workspace
from rag_backend.tasks import index_uploaded_documents
from rag_backend.rag.ingestion_pipeline import SUPPORTED_EXTENSIONS, delete_document_vectors
from rag_backend.rag.retrieval_pipeline import answer_document_question
from rag_backend.schemas.api import AuthResponse, Credentials, DocumentRetrievalInput, GoogleCredential, WorkspaceInput
from rag_backend.services.access import attach_document_images, require_owned_document, require_owned_job
from rag_backend.services.auth import enforce_rate_limit, get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)
PROJECT_DIR = Path(__file__).resolve().parents[2]
UPLOAD_DIR = PROJECT_DIR / "data" / "uploads"
MAX_FILE_SIZE = 10 * 1024 * 1024
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")

@router.post("/api/documents/{stored_name}/retrieval")
def query_document_retrieval(
    stored_name: str,
    payload: DocumentRetrievalInput,
    user: User = Depends(get_current_user),
):
    if Path(stored_name).name != stored_name:
        raise HTTPException(400, "Invalid document name")
    require_owned_document(stored_name, user)
    if not (UPLOAD_DIR / stored_name).is_file():
        raise HTTPException(404, "Document not found")
    question = payload.question.strip()
    if not question:
        raise HTTPException(400, "Question cannot be empty")
    if len(question) > 4000:
        raise HTTPException(413, "Question is too long")
    started = time.perf_counter()
    try:
        response = answer_document_question(
            stored_name,
            question,
            [message.model_dump() for message in payload.history],
        )
        attach_document_images(response["sources"])
        RETRIEVAL_REQUESTS.labels(scope="document", outcome="success").inc()
        return response
    except Exception as exc:
        RETRIEVAL_REQUESTS.labels(scope="document", outcome="error").inc()
        logger.exception("Document retrieval failed for %s", stored_name)
        raise HTTPException(500, "Could not generate an answer for this document") from exc
    finally:
        RETRIEVAL_DURATION.labels(scope="document").observe(time.perf_counter() - started)

@router.get("/api/documents/indexing/{job_id}/details")
def get_indexing_details(job_id: str, user: User = Depends(get_current_user)):
    job = require_owned_job(job_id, user)
    if job.status != "completed" or job.details is None:
        raise HTTPException(409, "Ingestion details are not available until processing completes")
    return job.details

@router.post("/api/documents/upload")
def upload_documents(
    workspace_id: int = Form(...),
    files: list[UploadFile] = File(...),
    user: User = Depends(get_current_user),
):
    if not files:
        raise HTTPException(400, "Select at least one file")
    with SessionLocal() as session:
        workspace = session.scalar(select(Workspace).where(
            Workspace.id == workspace_id, Workspace.user_id == user.id
        ))
        if workspace is None:
            raise HTTPException(404, "Workspace not found")

    saved = []
    try:
        for upload in files:
            original_name = Path(upload.filename or "").name
            suffix = Path(original_name).suffix.lower()
            if suffix not in SUPPORTED_EXTENSIONS:
                raise HTTPException(415, f"Unsupported file type: {suffix or 'unknown'}")

            contents = upload.file.read(MAX_FILE_SIZE + 1)
            if len(contents) > MAX_FILE_SIZE:
                raise HTTPException(413, f"{original_name} exceeds the 10 MB limit")
            if not contents.strip():
                raise HTTPException(400, f"{original_name} is empty")

            destination = UPLOAD_DIR / f"{uuid4().hex}_{original_name}"
            destination.write_bytes(contents)
            saved.append(destination)

        job_id = uuid4().hex
        with SessionLocal() as session:
            session.add(IndexingJob(
                id=job_id,
                workspace_id=workspace_id,
                files=[path.name for path in saved],
                status="queued",
            ))
            session.commit()
        try:
            index_uploaded_documents.delay(job_id, [str(path) for path in saved], workspace_id)
            logger.info("Ingestion job queued", extra={
                "job_id": job_id, "workspace_id": workspace_id, "stage": "queued", "progress": 0
            })
        except Exception as exc:
            logger.exception("Could not enqueue indexing job %s", job_id)
            with SessionLocal() as session:
                job = session.get(IndexingJob, job_id)
                if job is not None:
                    job.status = "failed"
                    job.error = "Could not queue indexing task. Check that Redis is running."
                    session.commit()
            raise HTTPException(503, "Indexing queue is unavailable. Please try again.") from exc
        return {
            "uploaded": [path.name for path in saved],
            "count": len(saved),
            "job_id": job_id,
        }
    except HTTPException:
        for path in saved:
            path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        for path in saved:
            path.unlink(missing_ok=True)
        raise HTTPException(500, f"Upload or indexing failed: {exc}") from exc
    finally:
        for upload in files:
            upload.file.close()

@router.get("/api/documents/file/{stored_name}")
def get_document_file(stored_name: str, user: User = Depends(get_current_user)):
    if Path(stored_name).name != stored_name:
        raise HTTPException(400, "Invalid document name")
    require_owned_document(stored_name, user)
    file_path = UPLOAD_DIR / stored_name
    if not file_path.is_file() or file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise HTTPException(404, "Document not found")
    return FileResponse(
        file_path,
        filename=stored_name.split("_", 1)[-1],
        content_disposition_type="inline",
    )

@router.delete("/api/documents/{stored_name}", status_code=204)
def delete_document(stored_name: str, user: User = Depends(get_current_user)):
    if Path(stored_name).name != stored_name:
        raise HTTPException(400, "Invalid document name")
    require_owned_document(stored_name, user)
    file_path = UPLOAD_DIR / stored_name
    if not file_path.is_file() or file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise HTTPException(404, "Document not found")
    try:
        delete_document_vectors(stored_name)
        file_path.unlink()
    except Exception as exc:
        logger.exception("Could not delete document %s", stored_name)
        raise HTTPException(500, "Could not delete document and its indexed chunks") from exc
    return Response(status_code=204)

@router.get("/api/documents/{stored_name}/pages/{page_number}")
def get_document_page_image(stored_name: str, page_number: int, user: User = Depends(get_current_user)):
    if Path(stored_name).name != stored_name:
        raise HTTPException(400, "Invalid document name")
    require_owned_document(stored_name, user)
    file_path = UPLOAD_DIR / stored_name
    if not file_path.is_file() or file_path.suffix.lower() != ".pdf":
        raise HTTPException(404, "PDF document not found")
    try:
        with fitz.open(file_path) as pdf:
            if page_number < 1 or page_number > len(pdf):
                raise HTTPException(404, "PDF page not found")
            page = pdf[page_number - 1]
            image_bytes = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False).tobytes("png")
        return Response(content=image_bytes, media_type="image/png")
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Could not render page %s from %s", page_number, stored_name)
        raise HTTPException(500, "Could not render the PDF page") from exc

@router.get("/api/documents/indexing/{job_id}")
def get_indexing_status(job_id: str, user: User = Depends(get_current_user)):
    job = require_owned_job(job_id, user)
    response = {"status": job.status, "stage": job.stage, "progress": job.progress}
    if job.error:
        response["error"] = job.error
    return response

@router.post("/api/workspaces/{workspace_id}/retrieval")
def query_workspace_retrieval(
    workspace_id: int,
    payload: DocumentRetrievalInput,
    user: User = Depends(get_current_user),
):
    with SessionLocal() as session:
        workspace = session.scalar(select(Workspace).where(
            Workspace.id == workspace_id, Workspace.user_id == user.id
        ))
        if workspace is None:
            raise HTTPException(404, "Workspace not found")
        workspace_jobs = session.scalars(select(IndexingJob).where(
            IndexingJob.workspace_id == workspace_id,
            IndexingJob.status == "completed",
        )).all()
        workspace_sources = sorted({name for job in workspace_jobs for name in (job.files or [])})
    question = payload.question.strip()
    if not question:
        raise HTTPException(400, "Question cannot be empty")
    if len(question) > 4000:
        raise HTTPException(413, "Question is too long")
    started = time.perf_counter()
    try:
        response = answer_document_question(
            None,
            question,
            [message.model_dump() for message in payload.history],
            workspace_id=workspace_id,
            workspace_sources=workspace_sources,
        )
        attach_document_images(response["sources"])
        RETRIEVAL_REQUESTS.labels(scope="workspace", outcome="success").inc()
        return response
    except Exception as exc:
        RETRIEVAL_REQUESTS.labels(scope="workspace", outcome="error").inc()
        logger.exception("Workspace retrieval failed for %s", workspace_id)
        raise HTTPException(500, "Could not generate an answer for this workspace") from exc
    finally:
        RETRIEVAL_DURATION.labels(scope="workspace").observe(time.perf_counter() - started)

@router.get("/api/workspaces/{workspace_id}/documents")
def list_documents(workspace_id: int, user: User = Depends(get_current_user)):
    with SessionLocal() as session:
        workspace = session.scalar(select(Workspace).where(
            Workspace.id == workspace_id, Workspace.user_id == user.id
        ))
        if workspace is None:
            raise HTTPException(404, "Workspace not found")
        jobs = session.scalars(select(IndexingJob).where(
            IndexingJob.workspace_id == workspace_id
        )).all()
        stored_names = {name for job in jobs for name in (job.files or [])}
    files = sorted(
        (path for path in UPLOAD_DIR.iterdir()
         if path.is_file() and path.name in stored_names
         and path.suffix.lower() in SUPPORTED_EXTENSIONS),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return {
        "documents": [
            {"stored_name": path.name, "name": path.name.split("_", 1)[-1],
             "size": path.stat().st_size, "uploaded_at": path.stat().st_mtime}
            for path in files
        ]
    }

@router.get("/api/documents/indexing/{job_id}/images/{image_name}")
def get_ingestion_image(job_id: str, image_name: str, user: User = Depends(get_current_user)):
    if Path(image_name).name != image_name:
        raise HTTPException(400, "Invalid image name")
    require_owned_job(job_id, user)
    image_path = PROJECT_DIR / "data" / "ingestion_assets" / job_id / image_name
    if not image_path.is_file():
        raise HTTPException(404, "Ingestion image not found")
    return FileResponse(image_path)
