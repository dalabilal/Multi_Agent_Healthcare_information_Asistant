import time

from app.cv.inference import predict_xray
from shared.schemas import AgentOutput, AgentStatus


def run_xray_agent(
    image_path: str,
    file_id: str | None = None,
    filename: str | None = None,
    artifact_dir: str | None = None,
) -> AgentOutput:
    """Run the X-ray analysis agent on a chest X-ray image."""

    start_time = time.perf_counter()

    try:
        xray_result = predict_xray(
            image_path, file_id=file_id, filename=filename, artifact_dir=artifact_dir
        )

        execution_time = time.perf_counter() - start_time

        return AgentOutput(
            agent_name="xray_agent",
            status=AgentStatus.COMPLETED,
            result=xray_result.model_dump(mode="json"),
            execution_time_seconds=execution_time,
        )

    except Exception as error:
        execution_time = time.perf_counter() - start_time

        return AgentOutput(
            agent_name="xray_agent",
            status=AgentStatus.FAILED,
            error=str(error),
            execution_time_seconds=execution_time,
        )
