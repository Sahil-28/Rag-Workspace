import hashlib
import logging
import os
from uuid import uuid4

import jwt
from fastapi import Header, HTTPException, Request
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from redis import Redis
from sqlalchemy import select

from rag_backend.auth.security import JWT_ALGORITHM, JWT_SECRET, hash_password
from rag_backend.core.database import SessionLocal
from rag_backend.models.entities import User

logger = logging.getLogger(__name__)
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")

def get_current_user(authorization: str | None = Header(default=None)) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Authentication required")
    token = authorization[7:]
    user_id = None
    try:
        claims = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = int(claims["sub"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        if not GOOGLE_CLIENT_ID:
            raise HTTPException(401, "Invalid authentication token")
        try:
            claims = id_token.verify_oauth2_token(token, google_requests.Request(), GOOGLE_CLIENT_ID)
        except (ValueError, GoogleAuthError) as exc:
            raise HTTPException(401, "Invalid authentication token") from exc
        email = str(claims.get("email", "")).strip().lower()
        if not email:
            raise HTTPException(401, "Google account has no email address")
        with SessionLocal() as session:
            user = session.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(email=email, password_hash=hash_password(uuid4().hex))
                session.add(user)
                session.commit()
                session.refresh(user)
            return user

    with SessionLocal() as session:
        user = session.get(User, user_id)
        if user is None:
            raise HTTPException(401, "User account not found")
        return user

def enforce_rate_limit(
    request: Request,
    scope: str,
    *,
    limit: int,
    window_seconds: int,
    identity: str | None = None,
) -> None:
    """Apply Redis-backed IP and optional identity limits to authentication routes."""
    remote_ip = request.client.host if request.client else "unknown"
    identities = {"ip": remote_ip}
    if identity:
        identities["identity"] = identity.strip().lower()

    redis_client = None
    try:
        redis_client = Redis.from_url(
            os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        for dimension, value in identities.items():
            digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
            key = f"security:ratelimit:{scope}:{dimension}:{digest}"
            count = redis_client.incr(key)
            if count == 1:
                redis_client.expire(key, window_seconds)
            if count > limit:
                retry_after = max(redis_client.ttl(key), 1)
                raise HTTPException(
                    429,
                    "Too many authentication attempts. Try again later.",
                    headers={"Retry-After": str(retry_after)},
                )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Authentication rate limiter unavailable")
        raise HTTPException(503, "Authentication is temporarily unavailable") from exc
    finally:
        if redis_client is not None:
            redis_client.close()
