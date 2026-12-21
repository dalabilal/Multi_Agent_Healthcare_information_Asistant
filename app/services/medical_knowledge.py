
from __future__ import annotations

import html
import logging
import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from itertools import combinations
from typing import Any, Protocol

import httpx

from app.config import settings
from app.services import cache
from app.drugs import lookup
from app.drugs.normalizer import _vocabulary
from app.rag.document_loader import KNOWLEDGE_BASE_DIR, _parse_document

logger = logging.getLogger(__name__)

_STOP = set(
    "a an the of for to in on at is are was were be been this that these those and or what which who "
    "whom where when why how does do did me my show give tell about from with any there please can i you "
    "explain define definition symptoms symptom causes cause treatment treated side effects effect used use "
    "mean means meaning between difference should could would it its into than then also very much many".split()
)
_NON_ASCII_LETTER = re.compile(r"[^\x00-\x7F]")
_TAG = re.compile(r"<[^>]+>")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_CITE = re.compile(r"\[(\d+)\]")


def keywords(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z][a-z0-9\-]{2,}", text.lower()) if t not in _STOP]


def _clean_text(value: str, limit: int = 1500) -> str:
    text = html.unescape(_TAG.sub(" ", value or ""))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    sentence_end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    if sentence_end > limit * 0.5:
        return cut[: sentence_end + 1]
    return cut.rsplit(" ", 1)[0] + "…"


# ----------------------------------------------------------------- local KB
@lru_cache(maxsize=1)
def _local_documents() -> list[dict[str, str]]:
    docs = []
    for path in sorted(KNOWLEDGE_BASE_DIR.glob("*.md")):
        header, body = _parse_document(path.read_text(encoding="utf-8"))
        docs.append({"title": header["title"], "source_name": header["source_name"],
                     "url": header["source_url"], "text": body, "slug": path.stem})
    return docs


def _lexical_local_sources(terms: list[str], limit: int) -> list[dict[str, Any]]:
    scored = []
    for doc in _local_documents():
        title_tokens = set(keywords(doc["title"] + " " + doc["slug"].replace("-", " ")))
        body_tokens = keywords(doc["text"])
        title_hits = sum(1 for t in terms if t in title_tokens or t.rstrip("s") in title_tokens)
        body_hits = sum(1 for t in set(terms) if t in body_tokens)
        score = 3 * title_hits + body_hits
        if title_hits or body_hits >= 2:
            scored.append((score, doc))
    scored.sort(key=lambda x: -x[0])
    return [{"kind": "local_kb", "title": d["title"], "source_name": d["source_name"],
             "url": d["url"], "text": d["text"]} for _, d in scored[:limit]]


# ------------------------------------------------- vector retrieval (ChromaDB)
_vector_state: dict[str, Any] = {"ready": False, "failed": False}


def reset_vector_state() -> None:
    _vector_state.update(ready=False, failed=False)


def _embeddings():
    from app.rag.embeddings import get_embeddings  # loads the model lazily
    return get_embeddings()


def _ensure_vector_index():
    """Open the Chroma collection; build it from the knowledge base if empty."""
    from app.rag.chunking import chunk_documents
    from app.rag.document_loader import load_documents
    from app.rag.vector_store import build_index, get_vector_store

    embeddings = _embeddings()
    store = get_vector_store(embeddings)
    if not store.get(limit=1).get("ids"):
        build_index(chunk_documents(load_documents()), embeddings)
    _vector_state["ready"] = True
    return embeddings


def vector_sources(terms: list[str], limit: int = 3) -> list[dict[str, Any]]:
    """Semantic search over the knowledge base. Any failure returns [] so the
    chat falls back to lexical search (never an error for the user)."""
    if not terms or not settings.use_vector_store or _vector_state["failed"]:
        return []
    try:
        from app.rag.retriever import retrieve_passages

        embeddings = _ensure_vector_index()
        passages = retrieve_passages(" ".join(terms), k=limit * 2, embeddings=embeddings)
    except Exception as exc:  # model download blocked, Chroma error, ...
        logger.warning("Vector retrieval disabled, using keyword search: %s", exc)
        _vector_state["failed"] = True
        return []
    grouped: dict[str, dict[str, Any]] = {}
    for passage in passages:
        if passage.distance > settings.vector_max_distance:
            continue
        entry = grouped.setdefault(passage.source_id, {
            "kind": "local_kb", "title": passage.title, "source_name": passage.source_name,
            "url": passage.source_url, "text": ""})
        entry["text"] = (entry["text"] + " " + passage.text).strip()
    return list(grouped.values())[:limit]


