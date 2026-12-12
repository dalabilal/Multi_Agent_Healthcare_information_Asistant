from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from app.config import settings
from app.rag.embeddings import get_embeddings

COLLECTION_NAME = "medical_knowledge"


def get_vector_store(
    embeddings: Embeddings | None = None,
    persist_directory: str | None = None,
) -> Chroma:
    """Open the ChromaDB collection that holds the knowledge base."""
    return Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embeddings or get_embeddings(),
        persist_directory=persist_directory or settings.chroma_path,
    )


def build_index(
    chunks: list[Document],
    embeddings: Embeddings | None = None,
    persist_directory: str | None = None,
) -> Chroma:
    """Replace the collection contents with the given chunks."""
    store = get_vector_store(embeddings, persist_directory)
    store.reset_collection()
    store.add_documents(
        chunks,
        ids=[
            f"{chunk.metadata['source_id']}-{chunk.metadata['chunk_index']}"
            for chunk in chunks
        ],
    )
    return store


def search(
    query: str,
    k: int = 3,
    embeddings: Embeddings | None = None,
    persist_directory: str | None = None,
) -> list[Document]:
    """Return the k most similar chunks, each with its source metadata."""
    store = get_vector_store(embeddings, persist_directory)
    return store.similarity_search(query, k=k)
