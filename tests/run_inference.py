
from app.cv.inference import predict_xray

# Sample X-ray image
image_path = "data/samples/sample/images/00000013_005.png"

# Run inference
results = predict_xray(image_path)

# Display predictions
print("\nX-ray Prediction Results")
print("-" * 40)

for pathology, score in results.items():
    print(f"{pathology}: {score:.4f}")

print("-" * 40)
print("Total predictions:", len(results))
