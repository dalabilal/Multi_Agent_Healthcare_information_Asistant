from pathlib import Path

from langchain_core.documents import Document

KNOWLEDGE_BASE_DIR = Path(__file__).parent / "knowledge_base"


def _parse_document(text: str) -> tuple[dict[str, str], str]:
    """Split a knowledge base file into its metadata header and body."""
    lines = text.strip().splitlines()

    if not lines or lines[0].strip() != "---":
        raise ValueError("Knowledge base file must start with a '---' header.")

    end = lines.index("---", 1)
    metadata: dict[str, str] = {}

    for line in lines[1:end]:
        key, _, value = line.partition(":")
        metadata[key.strip()] = value.strip()

    return metadata, "\n".join(lines[end + 1 :]).strip()


def load_documents(directory: Path = KNOWLEDGE_BASE_DIR) -> list[Document]:
    """Load every knowledge base file with its source metadata."""
    documents: list[Document] = []

    for path in sorted(directory.glob("*.md")):
        header, body = _parse_document(path.read_text(encoding="utf-8"))

        missing = {"title", "source_name", "source_url"} - header.keys()
        if missing:
            raise ValueError(f"{path.name} is missing: {sorted(missing)}")

        documents.append(
            Document(
                page_content=body,
                metadata={
                    "source_type": "medical_knowledge",
                    "source_id": path.stem,
                    **header,
                },
            )
        )

    return documents
