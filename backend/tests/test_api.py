from fastapi.testclient import TestClient

from rag_backend.app import app

client = TestClient(app)


def test_liveness_endpoint():
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_workspace_endpoint_requires_authentication():
    response = client.get("/api/workspaces")

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"


def test_expected_api_routes_are_registered():
    paths = app.openapi()["paths"]

    assert "/api/auth/login" in paths
    assert "/api/documents/upload" in paths
    assert "/api/workspaces/{workspace_id}/retrieval" in paths
