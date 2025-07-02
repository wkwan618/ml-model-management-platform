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
        
        print(f"DEBUG: Original image size: {image.size}", file=sys.stderr)
        
        # Resize based on lookback days (matching user's model expectations)
        if lookback_days == 5:
            # Model expects 15360 features: 128 channels * 2 height * 60 width = 15360
            # Working backwards: input needs to be 8x60 to get 2x60 after two MaxPool2d((2,1))
            target_size = (60, 8)  # (width, height)
        elif lookback_days == 20:
            # Model20d expects exactly (64, 60) as per line 78: x.reshape(-1,1,64,60)
            target_size = (60, 64)
        else:
            # Default size
            target_size = (60, 8)
        
        print(f"DEBUG: Target size for {lookback_days} days: {target_size}", file=sys.stderr)
        
        image = image.resize(target_size, Image.Resampling.LANCZOS)
        
        # Convert to numpy array and normalize
        image_array = np.array(image).astype(np.float32)
        image_array = image_array / 255.0  # Normalize to [0, 1]
        
        # Debug: Check pixel value statistics
        print(f"DEBUG: Image array shape: {image_array.shape}", file=sys.stderr)
        print(f"DEBUG: Min pixel value: {image_array.min():.4f}", file=sys.stderr)
        print(f"DEBUG: Max pixel value: {image_array.max():.4f}", file=sys.stderr)
        print(f"DEBUG: Mean pixel value: {image_array.mean():.4f}", file=sys.stderr)
        print(f"DEBUG: Std pixel value: {image_array.std():.4f}", file=sys.stderr)
        
        # Add channel dimension and convert to tensor
        # Shape: (1, height, width) for single channel grayscale
        tensor = torch.from_numpy(image_array).unsqueeze(0)
        
        print(f"DEBUG: Final tensor shape: {tensor.shape}", file=sys.stderr)
        print(f"DEBUG: Tensor min/max: {tensor.min():.4f}/{tensor.max():.4f}", file=sys.stderr)
        
        # Calculate unique hash of tensor to verify inputs are actually different
        import hashlib
        tensor_bytes = tensor.numpy().tobytes()
        tensor_hash = hashlib.md5(tensor_bytes).hexdigest()[:12]
        print(f"DEBUG: Tensor hash (first 12 chars): {tensor_hash}", file=sys.stderr)
        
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
            print(f"DEBUG: Input tensor shape before model: {input_tensor.shape}", file=sys.stderr)
            print(f"DEBUG: Input tensor min/max before model: {input_tensor.min():.4f}/{input_tensor.max():.4f}", file=sys.stderr)
            
            outputs = model(input_tensor)
            print(f"DEBUG: Model outputs: {outputs}", file=sys.stderr)
            print(f"DEBUG: Model outputs shape: {outputs.shape}", file=sys.stderr)
            
            # Apply softmax to get probabilities
            probabilities = torch.softmax(outputs, dim=1)
            print(f"DEBUG: Softmax probabilities: {probabilities}", file=sys.stderr)
            
            up_probability = probabilities[0][0].item()
            down_probability = probabilities[0][1].item()
            
            print(f"DEBUG: Final probabilities - Up: {up_probability:.6f}, Down: {down_probability:.6f}", file=sys.stderr)
            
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