def local_sources(terms: list[str], limit: int = 3) -> list[dict[str, Any]]:
    """Hybrid retrieval: ChromaDB semantic matches first, keyword matches after."""
    out = vector_sources(terms, limit)
    seen = {s["title"] for s in out}
    for source in _lexical_local_sources(terms, limit):
        if source["title"] not in seen and len(out) < limit:
            out.append(source)
    return out


# ------------------------------------------------------------ online sources
def medlineplus_sources(terms: list[str], limit: int = 2) -> list[dict[str, Any]]:
    if not terms:
        return []
    try:
        response = httpx.get(
            "https://wsearch.nlm.nih.gov/ws/query",
            params={"db": "healthTopics", "term": " ".join(terms[:6]), "retmax": limit},
            timeout=settings.medical_sources_timeout,
        )
        response.raise_for_status()
        root = ET.fromstring(response.text)
    except Exception as exc:  # network/XML problems must not break the chat
        logger.info("MedlinePlus lookup skipped: %s", exc)
        return []
    out = []
    for document in root.iter("document"):
        fields = {c.get("name"): (c.text or "") for c in document.findall("content")}
        text = _clean_text(fields.get("FullSummary") or fields.get("snippet") or "")
        title = _clean_text(fields.get("title", ""), 200)
        if text and title and document.get("url"):
            out.append({"kind": "medlineplus", "title": title, "source_name": "MedlinePlus (NIH)",
                        "url": document.get("url"), "text": text})
    return out[:limit]


_FDA_SECTIONS = [
    (re.compile(r"interact", re.I), "drug_interactions", "Drug interactions"),
    (re.compile(r"side effect|adverse", re.I), "adverse_reactions", "Adverse reactions"),
    (re.compile(r"warn|risk|safe|danger|pregnan", re.I), "warnings", "Warnings"),
    (re.compile(r"dose|dosage|how (to|much)", re.I), "dosage_and_administration", "Dosage and administration"),
]


def openfda_sources(drug: str, question: str) -> list[dict[str, Any]]:
    field, label = "indications_and_usage", "Indications and usage"
    for pattern, f, l in _FDA_SECTIONS:
        if pattern.search(question):
            field, label = f, l
            break
    try:
        response = httpx.get(
            "https://api.fda.gov/drug/label.json",
            params={"search": f'openfda.generic_name:"{drug}"', "limit": 1},
            timeout=settings.medical_sources_timeout,
        )
        response.raise_for_status()
        result = response.json()["results"][0]
    except Exception as exc:
        logger.info("openFDA lookup skipped: %s", exc)
        return []
    text = _clean_text(" ".join(result.get(field) or []), 1800)
    if not text:
        return []
    set_ids = (result.get("openfda") or {}).get("spl_set_id") or []
    url = (f"https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={set_ids[0]}"
           if set_ids else "https://dailymed.nlm.nih.gov/")
    return [{"kind": "openfda", "title": f"{drug.title()} – {label} (FDA label)",
             "source_name": "FDA drug label via DailyMed", "url": url, "text": text}]


# ----------------------------------------------------------------- drug pairs
def drugs_in(question: str) -> list[str]:
    names, pattern = _vocabulary()
    found: list[str] = []
    for match in pattern.finditer(question):
        ingredient = names[match.group(1).lower()]
        if ingredient not in found:
            found.append(ingredient)
    for token in keywords(question):  # drugs known only to the interaction dataset
        match = lookup.normalize_drug(token)
        if match and match["name"] not in found:
            found.append(match["name"])
    return found


def interaction_sources(drugs: list[str]) -> list[dict[str, Any]]:
    out = []
    for a, b in combinations(drugs[:4], 2):
        records = lookup.find_interactions(a, b)
        if records:
            text = " ".join(r["description"] for r in records[:3])
            out.append({"kind": "interaction_dataset", "title": f"{a.title()} + {b.title()} – recorded interaction",
                        "source_name": "Drug interaction dataset (DrugBank-based, Kaggle)", "url": None, "text": text})
    return out


