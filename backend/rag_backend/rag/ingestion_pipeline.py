"""Load, chunk, and index documents for the upload API."""

from pathlib import Path
import hashlib
import json
import re
import uuid

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_community.document_loaders import DirectoryLoader, TextLoader
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
import fitz
from rag_backend.rag.vector_db_lock import chroma_lock

load_dotenv()

PROJECT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_DIR / "data"
# Keep existing persisted vectors in the dedicated active store location.
DEFAULT_DB_DIR = str(DATA_DIR / "chroma" / "active_per_document")
SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf"}


def load_documents(docs_path):
    """Load supported text and Markdown files from a directory."""
    docs_path = Path(docs_path)
    if not docs_path.is_dir():
        raise FileNotFoundError(f"Document directory does not exist: {docs_path}")

    documents = []
    for extension in sorted(SUPPORTED_EXTENSIONS):
        loader = DirectoryLoader(
            str(docs_path),
            glob=f"**/*{extension}",
            loader_cls=TextLoader,
            loader_kwargs={"encoding": "utf-8"},
            show_progress=False,
        )
        documents.extend(loader.load())

    if not documents:
        raise FileNotFoundError(f"No .txt or .md files found in {docs_path}")
    return documents


def load_document_files(file_paths):
    """Load only the specified supported files."""
    documents = []
    for file_path in file_paths:
        path = Path(file_path)
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        documents.extend(TextLoader(str(path), encoding="utf-8").load())
    if not documents:
        raise FileNotFoundError("No supported documents were found to index")
    return documents


def split_documents(documents, chunk_size=800, chunk_overlap=100):
    """Split loaded documents into retrieval-friendly chunks."""
    if chunk_size <= 0 or chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_size must be positive and chunk_overlap must be smaller than chunk_size")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = splitter.split_documents(documents)
    if not chunks:
        raise ValueError("No chunks were created from the uploaded documents")
    return chunks


def process_ingestion_files(job_id, file_paths, workspace_id):
    """Extract text/images, create chunks, and return UI-friendly ingestion details."""
    documents = []
    elements = []
    page_images = {}
    assets_dir = DATA_DIR / "ingestion_assets" / job_id
    assets_dir.mkdir(parents=True, exist_ok=True)

    for file_path in file_paths:
        path = Path(file_path)
        if path.suffix.lower() == ".pdf":
            with fitz.open(path) as pdf:
                for page_number, page in enumerate(pdf, start=1):
                    text = page.get_text("text").strip()
                    if text:
                        elements.extend(_text_elements(text, path.name, page_number))
                        documents.append(Document(
                            page_content=text,
                            metadata={"source": path.name, "page": page_number, "workspace_id": workspace_id},
                        ))
                    for image in page.get_images(full=True):
                        extracted = pdf.extract_image(image[0])
                        image_name = f"{uuid.uuid4().hex}.{extracted['ext']}"
                        (assets_dir / image_name).write_bytes(extracted["image"])
                        image_url = f"/documents/indexing/{job_id}/images/{image_name}"
                        page_images.setdefault((path.name, page_number), []).append(image_url)
                        elements.append({
                            "type": "image", "source": path.name, "page": page_number,
                            "image_url": image_url,
                        })
        else:
            text = path.read_text(encoding="utf-8").strip()
            if text:
                elements.extend(_text_elements(text, path.name, None))
                documents.append(Document(page_content=text, metadata={"source": path.name, "workspace_id": workspace_id}))

    if not documents and not elements:
        raise ValueError("No extractable text or images were found in the uploaded files")

    chunks = split_documents(documents) if documents else []
    chunk_details = []
    for index, chunk in enumerate(chunks, start=1):
        chunk.metadata["chunk_index"] = index
        chunk.metadata["workspace_id"] = workspace_id
        source_page = (chunk.metadata.get("source"), chunk.metadata.get("page"))
        if source_page in page_images:
            chunk.metadata["image_urls"] = json.dumps(page_images[source_page])
        content = chunk.page_content
        sentences = re.split(r"(?<=[.!?])\s+", content.strip())
        summary = " ".join(sentences[:2])[:400]
        chunk_details.append({
            "index": index,
            "source": chunk.metadata.get("source", ""),
            "page": chunk.metadata.get("page"),
            "text": content,
            "summary": summary or content[:400],
        })
    counts = {}
    for element in elements:
        counts[element["type"]] = counts.get(element["type"], 0) + 1
    return chunks, {
        "total_elements": len(elements),
        "counts": counts,
        "elements": elements,
        "chunks": chunk_details,
    }


def _text_elements(text, source, page):
    elements = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        element_type = "formula" if re.search(r"[=∑∫√π]", block) else "narrative_text"
        elements.append({"type": element_type, "source": source, "page": page, "text": block})
    return elements


def collection_name_for_source(source):
    """Return a stable, Chroma-safe collection name for a stored file."""
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()[:32]
    return f"doc_{digest}"


def delete_document_vectors(source, persist_directory=DEFAULT_DB_DIR):
    """Remove the isolated vector collection belonging to one source document."""
    if not Path(persist_directory).exists():
        return
    import chromadb

    collection_name = collection_name_for_source(source)
    with chroma_lock():
        client = chromadb.PersistentClient(path=str(persist_directory))
        try:
            client.get_collection(collection_name)
        except Exception:
            return
        client.delete_collection(collection_name)


def create_vector_database(chunks, persist_directory=DEFAULT_DB_DIR, batch_size=100):
    """Persist chunks in small batches to avoid oversized embedding requests."""
    if not chunks:
        raise ValueError("Cannot create a vector database without document chunks")
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    embedding_model = OpenAIEmbeddings(model="text-embedding-3-small")
    chunks_by_source = {}
    for chunk in chunks:
        source = chunk.metadata.get("source", "unknown")
        chunks_by_source.setdefault(source, []).append(chunk)

    with chroma_lock():
        import chromadb

        client = chromadb.PersistentClient(path=str(persist_directory))
        stores = []
        for source, source_chunks in chunks_by_source.items():
            collection_name = collection_name_for_source(source)
            try:
                client.get_collection(collection_name)
            except chromadb.errors.NotFoundError:
                pass
            else:
                client.delete_collection(collection_name)
            vector_db = None
            for start in range(0, len(source_chunks), batch_size):
                batch = source_chunks[start : start + batch_size]
                if vector_db is None:
                    vector_db = Chroma.from_documents(
                        documents=batch,
                        embedding=embedding_model,
                        collection_name=collection_name,
                        persist_directory=str(persist_directory),
                        collection_metadata={"hnsw:space": "cosine"},
                    )
                else:
                    vector_db.add_documents(batch)
            stores.append(vector_db)
    return stores
