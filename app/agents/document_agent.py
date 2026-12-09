
import time
from pathlib import Path

from app.documents.pdf_extractor import extract_pdf
from app.documents.information_extractor import extract_medical_information

from shared.schemas import (
    AgentOutput,
    AgentStatus,
    SourceReference,
)


def run_document_agent(document_paths: list[str]) -> AgentOutput:
    start_time = time.perf_counter()

    documents = []
    sources = []
    errors = []

    for pdf_path in document_paths:
        try:
            document = extract_pdf(pdf_path)

            document = extract_medical_information(document)

            documents.append(document.model_dump(mode="json"))

            for page in document.pages:
                if page.text.strip():
                    sources.append(
                        SourceReference(
                            source_type="document",
                            source_id=document.document_id,
                            page_number=page.page_number,
                            excerpt=page.text[:300],
                        )
                    )

        except Exception as error:
            errors.append(
                f"{Path(pdf_path).name}: {str(error)}"
            )

    execution_time = time.perf_counter() - start_time

    if documents and not errors:
        status = AgentStatus.COMPLETED
    elif documents and errors:
        status = AgentStatus.COMPLETED
    else:
        status = AgentStatus.FAILED

    return AgentOutput(
        agent_name="document_agent",
        status=status,
        result={
            "documents": documents,
            "total_documents": len(documents),
            "failed_documents": errors,
        },
        sources=sources,
        error="; ".join(errors) if errors else None,
        execution_time_seconds=execution_time,
    )
