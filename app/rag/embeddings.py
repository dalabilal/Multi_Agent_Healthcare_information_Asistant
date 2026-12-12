from langchain_core.embeddings import Embeddings

from app.config import settings


def get_embeddings() -> Embeddings:
    """Return the embedding model used for the knowledge base."""
    # Import here so the model is only loaded when embeddings are needed.
    from langchain_huggingface import HuggingFaceEmbeddings

    return HuggingFaceEmbeddings(model_name=settings.embedding_model)
