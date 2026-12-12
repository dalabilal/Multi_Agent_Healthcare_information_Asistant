import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

from app.rag.chunking import chunk_documents
from app.rag.document_loader import load_documents
from app.rag.vector_store import build_index, search

EMBEDDINGS = DeterministicFakeEmbedding(size=64)


def test_knowledge_base_has_10_to_20_documents():
    assert 10 <= len(load_documents()) <= 20


def test_every_document_has_source_metadata():
    for document in load_documents():
        assert document.page_content
        assert document.metadata["source_type"] == "medical_knowledge"
        assert document.metadata["source_id"]
        assert document.metadata["title"]
        assert document.metadata["source_name"]
        assert document.metadata["source_url"].startswith("https://")


def test_chunks_keep_source_metadata():
    chunks = chunk_documents(load_documents(), chunk_size=200, chunk_overlap=20)

    assert len(chunks) > len(load_documents())
    for chunk in chunks:
        assert chunk.metadata["source_id"]
        assert chunk.metadata["source_url"]
        assert "chunk_index" in chunk.metadata


def test_loader_rejects_file_without_header(tmp_path):
    (tmp_path / "bad.md").write_text("no header here")

    with pytest.raises(ValueError):
        load_documents(tmp_path)


def test_search_returns_results_with_source_metadata(tmp_path):
    chunks = chunk_documents(load_documents())
    build_index(chunks, EMBEDDINGS, str(tmp_path))

    results = search("pneumonia", k=3, embeddings=EMBEDDINGS, persist_directory=str(tmp_path))

    assert len(results) == 3
    for result in results:
        assert result.metadata["source_id"]
        assert result.metadata["source_url"].startswith("https://")


def test_rebuilding_index_does_not_duplicate_chunks(tmp_path):
    chunks = chunk_documents(load_documents())

    build_index(chunks, EMBEDDINGS, str(tmp_path))
    store = build_index(chunks, EMBEDDINGS, str(tmp_path))

    assert store._collection.count() == len(chunks)
