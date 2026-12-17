import os

import pytest
from fastapi.testclient import TestClient

# Set deterministic test configuration before importing application modules.
os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough-123456"
os.environ["OPENAI_API_KEY"] = "test-openai-key-not-used"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["GOOGLE_CLIENT_ID"] = ""


@pytest.fixture
def authenticated_client():
    from rag_backend.app import app
    from rag_backend.models.entities import User
    from rag_backend.services.auth import get_current_user

    test_user = User(id=42, email="test@example.com", password_hash="unused-in-this-test")
    app.dependency_overrides[get_current_user] = lambda: test_user
    client = TestClient(app)
    try:
        yield client, test_user
    finally:
        app.dependency_overrides.pop(get_current_user, None)
