import time

from app.rag import retriever
from shared.schemas import (
    AgentOutput,
    AgentStatus,
    SourceReference,
    SourceType,
)


def run_medical_knowledge_agent(question: str, k: int = 3) -> AgentOutput:
    """Retrieve knowledge base passages for a question; never invent sources."""
    start_time = time.perf_counter()

    try:
        passages = retriever.retrieve_passages(question, k=k)
    except Exception as error:
        return AgentOutput(
            agent_name="medical_knowledge_agent",
            status=AgentStatus.FAILED,
            error=str(error),
            execution_time_seconds=time.perf_counter() - start_time,
        )

    return AgentOutput(
        agent_name="medical_knowledge_agent",
        status=AgentStatus.COMPLETED,
        result={
            "question": question,
            "passages": [passage.model_dump() for passage in passages],
        },
        sources=[
            SourceReference(
                source_type=SourceType.MEDICAL_KNOWLEDGE,
                source_id=passage.source_id,
                excerpt=passage.text[:300],
            )
            for passage in passages
        ],
        execution_time_seconds=time.perf_counter() - start_time,
    )
