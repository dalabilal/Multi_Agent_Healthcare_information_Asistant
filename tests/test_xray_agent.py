from pathlib import Path

from app.agents.xray_agent import run_xray_agent
from shared.schemas import AgentOutput, AgentStatus


from tests.sample_image import sample_image_path

IMAGE_PATH = sample_image_path()


def test_xray_agent_returns_agent_output():
    result = run_xray_agent(IMAGE_PATH)

    assert isinstance(result, AgentOutput)


def test_xray_agent_completes_successfully():
    result = run_xray_agent(IMAGE_PATH)

    assert result.status == AgentStatus.COMPLETED
    assert result.agent_name == "xray_agent"


def test_xray_agent_returns_18_predictions():
    result = run_xray_agent(IMAGE_PATH)

    assert len(result.result["labels"]) == 18


def test_xray_agent_includes_execution_time():
    result = run_xray_agent(IMAGE_PATH)

    assert result.execution_time_seconds is not None
    assert result.execution_time_seconds >= 0


def test_xray_agent_handles_invalid_image_path():
    result = run_xray_agent("invalid_image.png")

    assert result.status == AgentStatus.FAILED
    assert result.error is not None
