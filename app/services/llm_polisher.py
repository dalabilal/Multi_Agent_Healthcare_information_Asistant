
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


def _invoke_llm(system_prompt: str, user_prompt: str) -> str | None:
    """Invoke the configured LLM and safely return its text response."""

    if not settings.use_llm_polishing:
        return None

    if not settings.openrouter_api_key:
        logger.warning("OpenRouter API key is not configured.")
        return None

    if not user_prompt.strip():
        return None

    try:
        llm = get_llm()

        response = llm.invoke(
            [
                ("system", system_prompt),
                ("human", user_prompt),
            ]
        )

        content = response.content

        if isinstance(content, str) and content.strip():
            return content.strip()

        return None

    except Exception:
        logger.exception("OpenRouter request failed.")
        return None


def polish_patient_summary(summary: str) -> str | None:
    """
    Improve patient summary wording without changing medical facts.

    Returns None if polishing is disabled or unavailable.
    """

    if not summary.strip():
        return None

    system_prompt = (
        "You are a medical report language editor. "
        "Improve grammar and clarity only. "
        "Do not add, remove, interpret, or change any medical "
        "facts, values, medications, conditions, or uncertainty "
        "statements. Do not make diagnoses or recommendations. "
        "Preserve all information exactly."
    )

    user_prompt = (
        "Improve the wording of this patient summary "
        "without changing its meaning:\n\n"
        f"{summary}"
    )

    return _invoke_llm(system_prompt, user_prompt)


def generate_report_summary(report_context: str) -> str | None:
    """
    Generate a concise overview using only the supplied report information.

    The summary must not introduce new medical facts, diagnoses,
    interpretations, or recommendations.

    Returns None if generation is disabled or unavailable.
    """

    if not report_context.strip():
        return None

    system_prompt = (
        "You are an assistant that writes concise summaries for "
        "medical decision-support reports.\n"
        "Use only the information explicitly provided in the report.\n"
        "Do not invent, assume, or infer medical facts.\n"
        "Do not make diagnoses, treatment suggestions, or medical "
        "recommendations.\n"
        "Do not interpret model scores as confirmed diagnoses or "
        "clinical probabilities.\n"
        "Preserve uncertainty, missing information, and limitations.\n"
        "Do not describe an agent as successful if its status indicates "
        "failure or that it was skipped.\n"
        "If information is unavailable or was not evaluated, say so "
        "only when relevant and explicitly supported by the input.\n"
        "Write one short paragraph of approximately 3 to 5 sentences.\n"
        "Use clear, neutral, professional language."
    )

    user_prompt = (
        "Write a concise general overview of this report using only "
        "the information below. Focus on the available patient context, "
        "important findings, and relevant limitations. Do not repeat "
        "every individual value or source record.\n\n"
        f"REPORT INFORMATION:\n{report_context}"
    )

    return _invoke_llm(system_prompt, user_prompt)
