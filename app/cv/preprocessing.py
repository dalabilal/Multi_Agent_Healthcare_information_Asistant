import torch
import torchxrayvision as xrv
from PIL import Image


def preprocess_xray_with_trace(image_path):
    """Load and preprocess a chest X-ray, recording the steps actually run.

    The processing is unchanged; the trace only describes what happened so the
    UI can show real steps (never steps that were not executed).
    Returns (tensor of shape [1, 1, 224, 224], list of step dicts).
    """
    steps = []

    # Detect DICOM files using their standard signature.
    with open(image_path, "rb") as file:
        header = file.read(132)

    is_dicom = len(header) >= 132 and header[128:132] == b"DICM"

    # Validate regular image files before passing them to XRV.
    # DICOM files are handled directly by XRV.
    if not is_dicom:
        with Image.open(image_path) as image:
            source_mode, source_size = image.mode, image.size
            image.verify()
        steps.append({
            "key": "verify", "title": "Image integrity check",
            "details": {"mode": source_mode, "width": source_size[0], "height": source_size[1]},
        })
    else:
        source_mode = "DICOM"
        steps.append({"key": "verify", "title": "DICOM header detected", "details": {}})

    # Load the X-ray and normalize pixel values.
    image = xrv.utils.load_image(image_path)
    steps.append({
        "key": "grayscale_normalize",
        "title": "Grayscale conversion and intensity normalization",
        "details": {
            "input_mode": source_mode,
            "output_shape": list(image.shape),
            "value_range": [round(float(image.min()), 1), round(float(image.max()), 1)],
            "note": "torchxrayvision.utils.load_image scales intensities to [-1024, 1024].",
        },
    })

    # Crop the image to its center.
    image = xrv.datasets.XRayCenterCrop()(image)
    steps.append({
        "key": "center_crop", "title": "Center crop to a square",
        "details": {"output_shape": list(image.shape)},
    })

    # Resize the image to 224x224.
    image = xrv.datasets.XRayResizer(224)(image)
    steps.append({
        "key": "resize", "title": "Resize to 224x224",
        "details": {"output_shape": list(image.shape)},
    })

    # Convert NumPy array to PyTorch tensor.
    image_tensor = torch.tensor(image, dtype=torch.float32)
    steps.append({
        "key": "tensor", "title": "Tensor preparation",
        "details": {"dtype": "float32", "shape": list(image_tensor.shape)},
    })

    # Add batch dimension.
    batched = image_tensor.unsqueeze(0)
    steps.append({
        "key": "batch", "title": "Add batch dimension",
        "details": {"shape": list(batched.shape)},
    })
    return batched, steps


def preprocess_xray(image_path):
    """Load and preprocess a chest X-ray image."""
    return preprocess_xray_with_trace(image_path)[0]
