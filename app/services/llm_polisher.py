
import logging

from langchain_openrouter import ChatOpenRouter

from app.config import settings


logger = logging.getLogger(__name__)


def get_llm():
    """Create an OpenRouter LLM instance."""

    return ChatOpenRouter(
        model=settings.openrouter_model,
        api_key=settings.openrouter_api_key,
        temperature=0,
    )


def polish_patient_summary(summary: str) -> str | None:
    """
    Improve report wording without changing medical facts.

    Returns None if polishing is disabled or unavailable.
    """

    if not settings.use_llm_polishing:
        return None

    if not settings.openrouter_api_key:
        logger.warning("OpenRouter API key is not configured.")
        return None

    if not summary.strip():
        return None

    try:
        llm = get_llm()

        messages = [
            (
                "system",
                "You are a medical report language editor. "
                "Improve grammar and clarity only. "
                "Do not add, remove, interpret, or change any medical "
                "facts, values, medications, conditions, or uncertainty "
                "statements. Do not make diagnoses or recommendations. "
                "Preserve all information exactly.",
            ),
            (
                "human",
                "Improve the wording of this patient summary "
                "without changing its meaning:\n\n"
                f"{summary}",
            ),
        ]

        response = llm.invoke(messages)
        polished_text = response.content

        if isinstance(polished_text, str) and polished_text.strip():
            return polished_text.strip()

        return None

    except Exception:
        logger.exception("OpenRouter polishing failed.")
        return None
