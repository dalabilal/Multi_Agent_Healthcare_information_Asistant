
import math

from app.cv.inference import predict_xray
from app.cv.model import model
from shared.schemas import XRayResult


IMAGE_PATH = "data/samples/sample/images/00000013_005.png"


def test_predict_xray_returns_xray_result():
    results = predict_xray(IMAGE_PATH)

    assert isinstance(results, XRayResult)


def test_predict_xray_returns_18_predictions():
    results = predict_xray(IMAGE_PATH)

    assert len(results.labels) == 18


def test_prediction_labels_match_model():
    results = predict_xray(IMAGE_PATH)

    labels = [item.label for item in results.labels]

    assert labels == model.pathologies


def test_prediction_scores_are_valid():
    results = predict_xray(IMAGE_PATH)

    for item in results.labels:
        assert isinstance(item.score, float)
        assert math.isfinite(item.score)
        assert 0 <= item.score <= 1


def test_prediction_contains_model_metadata():
    results = predict_xray(IMAGE_PATH)

    assert results.model_name == "DenseNet121"
    assert results.model_version == "densenet121-res224-all"
    assert results.image_id == "00000013_005.png"


def test_prediction_status_and_limitations():
    results = predict_xray(IMAGE_PATH)

    assert results.status.value == "completed"
    assert results.predicted_label is None

    assert any(
        "not confirmed medical diagnoses" in item
        for item in results.limitations
    )

    assert any(
        "not calibrated clinical probabilities" in item
        for item in results.limitations
    )

    assert any(
        "low score does not rule one out" in item
        for item in results.limitations
    )

    assert any(
        "qualified healthcare professional" in item
        for item in results.limitations
    )
