from pydantic import Field

from shared.schemas import SchemaBase


class RetrievedPassage(SchemaBase):
    """A knowledge base passage returned by the retriever, with its source."""

    text: str
    source_id: str
    title: str
    source_name: str
    source_url: str
    chunk_index: int = Field(ge=0)
    distance: float = Field(ge=0.0)
