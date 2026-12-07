import torch
from app.cv.preprocessing import preprocess_xray


def test_preprocess_xray():
    image_path = "data/samples/sample/images/00000013_005.png"

    image_tensor = preprocess_xray(image_path)

    assert image_tensor.shape == (1, 1, 224, 224)
    assert image_tensor.dtype == torch.float32
    assert image_tensor.min().item() >= -1024
    assert image_tensor.max().item() <= 1024