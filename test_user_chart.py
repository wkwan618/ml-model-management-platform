#!/usr/bin/env python3
"""
Test the user's provided chart image directly with the model
"""
import torch
import torch.nn as nn
from PIL import Image
import torchvision.transforms as transforms
import numpy as np
import sys
import os

# Add server/ml to path for imports
sys.path.append(os.path.join(os.path.dirname(__file__), 'server', 'ml'))

from models import Model20d

def binarize(tensor, threshold=0.05):
    """Apply binarization exactly as in user's transformOneImage"""
    return torch.where(tensor > threshold, torch.tensor(255.0), torch.tensor(0.0))

def test_user_chart(chart_path, model_path, lookback_days=20):
    """
    Test user's chart image with their model
    """
    print(f"Testing chart: {chart_path}")
    print(f"Model: {model_path}")
    print(f"Lookback days: {lookback_days}")
    
    # Load and preprocess the image using user's exact transformOneImage logic
    try:
        # Load image
        image = Image.open(chart_path).convert('RGB')
        print(f"Original image size: {image.size}")
        
        # Get target dimensions based on lookback days
        if lookback_days == 5:
            target_size = (32, 15)
        elif lookback_days == 20:
            target_size = (64, 60)
        elif lookback_days == 60:
            target_size = (96, 180)
        else:
            target_size = (64, 60)  # default
            
        print(f"Target size for {lookback_days} days: {target_size}")
        
        # Resize image
        image = image.resize(target_size, Image.LANCZOS)
        print(f"Resized to: {image.size}")
        
        # Convert to tensor
        transform = transforms.ToTensor()
        tensor = transform(image)
        print(f"Tensor shape after ToTensor: {tensor.shape}")
        
        # Apply binarization with threshold 0.05
        tensor = binarize(tensor, threshold=0.05)
        print(f"Applied binarization with threshold 0.05")
        print(f"Unique values after binarization: {torch.unique(tensor)}")
        
        # Add batch dimension
        tensor = tensor.unsqueeze(0)
        print(f"Final tensor shape: {tensor.shape}")
        
        # Load the model
        print(f"\nLoading model from: {model_path}")
        
        # Initialize model architecture
        model = Model20d()
        
        # Load the trained weights
        checkpoint = torch.load(model_path, map_location='cpu')
        if 'model_state_dict' in checkpoint:
            model.load_state_dict(checkpoint['model_state_dict'])
        else:
            model.load_state_dict(checkpoint)
            
        model.eval()
        print("Model loaded successfully")
        
        # Make prediction
        with torch.no_grad():
            output = model(tensor)
            probabilities = torch.softmax(output, dim=1)
            
            up_prob = probabilities[0][1].item()
            down_prob = probabilities[0][0].item()
            
            prediction = "Up" if up_prob > down_prob else "Down"
            confidence = max(up_prob, down_prob)
            is_high_confidence = confidence > 0.6
            
            print(f"\nPrediction Results:")
            print(f"Raw output: {output}")
            print(f"Probabilities: {probabilities}")
            print(f"Prediction: {prediction}")
            print(f"Up probability: {up_prob:.6f}")
            print(f"Down probability: {down_prob:.6f}")
            print(f"Confidence: {confidence:.6f}")
            print(f"High confidence: {is_high_confidence}")
            
            return {
                'prediction': prediction,
                'up_probability': up_prob,
                'down_probability': down_prob,
                'confidence': confidence,
                'is_high_confidence': is_high_confidence
            }
            
    except Exception as e:
        print(f"Error testing chart: {str(e)}")
        import traceback
        traceback.print_exc()
        return None

if __name__ == "__main__":
    chart_path = "attached_assets/U_2025-02-13_2025-03-13_2025-03-13_1751526929379.png"
    model_path = "uploads/cnn20250627_20_5_mix-13.pth"
    
    if os.path.exists(chart_path) and os.path.exists(model_path):
        result = test_user_chart(chart_path, model_path, lookback_days=20)
        print(f"\nFinal result: {result}")
    else:
        print(f"Chart file exists: {os.path.exists(chart_path)}")
        print(f"Model file exists: {os.path.exists(model_path)}")