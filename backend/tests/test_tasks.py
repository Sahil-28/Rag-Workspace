from rag_backend import tasks


def test_indexing_task_runs_pipeline_and_marks_job_complete(monkeypatch):
    events = []
    chunks = [object(), object()]
    details = {"total_elements": 1, "chunks": []}

    monkeypatch.setattr(
        tasks,
        "_update_job",
        lambda job_id, **kwargs: events.append((job_id, kwargs)),
    )
    monkeypatch.setattr(
        tasks,
        "process_ingestion_files",
        lambda job_id, paths, workspace_id: (chunks, details),
    )
    monkeypatch.setattr(
        tasks,
        "create_vector_database",
        lambda received_chunks, persist_directory: events.append(
            ("vector_store", received_chunks, persist_directory)
        ),
    )

    tasks.index_uploaded_documents.run("job-abc", ["doc.txt"], 4)

    assert events[0][0] == "job-abc"
    assert events[0][1]["status"] == "processing"
    vector_event = next(event for event in events if event[0] == "vector_store")
    assert vector_event[1] is chunks
    assert events[-1][0] == "job-abc"
    assert events[-1][1]["status"] == "completed"
    assert events[-1][1]["details"] == details
    assert events[-1][1]["progress"] == 100


def test_indexing_task_marks_job_failed_and_reraises(monkeypatch):
    events = []
    monkeypatch.setattr(
        tasks,
        "_update_job",
        lambda job_id, **kwargs: events.append((job_id, kwargs)),
    )
    monkeypatch.setattr(
        tasks,
        "process_ingestion_files",
        lambda *args: (_ for _ in ()).throw(ValueError("bad document")),
    )

    try:
        tasks.index_uploaded_documents.run("job-fail", ["bad.txt"], 4)
    except ValueError as exc:
        assert str(exc) == "bad document"
    else:
        raise AssertionError("The task should propagate its processing error")

    assert events[-1][0] == "job-fail"
    assert events[-1][1]["status"] == "failed"
    assert events[-1][1]["stage"] == "failed"
    assert "bad document" in events[-1][1]["error"]
