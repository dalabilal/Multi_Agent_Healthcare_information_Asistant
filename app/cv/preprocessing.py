
import torch
import torchxrayvision as xrv
from PIL import Image


def preprocess_xray(image_path):
    """Load and preprocess a chest X-ray image."""

    # Detect DICOM files using their standard signature.
    with open(image_path, "rb") as file:
        header = file.read(132)

    is_dicom = (
        len(header) >= 132
        and header[128:132] == b"DICM"
    )

    # Validate regular image files before passing them to XRV.
    # DICOM files are handled directly by XRV.
    if not is_dicom:
        with Image.open(image_path) as image:
            image.verify()

    # Load the X-ray and normalize pixel values.
    image = xrv.utils.load_image(image_path)

    # Crop the image to its center.
    image = xrv.datasets.XRayCenterCrop()(image)

    # Resize the image to 224x224.
    image = xrv.datasets.XRayResizer(224)(image)

    # Convert NumPy array to PyTorch tensor.
    image_tensor = torch.tensor(image, dtype=torch.float32)

    # Add batch dimension.
    return image_tensor.unsqueeze(0)
