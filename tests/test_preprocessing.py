import torch
import pytest
from app.cv.preprocessing import preprocess_xray


def test_preprocess_xray():
    from tests.sample_image import sample_image_path

    image_path = sample_image_path()

    image_tensor = preprocess_xray(image_path)

    assert image_tensor.shape == (1, 1, 224, 224)
    assert image_tensor.dtype == torch.float32
    assert image_tensor.min().item() >= -1024
    assert image_tensor.max().item() <= 1024

def test_preprocess_xray_with_corrupt_image(tmp_path):
    corrupt_image = tmp_path / "corrupt.png"
    corrupt_image.write_text("This is not a valid image")

    with pytest.raises(OSError):
       preprocess_xray(str(corrupt_image))
