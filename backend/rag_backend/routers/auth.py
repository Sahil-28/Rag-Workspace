from pathlib import Path
import logging
import os
import time
from uuid import uuid4

import fitz
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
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

@router.post("/api/auth/register", response_model=AuthResponse, status_code=201)
def register(payload: Credentials, request: Request):
    email = str(payload.email).strip().lower()
    enforce_rate_limit(request, "register", limit=5, window_seconds=3600, identity=email)
    if len(payload.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    with SessionLocal() as session:
        user = User(email=email, password_hash=hash_password(payload.password))
        session.add(user)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise HTTPException(409, "An account with this email already exists") from exc
        session.refresh(user)
        return {"access_token": create_access_token(user.id), "user": {"id": user.id, "email": user.email}}

@router.post("/api/auth/login", response_model=AuthResponse)
def login(payload: Credentials, request: Request):
    email = str(payload.email).strip().lower()
    enforce_rate_limit(request, "login", limit=10, window_seconds=300, identity=email)
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.email == email))
        if user is None or not verify_password(payload.password, user.password_hash):
            raise HTTPException(401, "Invalid email or password")
        return {"access_token": create_access_token(user.id), "user": {"id": user.id, "email": user.email}}

@router.post("/api/auth/google")
def authenticate_google(payload: GoogleCredential, request: Request):
    enforce_rate_limit(request, "google-login", limit=20, window_seconds=300)
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(500, "Google OAuth client ID is not configured on the backend")
    try:
        claims = id_token.verify_oauth2_token(
            payload.credential,
            google_requests.Request(),
            GOOGLE_CLIENT_ID,
        )
    except (ValueError, GoogleAuthError) as exc:
        raise HTTPException(401, "Invalid Google credential") from exc

    if not claims.get("email"):
        raise HTTPException(401, "Google credential does not contain an email address")

    return {
        "sub": claims["sub"],
        "email": claims["email"],
        "name": claims.get("name"),
    }
