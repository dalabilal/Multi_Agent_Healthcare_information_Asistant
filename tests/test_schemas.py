
from shared.schemas import (
    XRayResult,
    XRayLabelScore,
    AgentStatus,
)

def test_xray_result_schema():
    result = XRayResult(
        image_id="sample-001",
        model_name="DenseNet121",
        model_version="densenet121-res224-all",
        labels=[
            XRayLabelScore(
                label="Pneumonia",
                score=0.7399
            )
        ],
        predicted_label="Pneumonia",
        status=AgentStatus.COMPLETED,
    )

    assert result.image_id == "sample-001"
    assert len(result.labels) == 1
    assert result.labels[0].score == 0.7399


def test_xray_score_rejects_invalid_value():
    import pytest

    with pytest.raises(ValueError):
        XRayLabelScore(
            label="Pneumonia",
            score=1.5
        )
