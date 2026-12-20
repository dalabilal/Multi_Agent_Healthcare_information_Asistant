import logging

from pydantic import ValidationError

from app.config import settings
from app.schemas.analysis import MedicalQAOutput
from app.schemas.knowledge import RetrievedPassage
from app.services.llm_polisher import get_llm
from app.services.medical_qa_cache import (
    build_cache_key,
    cache_answer,
    get_cached_answer,
)

logger = logging.getLogger(__name__)


def generate_medical_answer(
    question: str,
    passages: list[RetrievedPassage],
    patient_context: str | None = None,
    report_context: str | None = None,
) -> MedicalQAOutput | None:
    """
    Generate a structured medical answer grounded in verified passages.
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

    cache_key = build_cache_key(
        question=question,
        passages=passages,
        patient_context=patient_context,
        report_context=report_context,
    )

    cached_answer = get_cached_answer(cache_key)

    if cached_answer is not None:
        try:
            return MedicalQAOutput.model_validate(cached_answer)
        except ValidationError:
            logger.warning("Ignoring invalid cached Medical Q&A answer.")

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

    patient_context = (
        patient_context or "No patient profile was provided."
    )
    report_context = (
        report_context or "No completed analysis report was found."
    )

    messages = [
        (
            "system",
            """
You are a careful medical information assistant.

Return a structured response with these fields:
- answer: A clear answer in Markdown.
- information_sources: Categories of information actually used.
- cited_source_ids: Exact source IDs supporting medical statements.
- limitations: Important limitations or missing information.

MEDICAL EVIDENCE:
- Use ONLY the verified medical passages for medical knowledge.
- Do not use outside medical knowledge.
- Do not invent facts, sources, URLs, or citations.
- Cite supporting medical statements using the exact Source ID.
- If passages do not support an answer, clearly say so.
- If sources disagree, explain the disagreement.

PATIENT CONTEXT:
- Patient profile and report data describe recorded information.
- They are not external medical evidence.
- Clearly distinguish patient records from model findings and medical evidence.
- Do not infer missing patient information.
- Never describe an AI model finding as a confirmed diagnosis.

SAFETY:
- Do not diagnose the patient.
- Do not prescribe medication or recommend treatment changes.
- Do not recommend starting or stopping medication.
- Do not make assumptions about the patient's health.
- If evidence is insufficient, say so clearly.
- Keep the answer understandable.
- State that the answer is educational information, not medical advice.

Do not include a source ID in cited_source_ids unless it exists
in the supplied verified passages.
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

Keep patient information, system outputs, and external medical
evidence clearly separated.
""".strip(),
        ),
    ]

    try:
        structured_llm = get_llm().with_structured_output(
            MedicalQAOutput,
            method="function_calling",
        )

        response = structured_llm.invoke(messages)
        output = MedicalQAOutput.model_validate(response)

        valid_source_ids = {
            passage.source_id for passage in passages
        }

        output.cited_source_ids = [
            source_id
            for source_id in output.cited_source_ids
            if source_id in valid_source_ids
        ]

        cache_answer(
            cache_key,
            output.model_dump(mode="json"),
        )

        return output

    except Exception:
        logger.exception("Medical Q&A generation failed.")
        return None