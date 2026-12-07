
import torch
import torchxrayvision as xrv


def preprocess_xray(image_path):
    """Load and preprocess a chest X-ray image."""

    # Load the X-ray and normalize pixel values
    image = xrv.utils.load_image(image_path)

    # Crop the image to its center
    image = xrv.datasets.XRayCenterCrop()(image)

    # Resize the image to 224x224
    image = xrv.datasets.XRayResizer(224)(image)

    # Convert NumPy array to PyTorch tensor
    image_tensor = torch.tensor(image, dtype=torch.float32)

    # Add batch dimension
    return image_tensor.unsqueeze(0)
