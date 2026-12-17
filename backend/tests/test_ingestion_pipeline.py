import re

import fitz
import pytest
from langchain_core.documents import Document

from rag_backend.rag import ingestion_pipeline as ingestion


def test_split_documents_respects_size_overlap_and_metadata():
    document = Document(page_content="0123456789" * 4, metadata={"source": "sample.txt"})

    chunks = ingestion.split_documents([document], chunk_size=10, chunk_overlap=2)

    assert len(chunks) > 1
    assert all(len(chunk.page_content) <= 10 for chunk in chunks)
    assert all(chunk.metadata["source"] == "sample.txt" for chunk in chunks)
    assert chunks[0].page_content[-2:] == chunks[1].page_content[:2]


@pytest.mark.parametrize(
    ("chunk_size", "chunk_overlap"),
    [(0, 0), (10, -1), (10, 10), (10, 11)],
)
def test_split_documents_rejects_invalid_parameters(chunk_size, chunk_overlap):
    with pytest.raises(ValueError, match="chunk_size must be positive"):
        ingestion.split_documents(
            [Document(page_content="Some content")],
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )


def test_split_documents_rejects_empty_result():
    with pytest.raises(ValueError, match="No chunks were created"):
        ingestion.split_documents([Document(page_content="")])


def test_text_elements_classifies_formulas_and_ignores_blank_blocks():
    elements = ingestion._text_elements("A paragraph.\n\nE = mc²\n\n   ", "notes.txt", None)

    assert [element["type"] for element in elements] == ["narrative_text", "formula"]
    assert all(element["source"] == "notes.txt" for element in elements)


def test_collection_name_is_stable_and_chroma_safe():
    first = ingestion.collection_name_for_source("document.pdf")
    second = ingestion.collection_name_for_source("document.pdf")

    assert first == second
    assert re.fullmatch(r"doc_[a-f0-9]{32}", first)
    assert first != ingestion.collection_name_for_source("another.pdf")


def test_process_ingestion_files_indexes_text_and_returns_ui_details(tmp_path, monkeypatch):
    monkeypatch.setattr(ingestion, "DATA_DIR", tmp_path / "data")
    source = tmp_path / "notes.txt"
    source.write_text("First paragraph.\n\nSecond paragraph.", encoding="utf-8")

    chunks, details = ingestion.process_ingestion_files("job-123", [source], 7)

    assert chunks
    assert all(chunk.metadata["workspace_id"] == 7 for chunk in chunks)
    assert all(chunk.metadata["source"] == "notes.txt" for chunk in chunks)
    assert details["counts"] == {"narrative_text": 2}
    assert details["total_elements"] == 2
    assert len(details["chunks"]) == len(chunks)
    assert (tmp_path / "data" / "ingestion_assets" / "job-123").is_dir()


def test_process_ingestion_files_extracts_pdf_text(tmp_path, monkeypatch):
    monkeypatch.setattr(ingestion, "DATA_DIR", tmp_path / "data")
    source = tmp_path / "report.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "Quarterly report text")
        pdf.save(source)

    chunks, details = ingestion.process_ingestion_files("job-pdf", [source], 3)

    assert chunks
    assert "Quarterly report text" in chunks[0].page_content
    assert chunks[0].metadata["page"] == 1
    assert details["elements"][0]["page"] == 1


def test_process_ingestion_files_rejects_empty_text_file(tmp_path, monkeypatch):
    monkeypatch.setattr(ingestion, "DATA_DIR", tmp_path / "data")
    source = tmp_path / "empty.txt"
    source.write_text("  \n", encoding="utf-8")

    with pytest.raises(ValueError, match="No extractable text or images"):
        ingestion.process_ingestion_files("job-empty", [source], 1)
