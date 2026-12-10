import torch
import torch.nn.functional as F

from app.cv.model import model, DEVICE
from app.cv.preprocessing import preprocess_xray


def generate_gradcam(image_path: str, target_label: str):
    """Generate a Grad-CAM heatmap for a selected X-ray pathology."""

    if target_label not in model.pathologies:
        raise ValueError(
            f"Unknown pathology: {target_label}. "
            "Choose a label from model.pathologies."
        )

    target_index = model.pathologies.index(target_label)
    target_layer = model.features.denseblock4

    activations = {}

    def forward_hook(module, inputs, output):
        activations["features"] = output
        output.register_hook(
            lambda gradient: activations.__setitem__(
                "gradients", gradient
            )
        )

    handle = target_layer.register_forward_hook(forward_hook)

    try:
        image_tensor = preprocess_xray(image_path).to(DEVICE)

        model.zero_grad(set_to_none=True)

        predictions = model(image_tensor)
        target_score = predictions[0, target_index]
        target_score.backward()

        features = activations["features"]
        gradients = activations["gradients"]

        weights = gradients.mean(dim=(2, 3), keepdim=True)

        heatmap = torch.sum(weights * features, dim=1)
        heatmap = torch.relu(heatmap).unsqueeze(1)

        min_value = heatmap.min()
        max_value = heatmap.max()

        if max_value > min_value:
            heatmap = (heatmap - min_value) / (
                max_value - min_value
            )
        else:
            heatmap = torch.zeros_like(heatmap)

        heatmap = F.interpolate(
            heatmap,
            size=image_tensor.shape[-2:],
            mode="bilinear",
            align_corners=False,
        )

        return heatmap.squeeze().detach().cpu().numpy()

    finally:
        handle.remove()
        model.zero_grad(set_to_none=True)
