
import numpy as np
import pytest

from app.cv.explainability import generate_gradcam


IMAGE_PATH = "data/samples/sample/images/00000013_005.png"


def test_generate_gradcam_returns_valid_heatmap():
    heatmap = generate_gradcam(IMAGE_PATH, "Pneumonia")

    assert heatmap.ndim == 2
    assert heatmap.shape == (224, 224)
    assert np.isfinite(heatmap).all()
    assert heatmap.min() >= 0
    assert heatmap.max() <= 1
    assert heatmap.max() > 0


def test_generate_gradcam_changes_with_target_label():
    pneumonia_map = generate_gradcam(IMAGE_PATH, "Pneumonia")
    effusion_map = generate_gradcam(IMAGE_PATH, "Effusion")

    assert not np.allclose(pneumonia_map, effusion_map)


def test_generate_gradcam_rejects_unknown_label():
    with pytest.raises(ValueError, match="Unknown pathology"):
        generate_gradcam(IMAGE_PATH, "Unknown Disease")