# ------------------------------------------------------------------ assembly
def collect_sources(question: str, search_terms: list[str] | None = None) -> list[dict[str, Any]]:
    """Documented sources for a question; lookups (incl. network) are cached for a few hours."""
    return cache.cached(
        "sources", (question.strip().lower(), search_terms, settings.medical_sources_online,
                    str(lookup.DATABASE_FILE.exists())),
        lambda: _collect_sources(question, search_terms), settings.sources_cache_ttl_seconds)


def _collect_sources(question: str, search_terms: list[str] | None = None) -> list[dict[str, Any]]:
    terms = search_terms if search_terms is not None else keywords(question)
    drugs = drugs_in(question) or drugs_in(" ".join(terms))
    sources: list[dict[str, Any]] = []
    if len(drugs) >= 2:
        sources += interaction_sources(drugs)
    sources += local_sources(terms)
    if settings.medical_sources_online:
        if drugs:
            sources += openfda_sources(drugs[0], question)
        sources += medlineplus_sources(terms)
    seen, unique = set(), []
    for s in sources:
        key = (s["url"], s["title"])
        if key not in seen:
            seen.add(key)
            unique.append(s)
    unique = unique[:6]
    for number, s in enumerate(unique, 1):
        s["id"] = number
    return unique


class LLMClient(Protocol):
    def translate(self, question: str) -> list[str]: ...
    def knowledge(self, question: str, sources: list[dict[str, Any]], style: str | None = None) -> dict[str, Any]: ...
    def compose(self, question: str, facts: str, style: str | None = None) -> str: ...
    def scope(self, question: str) -> bool: ...
    def contextualize(self, question: str, history: list[dict[str, str]]) -> str: ...


class OpenRouterClient:
    """Thin wrapper around the configured OpenRouter model."""

    def _llm(self):
        from app.services.llm_polisher import get_llm
        return get_llm()

    def translate(self, question: str) -> list[str]:
        from pydantic import BaseModel, Field

        class Out(BaseModel):
            english_keywords: list[str] = Field(default_factory=list, max_length=8)

        out = self._llm().with_structured_output(Out, method="function_calling").invoke([
            ("system", "Extract up to 6 English medical search keywords (nouns, drug names) from the user's "
                       "question. Do not answer it."),
            ("human", question)])
        return [k.lower() for k in out.english_keywords]

    def contextualize(self, question: str, history: list[dict[str, str]]) -> str:
        from pydantic import BaseModel, Field

        class Out(BaseModel):
            standalone_question: str = Field(min_length=1, max_length=400)

        turns = "\n".join(f"{m['role']}: {m['content'][:400]}" for m in history[-6:])
        out = self._llm().with_structured_output(Out, method="function_calling").invoke([
            ("system", "Rewrite the user's LAST message as a complete standalone question by resolving "
                       "pronouns and omitted subjects (it, they, he, she, 'and the side effects?') using the "
                       "conversation. Keep the same language. If it is already standalone return it unchanged. "
                       "Do not answer it and do not add new facts."),
            ("human", f"Conversation:\n{turns}\n\nLast message: {question}")])
        return out.standalone_question

    def scope(self, question: str) -> bool:
        from pydantic import BaseModel

        class Out(BaseModel):
            is_medical: bool

        out = self._llm().with_structured_output(Out, method="function_calling").invoke([
            ("system", "Decide whether the user's message is about health, medicine, drugs, anatomy, "
                       "symptoms, diseases, lab tests or medical imaging. Do not answer it."),
            ("human", question)])
        return out.is_medical

    def knowledge(self, question: str, sources: list[dict[str, Any]], style: str | None = None) -> dict[str, Any]:
        from pydantic import BaseModel, Field

        class Out(BaseModel):
            answer: str = Field(min_length=1)
            cited_ids: list[int] = Field(default_factory=list)

        context = "\n\n".join(f"[{s['id']}] {s['title']} — {s['source_name']}\n{s['text']}" for s in sources)
        out = self._llm().with_structured_output(Out, method="function_calling").invoke([
            ("system",
             "You are a warm, friendly medical information assistant who explains things clearly to "
             "non-experts. Answer ONLY from the numbered sources; "
             "never use outside knowledge, never invent facts, numbers, doses or links. Cite every claim "
             "with its [n]. Reply in the same language as the question. Format as clean Markdown: a one-line "
             "direct answer first, then short bullet points (use **bold** for key terms). If the sources do "
             "not answer the question, say so. Do not diagnose, do not advise starting, stopping or changing "
             "any medicine; for personal decisions tell the reader to ask a doctor or pharmacist."
             + (f"\n\nSTYLE REQUEST: {style}" if style else "")),
            ("human", f"Question: {question}\n\nSources:\n{context}")])
        return {"answer": out.answer, "cited_ids": out.cited_ids}

    def compose(self, question: str, facts: str, style: str | None = None) -> str:
        from pydantic import BaseModel, Field

        class Out(BaseModel):
            answer: str = Field(min_length=1)

        out = self._llm().with_structured_output(Out, method="function_calling").invoke([
            ("system",
             "Rewrite the FACTS as a friendly, clear Markdown answer to the question. Reply in the same "
             "language as the question. Use ONLY the facts given: do not add, infer or change any fact, "
             "number, date, drug or dose. Keep every [n] reference next to the fact it supports. Use short "
             "bullets and **bold** labels. Sound warm and human (one short friendly opening line). "
             "Do not diagnose or recommend treatment."
             + (f"\n\nSTYLE REQUEST: {style}" if style else "")),
            ("human", f"Question: {question}\n\nFACTS:\n{facts}")])
        return out.answer


