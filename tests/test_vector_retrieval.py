"""ChromaDB retrieval wired into the chat. Uses a real Chroma store with a tiny
deterministic embedder (the real HuggingFace model needs a download)."""
import hashlib
import math

import pytest
from langchain_core.embeddings import Embeddings

from app.config import settings
from app.services import medical_knowledge as mk


class HashEmbeddings(Embeddings):
    DIM = 256

    def _vec(self, text):
        v = [0.0] * self.DIM
        for token in mk.keywords(text):
            v[int(hashlib.md5(token.encode()).hexdigest(), 16) % self.DIM] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


@pytest.fixture()
def vector_on(monkeypatch):
    monkeypatch.setattr(settings, "use_vector_store", True)
    monkeypatch.setattr(settings, "vector_max_distance", 1.3)
    monkeypatch.setattr(mk, "_embeddings", lambda: HashEmbeddings())
    mk.reset_vector_state()


def test_vector_search_returns_cited_chunks(vector_on):
    sources = mk.vector_sources(mk.keywords("what is warfarin used for"))
    assert sources and sources[0]["title"].lower().startswith("warfarin")
    assert sources[0]["url"].startswith("http") and sources[0]["source_name"]


def test_index_is_built_once_and_persisted(vector_on):
    mk.vector_sources(["pneumonia"])
    from app.rag.vector_store import get_vector_store
    count = len(get_vector_store(HashEmbeddings()).get()["ids"])
    assert count > 10
    mk.reset_vector_state()
    mk.vector_sources(["pneumonia"])
    assert len(get_vector_store(HashEmbeddings()).get()["ids"]) == count


def test_local_sources_is_hybrid_and_deduplicated(vector_on):
    sources = mk.local_sources(mk.keywords("pneumonia symptoms"))
    titles = [s["title"] for s in sources]
    assert len(titles) == len(set(titles))
    assert any("neumonia" in t for t in titles)


def test_far_passages_are_ignored(vector_on, monkeypatch):
    monkeypatch.setattr(settings, "vector_max_distance", 0.0001)
    assert mk.vector_sources(["warfarin"]) == []


def test_failure_falls_back_to_keywords(monkeypatch):
    monkeypatch.setattr(settings, "use_vector_store", True)
    monkeypatch.setattr(mk, "_embeddings", lambda: (_ for _ in ()).throw(RuntimeError("no model")))
    mk.reset_vector_state()
    assert mk.vector_sources(["warfarin"]) == []
    assert mk._vector_state["failed"] is True
    assert mk.local_sources(["warfarin", "bleeding"])  # lexical still answers


def test_disabled_flag_skips_chroma(monkeypatch):
    called = []
    monkeypatch.setattr(mk, "_embeddings", lambda: called.append(1))
    assert mk.vector_sources(["warfarin"]) == [] and not called
