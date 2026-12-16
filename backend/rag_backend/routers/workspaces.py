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

@router.get("/api/workspaces")
def list_workspaces(user: User = Depends(get_current_user)):
    with SessionLocal() as session:
        items = session.scalars(
            select(Workspace).where(Workspace.user_id == user.id).order_by(Workspace.created_at.desc())
        ).all()
        return [{"id": item.id, "name": item.name, "description": item.description,
                 "createdAt": item.created_at.isoformat()} for item in items]

@router.post("/api/workspaces", status_code=201)
def create_workspace(payload: WorkspaceInput, user: User = Depends(get_current_user)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(400, "Workspace name is required")
    if len(name) > 120:
        raise HTTPException(400, "Workspace name must be 120 characters or fewer")
    with SessionLocal() as session:
        workspace = Workspace(user_id=user.id, name=name, description=payload.description.strip())
        session.add(workspace)
        session.commit()
        session.refresh(workspace)
        return {"id": workspace.id, "name": workspace.name, "description": workspace.description,
                "createdAt": workspace.created_at.isoformat()}

@router.delete("/api/workspaces/{workspace_id}", status_code=204)
def delete_workspace(workspace_id: int, user: User = Depends(get_current_user)):
    with SessionLocal() as session:
        workspace = session.scalar(select(Workspace).where(
            Workspace.id == workspace_id, Workspace.user_id == user.id
        ))
        if workspace is None:
            raise HTTPException(404, "Workspace not found")
        session.delete(workspace)
        session.commit()