class CachedLLM:
    """Caches successful LLM calls by their inputs (Redis or memory); failures are never cached."""

    def __init__(self, inner: LLMClient) -> None:
        self._inner = inner

    def translate(self, question: str) -> list[str]:
        return cache.cached("translate", (question,), lambda: self._inner.translate(question))

    def contextualize(self, question: str, history: list[dict[str, str]]) -> str:
        return cache.cached("context", (question, history[-6:]), lambda: self._inner.contextualize(question, history))

    def scope(self, question: str) -> bool:
        return cache.cached("scope", (question,), lambda: self._inner.scope(question))

    def knowledge(self, question: str, sources: list[dict[str, Any]], style: str | None = None) -> dict[str, Any]:
        parts = (question, [(s["id"], s["title"], s["text"]) for s in sources], style)
        return cache.cached("knowledge", parts, lambda: self._inner.knowledge(question, sources, style))

    def compose(self, question: str, facts: str, style: str | None = None) -> str:
        return cache.cached("compose", (question, facts, style), lambda: self._inner.compose(question, facts, style))


def default_llm() -> LLMClient | None:
    if settings.use_llm_medical_qa and settings.openrouter_api_key:
        return CachedLLM(OpenRouterClient())
    return None


def _numbers(text: str) -> set[str]:
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    text = _CITE.sub(" ", text)
    return {n.replace(",", ".") for n in _NUMBER.findall(text)}


def numbers_are_supported(answer: str, evidence: str) -> bool:
    """Every number the LLM wrote (outside [n] markers and list numbering) appears in the evidence."""
    body = re.sub(r"(?m)^\s*\d+\.\s", " ", answer)
    return _numbers(body) <= _numbers(evidence)


def extractive_answer(sources: list[dict[str, Any]]) -> str:
    parts = ["Here is what the documented sources say:\n"]
    for s in sources[:3]:
        excerpt = s["text"] if len(s["text"]) <= 650 else s["text"][:650].rsplit(" ", 1)[0] + "…"
        parts.append(f"**{s['title']}** — _{s['source_name']}_ [{s['id']}]\n\n{excerpt}")
    return "\n\n".join(parts)


def answer(question: str, llm: LLMClient | None = None, style: str | None = None) -> dict[str, Any]:
    """Return {sources, answer, generated_by} or {sources: []} when nothing documented was found.

    ``error == "llm_failed"`` means the LLM was configured but did not respond.
    """
    terms: list[str] | None = None
    if llm is not None and _NON_ASCII_LETTER.search(question):
        try:
            terms = llm.translate(question) or None
        except Exception:
            logger.exception("Keyword translation failed")
    sources = collect_sources(question, terms)
    if not sources:
        return {"sources": [], "answer": None, "generated_by": "deterministic"}

    if llm is not None:
        try:
            out = llm.knowledge(question, sources, style) if style else llm.knowledge(question, sources)
            valid = {s["id"] for s in sources}
            cited = [i for i in out["cited_ids"] if i in valid]
            used = {int(n) for n in _CITE.findall(out["answer"])}
            evidence = " ".join(s["text"] for s in sources)
            if cited and used <= valid and numbers_are_supported(out["answer"], evidence):
                return {"sources": sources, "answer": out["answer"].strip(), "generated_by": "llm"}
            logger.warning("Rejected unsupported LLM answer (cited=%s, used=%s)", cited, used)
        except Exception:
            logger.exception("LLM medical answer failed")
            return {"sources": sources, "answer": None, "generated_by": "deterministic", "error": "llm_failed"}
    return {"sources": sources, "answer": extractive_answer(sources), "generated_by": "sources"}


