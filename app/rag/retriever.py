from langchain_core.embeddings import Embeddings

from app.rag.vector_store import get_vector_store
from app.schemas.knowledge import RetrievedPassage


def retrieve_passages(
    query: str,
    k: int = 3,
    embeddings: Embeddings | None = None,
    persist_directory: str | None = None,
) -> list[RetrievedPassage]:
    """Return the k closest knowledge base passages, each with its source.

    A lower distance means a closer match. An empty list means nothing was
    found (for example if the knowledge base has not been built yet).
    """
    store = get_vector_store(embeddings, persist_directory)
    results = store.similarity_search_with_score(query, k=k)

    return [
        RetrievedPassage(
            text=document.page_content,
            source_id=document.metadata["source_id"],
            title=document.metadata["title"],
            source_name=document.metadata["source_name"],
            source_url=document.metadata["source_url"],
            chunk_index=document.metadata["chunk_index"],
            distance=float(distance),
        )
        for document, distance in results
    ]
