import torch
import torchxrayvision as xrv

# Load a pretrained DenseNet121 model for chest X-rays
model = xrv.models.DenseNet(weights="densenet121-res224-all")

# Set the model to evaluation mode
model.eval()

# Display model information
print("Model loaded successfully!")
print("Number of output labels:", len(model.pathologies))
print("Available labels:")

for label in model.pathologies:
    print("-", label)