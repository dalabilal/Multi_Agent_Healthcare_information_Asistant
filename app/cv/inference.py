import time
from pathlib import Path

import torch

from app.cv.model import model, DEVICE
from app.cv.preprocessing import preprocess_xray_with_trace
from shared.schemas import (
    PipelineStage,
    XRayExplainability,
    XRayLabelScore,
    XRayResult,
)


XRAY_LIMITATIONS = [
    "Model scores are not confirmed medical diagnoses.",
    "Model scores are not calibrated clinical probabilities.",
    "A high score does not confirm a disease, and a low score does not rule one out.",
    "This model is intended for chest X-ray images only.",
    "Prediction quality may be affected by image quality and acquisition conditions.",
    "Results must be interpreted by a qualified healthcare professional.",
    "This model does not replace clinical examination or professional medical judgment.",
]


def _validation_stage(image_path: str) -> PipelineStage:
    """Describe the image as it really is (format, size, quality)."""
    from PIL import Image, ImageStat

    started = time.perf_counter()
    try:
        with Image.open(image_path) as image:
            width, height = image.size
            details = {"format": image.format, "mode": image.mode,
                       "width": width, "height": height}
            stddev = float(ImageStat.Stat(image.convert("L")).stddev[0])
    except Exception as error:  # not an ordinary image (e.g. DICOM)
        return PipelineStage(
            key="validation", title="Image validation", status="completed",
            duration_seconds=time.perf_counter() - started,
            message=f"Not a standard image file ({type(error).__name__}); "
                    "validated by the preprocessing step instead.",
        )

    limitations = []
    if min(width, height) < 224:
        limitations.append(f"Low resolution ({width}x{height}px) - upscaled to 224x224.")
    if stddev < 12:
        limitations.append("Very low contrast.")
    details["contrast_stddev"] = round(stddev, 2)
    details["quality_limitations"] = limitations
    return PipelineStage(
        key="validation", title="Image validation", status="completed",
        duration_seconds=time.perf_counter() - started,
        message="Valid image." + (" Limitations detected." if limitations else ""),
        details=details,
    )


def predict_xray(
    image_path: str,
    file_id: str | None = None,
    filename: str | None = None,
    artifact_dir: str | None = None,
) -> XRayResult:
    """Run chest X-ray inference and return a structured result.

    ``pipeline`` records each stage with its true outcome. Grad-CAM images
    are produced only when ``artifact_dir`` is given.
    """
    path = Path(image_path)
    pipeline: list[PipelineStage] = [
        PipelineStage(
            key="upload", title="Image upload", status="completed",
            message="Image received.",
            details={"filename": filename or path.name,
                     "size_bytes": path.stat().st_size},
        ),
        _validation_stage(image_path),
    ]

    started = time.perf_counter()
    image_tensor, steps = preprocess_xray_with_trace(image_path)
    pipeline.append(PipelineStage(
        key="preprocessing", title="Preprocessing", status="completed",
        duration_seconds=time.perf_counter() - started,
        message="All listed steps were executed.", details={"steps": steps},
    ))
    image_tensor = image_tensor.to(DEVICE)

    started = time.perf_counter()
    with torch.no_grad():
        predictions = model(image_tensor)
    elapsed = time.perf_counter() - started

    predictions = predictions[0].cpu().numpy()

    labels = [
        XRayLabelScore(label=pathology, score=float(score))
        for pathology, score in zip(model.pathologies, predictions)
    ]
    top = sorted(labels, key=lambda item: item.score, reverse=True)[:5]
    pipeline.append(PipelineStage(
        key="inference", title="Model inference", status="completed",
        duration_seconds=elapsed,
        message="Scores are model outputs, not diagnoses or calibrated probabilities.",
        details={
            "model_name": "DenseNet121", "model_version": "densenet121-res224-all",
            "device": str(DEVICE),
            "top_scores": [{"label": t.label, "score": t.score} for t in top],
        },
    ))

    explainability = None
    if artifact_dir is None:
        pipeline.append(PipelineStage(
            key="gradcam", title="Grad-CAM explainability", status="skipped",
            message="No storage location was provided, so no heatmap was produced.",
        ))
    else:
        from app.cv.gradcam_artifacts import create_gradcam_artifacts

        started = time.perf_counter()
        try:
            explainability = create_gradcam_artifacts(
                image_path, top[0].label, artifact_dir, file_id or path.stem
            )
            pipeline.append(PipelineStage(
                key="gradcam", title="Grad-CAM explainability", status="completed",
                duration_seconds=time.perf_counter() - started,
                message=f"Heatmap generated for the top-scoring label '{top[0].label}'.",
                details={"target_layer": explainability.target_layer,
                         "target_label": top[0].label},
            ))
        except Exception as error:
            explainability = XRayExplainability(
                status="failed", target_label=top[0].label,
                message=f"Grad-CAM failed: {type(error).__name__}: {error}",
            )
            pipeline.append(PipelineStage(
                key="gradcam", title="Grad-CAM explainability", status="failed",
                duration_seconds=time.perf_counter() - started,
                message=explainability.message,
            ))

    pipeline.append(PipelineStage(
        key="final", title="Final X-ray results", status="completed",
        message="Analysis finished."
                + (" Grad-CAM unavailable." if pipeline[-1].status != "completed" else ""),
        details={"top_findings": [t.label for t in top[:3]]},
    ))

    return XRayResult(
        image_id=Path(image_path).name,
        model_name="DenseNet121",
        model_version="densenet121-res224-all",
        labels=labels,
        limitations=XRAY_LIMITATIONS.copy(),
        file_id=file_id,
        filename=filename,
        pipeline=pipeline,
        explainability=explainability,
    )
