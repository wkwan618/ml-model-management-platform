"""
Real ML prediction integration using user's actual model architectures
"""
import torch
import numpy as np
from PIL import Image
import os
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from models import Model, Model20d

def transform_chart_image(image_path: str, lookback_days: int) -> torch.Tensor:
    """
    Transform chart image into tensor format expected by the models
    Based on user's transformOneImage function requirements
    """
    try:
        # Load and preprocess image
        image = Image.open(image_path).convert('L')  # Convert to grayscale
        
        # Resize based on lookback days (matching user's model expectations)
        if lookback_days == 5:
            # Model expects input shape [N, 1, 8, 60]
            target_size = (60, 8)  # (width, height)
            image = image.resize(target_size, Image.Resampling.LANCZOS)
            image_array = np.array(image).astype(np.float32) / 255.0
            # Shape: [1, 1, 8, 60] for Model
            tensor = torch.from_numpy(image_array).unsqueeze(0).unsqueeze(0)
        elif lookback_days == 20:
            # Model20d expects input shape [N, 64, 60] - no channel dimension!
            target_size = (60, 64)  # (width, height)
            image = image.resize(target_size, Image.Resampling.LANCZOS)
            image_array = np.array(image).astype(np.float32) / 255.0
            # Shape: [1, 64, 60] for Model20d
            tensor = torch.from_numpy(image_array).unsqueeze(0)
        else:
            # Default to 5-day format
            target_size = (60, 8)
            image = image.resize(target_size, Image.Resampling.LANCZOS)
            image_array = np.array(image).astype(np.float32) / 255.0
            tensor = torch.from_numpy(image_array).unsqueeze(0).unsqueeze(0)
        
        return tensor
        
    except Exception as e:
        raise Exception(f"Failed to transform chart image: {str(e)}")

def predict_with_model(chart_path: str, lookback_days: int, model_file_path: str) -> dict:
    """
    Make prediction using user's actual model architecture
    """
    try:
        # Transform the chart image
        input_tensor = transform_chart_image(chart_path, lookback_days)
        
        # Add batch dimension: (1, 1, height, width)
        input_tensor = input_tensor.unsqueeze(0)
        
        # Load appropriate model architecture
        if lookback_days == 5:
            model = Model()
        elif lookback_days == 20:
            model = Model20d()
        else:
            raise Exception(f"No model architecture defined for {lookback_days} days")
        
        # Load model weights
        if os.path.exists(model_file_path):
            checkpoint = torch.load(model_file_path, map_location=torch.device('cpu'))
            
            # Handle different checkpoint formats
            if 'model_state_dict' in checkpoint:
                model.load_state_dict(checkpoint['model_state_dict'])
            else:
                model.load_state_dict(checkpoint)
        else:
            raise Exception(f"Model file not found: {model_file_path}")
        
        model.eval()
        
        # Make prediction
        with torch.no_grad():
            outputs = model(input_tensor)
            
            # Apply softmax to get probabilities
            probabilities = torch.softmax(outputs, dim=1)
            up_probability = probabilities[0][0].item()
            down_probability = probabilities[0][1].item()
            
            prediction = "Up" if up_probability > down_probability else "Down"
            confidence = max(up_probability, down_probability)
        
        return {
            "prediction": prediction,
            "up_probability": up_probability,
            "down_probability": down_probability,
            "confidence": confidence,
            "model_type": f"{lookback_days}day",
            "is_high_confidence": confidence >= 0.58  # User's threshold from guess_with_model
        }
        
    except Exception as e:
        raise Exception(f"Prediction failed: {str(e)}")

def get_main_model_path(lookback_days: int) -> str:
    """
    Get the path to the main model file for the given lookback period
    This should be updated to use the actual database lookup
    """
    # For now, return expected path - this will be integrated with database
    model_filename = f"main_model_{lookback_days}day.pth"
    return os.path.join("uploads", model_filename)