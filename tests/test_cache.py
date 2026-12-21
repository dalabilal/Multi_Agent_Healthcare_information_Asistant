import json

from app.config import settings
from app.services import cache
from app.services import medical_knowledge as mk


class FakeRedis:
    """Just enough of redis-py for RedisCache."""
    def __init__(self):
        self.store, self.ttls = {}, {}

    def ping(self):
        return True

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key], self.ttls[key] = value, ttl

    def scan_iter(self, pattern):
        return list(self.store)

    def delete(self, key):
        self.store.pop(key, None)


def test_cached_computes_once_and_not_on_errors():
    calls = []
    def compute():
        calls.append(1)
        return {"a": [1, 2]}
    assert cache.cached("t", ("q", 1), compute) == {"a": [1, 2]}
    assert cache.cached("t", ("q", 1), compute) == {"a": [1, 2]} and len(calls) == 1
    cache.cached("t", ("q", 2), compute)
    assert len(calls) == 2  # different inputs -> different key

    def boom():
        raise RuntimeError("llm down")
    for _ in range(2):
        try:
            cache.cached("t", ("fail",), boom)
        except RuntimeError:
            pass
    assert cache.cached("t", ("fail",), lambda: "ok") == "ok"  # failures were not cached


def test_memory_cache_expires_and_is_bounded(monkeypatch):
    mem = cache.MemoryCache(max_items=2)
    mem.set("a", "1", 100); mem.set("b", "2", 100); mem.set("c", "3", 100)
    assert mem.get("a") is None and mem.get("c") == "3"
    mem.set("old", "x", -1)
    assert mem.get("old") is None


def test_redis_is_used_when_reachable(monkeypatch):
    fake = FakeRedis()
    import sys, types
    module = types.SimpleNamespace(Redis=types.SimpleNamespace(from_url=lambda *a, **k: fake))
    monkeypatch.setitem(sys.modules, "redis", module)
    monkeypatch.setattr(settings, "redis_url", "redis://localhost:6379/0")
    cache.reset_for_tests()
    assert cache.get_backend().name == "redis"
    assert cache.cached("t", ("x",), lambda: 42, ttl=99) == 42
    (key, ttl), = fake.ttls.items()
    assert ttl == 99 and json.loads(fake.store[key]) == 42 and key.startswith("healthsync:v1:t:")
    assert cache.cached("t", ("x",), lambda: 0) == 42  # served from "redis"


def test_unreachable_redis_falls_back_to_memory(monkeypatch):
    import sys, types
    def refuse(*a, **k):
        raise ConnectionError("refused")
    monkeypatch.setitem(sys.modules, "redis", types.SimpleNamespace(Redis=types.SimpleNamespace(from_url=refuse)))
    monkeypatch.setattr(settings, "redis_url", "redis://nowhere:6379/0")
    cache.reset_for_tests()
    assert cache.get_backend().name == "memory"
    assert cache.cached("t", ("y",), lambda: 1) == 1


def test_redis_errors_at_runtime_never_break_answers(monkeypatch):
    class Broken(FakeRedis):
        def get(self, key):
            raise ConnectionError("lost")
        def setex(self, *a):
            raise ConnectionError("lost")
    monkeypatch.setattr(cache, "_backend", cache.RedisCache(Broken()))
    monkeypatch.setattr(cache, "_backend_url", settings.redis_url)
    assert cache.cached("t", ("z",), lambda: "fresh") == "fresh"


def test_cached_llm_calls_model_once_per_identical_input(monkeypatch):
    class Inner:
        calls = 0
        def translate(self, q): return ["x"]
        def contextualize(self, q, h): return q
        def scope(self, q): return True
        def compose(self, q, facts, style=None):
            Inner.calls += 1
            return f"answer for {facts}"
        def knowledge(self, q, sources, style=None):
            Inner.calls += 1
            return {"answer": "k [1]", "cited_ids": [1]}
    llm = mk.CachedLLM(Inner())
    assert llm.compose("q", "facts A") == llm.compose("q", "facts A") and Inner.calls == 1
    assert llm.compose("q", "facts B") == "answer for facts B" and Inner.calls == 2  # data changed -> new answer
    assert llm.compose("q", "facts A", "simpler") and Inner.calls == 3  # re-wording is never served from cache
    src = [{"id": 1, "title": "T", "text": "t"}]
    llm.knowledge("q", src); llm.knowledge("q", src)
    assert Inner.calls == 4


def test_source_lookups_are_cached(monkeypatch):
    n = {"calls": 0}
    def fake(question, terms=None):
        n["calls"] += 1
        return [{"kind": "local_kb", "title": "T", "source_name": "S", "url": None, "text": "x", "id": 1}]
    monkeypatch.setattr(mk, "_collect_sources", fake)
    mk.collect_sources("What is gout?"); mk.collect_sources("what is gout?  ")
    assert n["calls"] == 1


def test_status_reports_cache_backend(api):
    assert api.get("/chat/status").json()["cache"] == "memory"
