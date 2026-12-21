"""Render the existing Grad-CAM output as images (original, heatmap, overlay)."""

from pathlib import Path

import numpy as np
from matplotlib import colormaps
from PIL import Image

from app.cv.explainability import generate_gradcam
from app.cv.model import model
from app.cv.preprocessing import preprocess_xray
from shared.schemas import XRayArtifact, XRayExplainability

DISPLAY_SIZE = 448  # the model sees 224x224; shown upscaled for clarity


def _to_uint8(tensor) -> np.ndarray:
    array = tensor.squeeze().cpu().numpy().astype("float32")
    low, high = float(array.min()), float(array.max())
    scaled = (array - low) / (high - low) if high > low else np.zeros_like(array)
    return (scaled * 255).astype("uint8")


def create_gradcam_artifacts(
    image_path: str, target_label: str, artifact_dir: str, file_key: str
) -> XRayExplainability:
    """Generate Grad-CAM for ``target_label`` and save three PNG files.

    ``original`` is the image exactly as the model saw it (cropped and resized),
    so it lines up pixel-for-pixel with ``heatmap`` and ``overlay``.
    """
    heatmap = generate_gradcam(image_path, target_label)  # 224x224 in [0, 1]
    base = _to_uint8(preprocess_xray(image_path))

    gray = Image.fromarray(base, "L").resize((DISPLAY_SIZE, DISPLAY_SIZE), Image.BICUBIC)
    heat = np.asarray(
        Image.fromarray((heatmap * 255).astype("uint8"), "L").resize(
            (DISPLAY_SIZE, DISPLAY_SIZE), Image.BICUBIC
        ),
        dtype="float32",
    ) / 255.0

    coloured = (colormaps["jet"](heat)[..., :3] * 255).astype("float32")
    base_rgb = np.stack([np.asarray(gray, dtype="float32")] * 3, axis=-1)
    alpha = (heat[..., None] * 0.55)  # transparent where the model ignored the area
    overlay = base_rgb * (1 - alpha) + coloured * alpha

    out = Path(artifact_dir)
    out.mkdir(parents=True, exist_ok=True)
    names = {
        "original": f"{file_key}_original.png",
        "heatmap": f"{file_key}_heatmap.png",
        "overlay": f"{file_key}_overlay.png",
    }
    gray.convert("RGB").save(out / names["original"])
    Image.fromarray(coloured.astype("uint8")).save(out / names["heatmap"])
    Image.fromarray(overlay.astype("uint8")).save(out / names["overlay"])

    return XRayExplainability(
        method="Grad-CAM",
        target_layer="features.denseblock4",
        target_label=target_label,
        status="completed",
        message="Heatmap computed from the final DenseNet feature block.",
        artifacts=[
            XRayArtifact(kind=kind, name=name, width=DISPLAY_SIZE, height=DISPLAY_SIZE)
            for kind, name in names.items()
        ],
    )
