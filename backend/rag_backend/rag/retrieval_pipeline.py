import json

import numpy as np
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from rag_backend.rag.ingestion_pipeline import DEFAULT_DB_DIR, collection_name_for_source
from rag_backend.rag.vector_db_lock import chroma_lock


def answer_document_question(
    stored_name: str | None,
    question: str,
    history: list[dict],
    workspace_id: int | None = None,
    workspace_sources: list[str] | None = None,
):
    embeddings = OpenAIEmbeddings(model="text-embedding-3-small")
    query_vector = np.asarray(embeddings.embed_query(question), dtype=np.float32)
    source_names = [stored_name] if stored_name else (workspace_sources or [])
    matches = []

    # Keep each source in its own Chroma collection. Reading collections separately
    # avoids the persisted HNSW id-map error seen when unrelated uploads share one.
    with chroma_lock():
        for source_name in source_names:
            vector_db = Chroma(
                collection_name=collection_name_for_source(source_name),
                persist_directory=DEFAULT_DB_DIR,
                embedding_function=embeddings,
            )
            records = vector_db.get(include=["documents", "metadatas", "embeddings"])
            vectors = records.get("embeddings")
            if vectors is None or not len(vectors):
                continue
            vectors = np.asarray(vectors, dtype=np.float32)
            denominator = np.linalg.norm(vectors, axis=1) * np.linalg.norm(query_vector)
            scores = np.divide(
                vectors @ query_vector,
                denominator,
                out=np.zeros(len(vectors), dtype=np.float32),
                where=denominator != 0,
            )
            for index in np.argsort(scores)[::-1][:6]:
                matches.append((
                    Document(
                        page_content=records["documents"][index] or "",
                        metadata=records["metadatas"][index] or {},
                    ),
                    float(scores[index]),
                ))
    matches.sort(key=lambda match: match[1], reverse=True)
    matches = matches[:6]

    sources = []
    context_parts = []
    for index, (document, score) in enumerate(matches, start=1):
        metadata = document.metadata
        chunk_index = metadata.get("chunk_index")
        image_urls = metadata.get("image_urls", "[]")
        try:
            image_urls = json.loads(image_urls) if isinstance(image_urls, str) else image_urls
        except json.JSONDecodeError:
            image_urls = []
        sources.append({
            "rank": index,
            "source": metadata.get("source", stored_name or "unknown"),
            "chunk_index": chunk_index,
            "page": metadata.get("page"),
            "relevance": round(float(score), 4),
            "text": document.page_content,
            "images": image_urls if isinstance(image_urls, list) else [],
        })
        context_parts.append(
            f"[Source {index}; chunk {chunk_index or 'unknown'}; page {metadata.get('page', 'unknown')}]\n"
            f"{document.page_content}"
        )

    if not matches:
        return {
            "answer": "I couldn't find indexed text for this scope. Make sure its documents have finished processing and contain extractable text.",
            "sources": [],
        }

    messages = [SystemMessage(content=(
        "Give a complete, useful answer to the user's question using only the provided excerpts from the selected document. "
        "Do not be unnecessarily brief, but do not add facts that are not supported by the excerpts. "
        "Cite every factual statement or paragraph with one or more source labels such as [Source 1] or [Source 2]. "
        "If the excerpts do not support part of the answer, clearly say what is missing instead of guessing. "
        "Keep source labels exactly as provided so the user can match them to the retrieved chunks."
    ))]
    for turn in history[-10:]:
        if turn["role"] == "user":
            messages.append(HumanMessage(content=turn["content"]))
        elif turn["role"] == "assistant":
            messages.append(AIMessage(content=turn["content"]))
    messages.append(HumanMessage(content=(
        f"Question: {question}\n\nExcerpts from the selected document or workspace:\n\n"
        + "\n\n---\n\n".join(context_parts)
    )))
    answer = ChatOpenAI(model="gpt-4o").invoke(messages).content
    if not isinstance(answer, str):
        answer = str(answer)
    return {"answer": answer, "sources": sources}
