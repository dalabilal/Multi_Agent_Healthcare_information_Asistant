
from pathlib import Path

import torch

from app.cv.model import model, DEVICE
from app.cv.preprocessing import preprocess_xray
from shared.schemas import XRayResult, XRayLabelScore


XRAY_LIMITATIONS = [
    "Model scores are not confirmed medical diagnoses.",
    "Model scores are not calibrated clinical probabilities.",
    "A high score does not confirm a disease, and a low score does not rule one out.",
    "This model is intended for chest X-ray images only.",
    "Prediction quality may be affected by image quality and acquisition conditions.",
    "Results must be interpreted by a qualified healthcare professional.",
    "This model does not replace clinical examination or professional medical judgment.",
]


def predict_xray(image_path: str) -> XRayResult:
    """Run chest X-ray inference and return a structured result."""

    image_tensor = preprocess_xray(image_path)
    image_tensor = image_tensor.to(DEVICE)

    with torch.no_grad():
        predictions = model(image_tensor)

    predictions = predictions[0].cpu().numpy()

    labels = [
        XRayLabelScore(
            label=pathology,
            score=float(score)
        )
        for pathology, score in zip(model.pathologies, predictions)
    ]

    return XRayResult(
        image_id=Path(image_path).name,
        model_name="DenseNet121",
        model_version="densenet121-res224-all",
        labels=labels,
        limitations=XRAY_LIMITATIONS.copy()
    )
