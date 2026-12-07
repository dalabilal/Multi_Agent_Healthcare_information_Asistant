
import torch
import torchxrayvision as xrv

# Select GPU if available, otherwise use CPU
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# Load the pretrained medical DenseNet121
model = xrv.models.DenseNet(
    weights="densenet121-res224-all"
)

# Move model to the selected device
model = model.to(DEVICE)

# Set model to evaluation mode
model.eval()
