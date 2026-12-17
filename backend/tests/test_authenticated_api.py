from datetime import datetime, timezone
from types import SimpleNamespace

from rag_backend.models.entities import Workspace
from rag_backend.routers import documents as document_routes
from rag_backend.routers import workspaces as workspace_routes


class FakeSession:
    def __init__(self, *, workspace=None, workspaces=None):
        self.workspace = workspace
        self.workspaces = workspaces or []
        self.added = []
        self.commits = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def scalar(self, statement):
        return self.workspace

    def scalars(self, statement):
        return SimpleNamespace(all=lambda: self.workspaces)

    def add(self, value):
        self.added.append(value)

    def commit(self):
        self.commits += 1


class FakeSessionFactory:
    def __init__(self, session):
        self.session = session

    def __call__(self):
        return self.session


def test_authenticated_workspace_list_uses_current_users_scope(authenticated_client, monkeypatch):
    client, user = authenticated_client
    workspace = Workspace(
        id=9,
        user_id=user.id,
        name="Research",
        description="Test workspace",
        created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )
    session = FakeSession(workspaces=[workspace])
    monkeypatch.setattr(workspace_routes, "SessionLocal", FakeSessionFactory(session))

    response = client.get("/api/workspaces")

    assert response.status_code == 200
    assert response.json() == [{
        "id": 9,
        "name": "Research",
        "description": "Test workspace",
        "createdAt": "2025-01-01T00:00:00+00:00",
    }]


def test_upload_saves_file_creates_job_and_queues_task(
    authenticated_client, monkeypatch, tmp_path
):
    client, user = authenticated_client
    workspace = Workspace(id=12, user_id=user.id, name="Uploads", description="")
    session = FakeSession(workspace=workspace)
    queued = []
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(document_routes, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(document_routes, "SessionLocal", FakeSessionFactory(session))
    monkeypatch.setattr(
        document_routes,
        "index_uploaded_documents",
        SimpleNamespace(delay=lambda *args: queued.append(args)),
    )

    response = client.post(
        "/api/documents/upload",
        data={"workspace_id": "12"},
        files=[("files", ("notes.txt", b"A useful test document.", "text/plain"))],
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["count"] == 1
    stored_name = payload["uploaded"][0]
    assert stored_name.endswith("_notes.txt")
    assert (upload_dir / stored_name).read_bytes() == b"A useful test document."
    assert len(session.added) == 1
    job = session.added[0]
    assert job.workspace_id == 12
    assert job.files == [stored_name]
    assert job.status == "queued"
    assert queued == [(payload["job_id"], [str(upload_dir / stored_name)], 12)]


def test_upload_rejects_unsupported_file_without_saving_or_queueing(
    authenticated_client, monkeypatch, tmp_path
):
    client, user = authenticated_client
    workspace = Workspace(id=12, user_id=user.id, name="Uploads", description="")
    session = FakeSession(workspace=workspace)
    queued = []
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(document_routes, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(document_routes, "SessionLocal", FakeSessionFactory(session))
    monkeypatch.setattr(
        document_routes,
        "index_uploaded_documents",
        SimpleNamespace(delay=lambda *args: queued.append(args)),
    )

    response = client.post(
        "/api/documents/upload",
        data={"workspace_id": "12"},
        files=[("files", ("script.exe", b"not allowed", "application/octet-stream"))],
    )

    assert response.status_code == 415
    assert queued == []
    assert session.added == []
    assert not upload_dir.exists()
