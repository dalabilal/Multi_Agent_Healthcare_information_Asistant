
import matplotlib.pyplot as plt

from app.cv.explainability import generate_gradcam
from app.cv.preprocessing import preprocess_xray


IMAGE_PATH = "data/samples/sample/images/00000013_005.png"
TARGET_LABEL = "Pneumonia"
OUTPUT_PATH = "gradcam_result.png"


def visualize_gradcam():
    # Generate Grad-CAM
    heatmap = generate_gradcam(IMAGE_PATH, TARGET_LABEL)

    print("Heatmap shape:", heatmap.shape)

    # Load preprocessed X-ray
    image_tensor = preprocess_xray(IMAGE_PATH)
    image = image_tensor.squeeze().numpy()

    # Create visualization
    fig, axes = plt.subplots(1, 3, figsize=(15, 5))

    # Original X-ray
    axes[0].imshow(image, cmap="gray")
    axes[0].set_title("Original X-ray")

    # Grad-CAM heatmap
    axes[1].imshow(
        heatmap,
        cmap="jet",
        interpolation="bilinear",
    )
    axes[1].set_title(f"Grad-CAM: {TARGET_LABEL}")

    # X-ray with Grad-CAM overlay
    axes[2].imshow(image, cmap="gray")
    axes[2].imshow(
        heatmap,
        cmap="jet",
        alpha=0.4,
        interpolation="bilinear",
    )
    axes[2].set_title("X-ray + Grad-CAM")

    # Remove axes
    for ax in axes:
        ax.axis("off")

    plt.tight_layout()

    # Save visualization
    plt.savefig(
        OUTPUT_PATH,
        dpi=200,
        bbox_inches="tight",
    )

    print(f"Visualization saved to: {OUTPUT_PATH}")

    plt.show()
    plt.close(fig)


if __name__ == "__main__":
    visualize_gradcam()
