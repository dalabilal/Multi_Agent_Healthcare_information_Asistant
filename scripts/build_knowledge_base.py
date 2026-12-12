"""Build the ChromaDB knowledge base and optionally run a test query.

Usage:
    python scripts/build_knowledge_base.py
    python scripts/build_knowledge_base.py "symptoms of pneumonia"
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.rag.chunking import chunk_documents
from app.rag.document_loader import load_documents
from app.rag.vector_store import build_index, search


def main() -> None:
    documents = load_documents()
    chunks = chunk_documents(documents)
    build_index(chunks)
    print(f"Indexed {len(documents)} documents as {len(chunks)} chunks.")

    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
        print(f"\nQuery: {query}")

        for result in search(query):
            metadata = result.metadata
            print(f"\n- {metadata['title']} ({metadata['source_name']})")
            print(f"  {metadata['source_url']}")
            print(f"  {result.page_content[:150]}...")


if __name__ == "__main__":
    main()
