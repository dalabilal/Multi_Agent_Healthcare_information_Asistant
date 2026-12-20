
import hashlib
import json
import logging

import redis

from app.config import settings


logger = logging.getLogger(__name__)

_redis_client = None


def _get_redis_client():
    """Create the Redis client lazily when caching is enabled."""
    global _redis_client

    if not settings.medical_qa_cache_enabled:
        return None

    if _redis_client is None:
        try:
            _redis_client = redis.Redis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=1,
                socket_timeout=1,
            )
        except (redis.RedisError, ValueError):
            logger.warning("Could not initialize Redis client.")
            return None

    return _redis_client


def build_cache_key(
    question: str,
    passages: list,
    patient_context: str | None,
    report_context: str | None,
) -> str:
    """Build a context-specific cache key without exposing patient data."""
    payload = {
        "version": 2,
        "model": settings.openrouter_model,
        "question": question.strip(),
        "patient_context": patient_context or "No patient profile was provided.",
        "report_context": report_context or "No completed analysis report was found.",
        "passages": [
            {
                "text": passage.text,
                "source_id": passage.source_id,
                "title": passage.title,
                "source_name": passage.source_name,
                "source_url": passage.source_url,
                "chunk_index": passage.chunk_index,
            }
            for passage in passages
        ],
    }

    serialized = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return f"medical-qa:v2:{digest}"


def get_cached_answer(cache_key: str) -> dict | None:
    """Return a cached structured answer, or None if unavailable."""
    client = _get_redis_client()

    if client is None:
        return None

    try:
        cached_value = client.get(cache_key)

        if not cached_value:
            return None

        result = json.loads(cached_value)

        if isinstance(result, dict):
            return result

        logger.warning("Ignoring invalid Medical Q&A cache entry.")
        return None

    except (redis.RedisError, json.JSONDecodeError):
        logger.warning("Redis cache read failed; continuing without cache.")
        return None


def cache_answer(cache_key: str, answer: dict) -> None:
    """Store a structured answer using the configured TTL."""
    if not isinstance(answer, dict):
        return

    try:
        serialized = json.dumps(
            answer,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError):
        logger.warning("Could not serialize Medical Q&A cache entry.")
        return

    client = _get_redis_client()

    if client is None:
        return

    try:
        client.setex(
            cache_key,
            max(1, settings.medical_qa_cache_ttl),
            serialized,
        )
    except redis.RedisError:
        logger.warning("Redis cache write failed; continuing without cache.")
