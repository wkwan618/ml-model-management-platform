#!/usr/bin/env python3
"""
Test any chart image directly with the model
"""
import torch
import torch.nn as nn
from PIL import Image
import torchvision.transforms as transforms
import sys
import os

# Import model architecture
try:
    from models import Model20d
except ImportError:
    print("Could not import models")
    sys.exit(1)

def binarize(tensor, threshold=0.05):
    """Apply binarization exactly as in user's transformOneImage"""
    return torch.where(tensor > threshold, torch.tensor(255.0), torch.tensor(0.0))

def test_chart_image(chart_path, model_path):
    """Test chart image with model"""
    print(f"Testing: {chart_path}")
    
    # Load image
    image = Image.open(chart_path).convert('RGB')
    print(f"Image size: {image.size}")
    
    # Resize to 64x60 for 20-day model
    try:
        image = image.resize((64, 60), Image.LANCZOS)
    except AttributeError:
        image = image.resize((64, 60), Image.Resampling.LANCZOS)
    
    # Convert to tensor and binarize
    transform = transforms.ToTensor()
    tensor = transform(image)
    tensor = binarize(tensor, threshold=0.05)
    tensor = tensor.unsqueeze(0)
    
    print(f"Tensor shape: {tensor.shape}")
    print(f"Unique values: {torch.unique(tensor)}")
    
    # Load model
    model = Model20d()
    checkpoint = torch.load(model_path, map_location='cpu', weights_only=False)
    if 'model_state_dict' in checkpoint:
        model.load_state_dict(checkpoint['model_state_dict'])
    else:
        model.load_state_dict(checkpoint)
    model.eval()
    
    # Predict
    with torch.no_grad():
        output = model(tensor)
        probabilities = torch.softmax(output, dim=1)
        
        # FIXED: Match user's exact probability ordering
        up_prob = probabilities[0][0].item()    # Index 0 = Up
        down_prob = probabilities[0][1].item()  # Index 1 = Down
        prediction = "Up" if up_prob > down_prob else "Down"
        
        print(f"Prediction: {prediction}")
        print(f"Up: {up_prob:.4f}, Down: {down_prob:.4f}")
        
        return prediction, up_prob, down_prob

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python test_chart.py <chart_path> <model_path>")
        sys.exit(1)
    
    chart_path = sys.argv[1]
    model_path = sys.argv[2]
    
    if os.path.exists(chart_path) and os.path.exists(model_path):
        test_chart_image(chart_path, model_path)
    else:
        print(f"Chart: {os.path.exists(chart_path)}")
        print(f"Model: {os.path.exists(model_path)}")