# ----------------------------------------------------------------- scope / status
_MEDICAL_TERMS = re.compile(
    r"\b(health|medic\w*|medicine|drug|dose|dosage|tablet|pill|symptom\w*|disease|disorder|syndrome|infection|"
    r"virus|bacteri\w*|cancer|tumou?r|diabet\w*|insulin|blood|pressure|heart|cardiac|lung|pulmonary|kidney|renal|"
    r"liver|brain|bone|skin|pain|fever|cough|allerg\w*|vaccin\w*|surgery|therapy|treatment|diagnos\w*|doctor|"
    r"nurse|hospital|clinic|patient|x-?ray|mri|ct scan|ultrasound|lab|test|cholesterol|glucose|hemoglobin|"
    r"creatinine|vitamin|nutrition|diet|pregnan\w*|anxiety|depress\w*|asthma|copd|pneumonia|hypertension|stroke|"
    r"antibiotic\w*|anticoag\w*|side effects?|interaction|overdose|pharmac\w*|anatomy|immune|hormone|thyroid)\b|"
    r"صحة|طب|طبي|دواء|ادوية|أدوية|مرض|أعراض|اعراض|علاج|التهاب|سكري|ضغط|قلب|رئة|كلية|كبد|دم|حرارة|ألم|الم|حساسية|"
    r"تحليل|أشعة|اشعة|فحص|مستشفى|دكتور|طبيب|جرعة|فيتامين|حمل|مضاد|عدوى|سرطان",
    re.I,
)
_GREETING = re.compile(
    r"^\s*(hi|hello|hey|good (morning|evening|afternoon)|thanks?|thank you|مرحبا|مرحباً|اهلا|أهلا|هلا|السلام عليكم|"
    r"صباح الخير|مساء الخير|شكرا|شكراً|يعطيك العافية)\W*$",
    re.I,
)


def is_greeting(question: str) -> bool:
    return bool(_GREETING.match(question))


def is_medical(question: str, llm: LLMClient | None = None) -> bool:
    if _MEDICAL_TERMS.search(question) or drugs_in(question):
        return True
    if llm is not None:
        try:
            return bool(llm.scope(question))
        except Exception:
            logger.exception("Scope check failed")
    return False


_PROBE_CACHE: dict[str, Any] = {"at": 0.0, "value": None}


def _probe() -> None:
    """One tiny real call to the configured model; raises when it cannot answer."""
    from app.services.llm_polisher import get_llm

    reply = get_llm().invoke("Reply with the single word: ok")
    if not getattr(reply, "content", reply):
        raise RuntimeError("empty reply")


def llm_status(force: bool = False, ttl: float = 60.0) -> dict[str, Any]:
    """Is the chat LLM configured, and does it really respond right now? (cached briefly)"""
    status = _llm_status(force, ttl)
    return {**status, "cache": cache.get_backend().name}


def _llm_status(force: bool, ttl: float) -> dict[str, Any]:
    import time
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

    if not settings.use_llm_medical_qa:
        return {"llm_configured": False, "llm_connected": False,
                "message": "The AI assistant is switched off (USE_LLM_MEDICAL_QA=false)."}
    if not settings.openrouter_api_key:
        return {"llm_configured": False, "llm_connected": False,
                "message": "No AI key is configured. Add OPENROUTER_API_KEY to the .env file and restart the API."}
    now = time.monotonic()
    cached = _PROBE_CACHE["value"]
    if cached and not force and now - _PROBE_CACHE["at"] < ttl:
        return cached
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        pool.submit(_probe).result(timeout=max(settings.openrouter_timeout, 5.0))
        value = {"llm_configured": True, "llm_connected": True, "message": "AI assistant connected."}
    except FutureTimeout:
        value = {"llm_configured": True, "llm_connected": False,
                 "message": "The AI service did not answer in time. Check your internet connection."}
    except Exception as exc:
        logger.warning("LLM probe failed: %s", exc)
        value = {"llm_configured": True, "llm_connected": False,
                 "message": f"The AI service could not be reached ({type(exc).__name__}). "
                            "Check the API key, the model name and your internet connection."}
    finally:
        pool.shutdown(wait=False)
    _PROBE_CACHE.update(at=now, value=value)
    return value
