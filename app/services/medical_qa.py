import logging

from app.config import settings
from app.schemas.knowledge import RetrievedPassage
from app.services.llm_polisher import get_llm

logger = logging.getLogger(__name__)


def generate_medical_answer(
    question: str,
    passages: list[RetrievedPassage],
    patient_context: str | None = None,
    report_context: str | None = None,
) -> str | None:
    """
    Generate an answer grounded in verified medical passages.

    Patient and report context may help identify what the question
    refers to, but they are not external medical evidence.
    """
    if not settings.use_llm_medical_qa:
        logger.info("Medical Q&A is disabled.")
        return None

    if not passages:
        logger.info("Medical Q&A skipped: no verified passages.")
        return None

    if not settings.openrouter_api_key:
        logger.warning(
            "Medical Q&A skipped: OpenRouter API key is not configured."
        )
        return None

    context_parts = []

    for index, passage in enumerate(passages, start=1):
        context_parts.append(
            f"""
Source {index}
Source ID: {passage.source_id}
Title: {passage.title}
Source name: {passage.source_name}
Source URL: {passage.source_url}
Passage:
{passage.text}
""".strip()
        )

    verified_context = "\n\n---\n\n".join(context_parts)

    patient_context = patient_context or "No patient profile was provided."
    report_context = report_context or "No completed analysis report was found."

    messages = [
        (
            "system",
            """
You are a careful medical information assistant.

Answer the user's question using the supplied information under
the following strict rules:

MEDICAL EVIDENCE:
- Use ONLY the verified medical passages for medical knowledge.
- Do not use outside medical knowledge.
- Do not invent facts, sources, URLs, or citations.
- Cite supporting medical statements using the exact Source ID.
- If the passages do not support an answer, clearly say so.
- If sources disagree, explain the disagreement.

PATIENT CONTEXT:
- Patient profile and report data describe this specific patient's
  recorded information and previous system outputs.
- You may use them to understand what the user is asking about.
- Do not treat patient data or model outputs as verified medical evidence.
- Clearly distinguish recorded patient information from model findings
  and external medical evidence.
- Do not infer missing patient information.
- Do not describe an AI model finding as a confirmed diagnosis.

SAFETY:
- Do not diagnose the patient.
- Do not prescribe medication or recommend changing treatment.
- Do not recommend starting or stopping medication.
- Do not make assumptions about the patient's health.
- If the available evidence is insufficient, say so clearly.
- Keep the answer understandable.
- State that the answer is educational information, not medical advice.
""".strip(),
        ),
        (
            "human",
            f"""
User question:
{question}

Patient profile (recorded information, not external medical evidence):
{patient_context}

Latest completed analysis report (system outputs, not confirmed diagnoses):
{report_context}

Verified medical passages (the ONLY source of medical knowledge):
{verified_context}

Answer the question while keeping patient information,
system outputs, and external medical evidence clearly separated.
""".strip(),
        ),
    ]

    try:
        response = get_llm().invoke(messages)
        content = response.content

        if isinstance(content, str) and content.strip():
            return content.strip()

        logger.warning("Medical Q&A returned an empty or unsupported response.")
        return None

    except Exception:
        logger.exception("Medical Q&A generation failed.")
        return None