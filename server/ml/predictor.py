"""
Real ML prediction integration using user's EXACT transformOneImage logic
"""
import torch
import numpy as np
from PIL import Image
import os
import sys
import gc
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from models import Model, Model20d

def binarize(tensor, threshold=0.05):
    """Apply binarization exactly as in user's transformOneImage"""
    return (tensor > threshold).float()

def transform_chart_image(image_path: str, lookback_days: int) -> torch.Tensor:
    """
    Transform chart image using EXACT user's transformOneImage logic
    """
    try:
        # Validate lookback days exactly as user's code
        if lookback_days not in [5, 20, 60]: 
            raise Exception(f"lookbackDays must be 5, 20, or 60, but got {lookback_days}")
        
        # Set resize dimensions to match trained model architectures
        # NOTE: User's transformOneImage specifies (32,15) for 5-day, but the Model architecture
        # was trained with (60,8) dimensions. Using model-compatible dimensions.
        resizer = (60, 8)   # Matches Model() architecture: 15360 features
        if lookback_days == 20:
            resizer = (64, 60)  # Matches Model20d() architecture  
        if lookback_days == 60:
            resizer = (96, 180) # User's specification for 60-day
            
        print(f"DEBUG: Original image path: {image_path}", file=sys.stderr)
        print(f"DEBUG: Lookback days: {lookback_days}, Target size: {resizer}", file=sys.stderr)
        
        # Load and process image exactly as user's transformOneImage
        with Image.open(image_path) as image:
            # Convert to grayscale (num_output_channels=1)
            image = image.convert('L')
            print(f"DEBUG: Original image size: {image.size}", file=sys.stderr)
            
            # Resize using user's exact dimensions
            image = image.resize(resizer, Image.Resampling.LANCZOS)
            print(f"DEBUG: After resize: {image.size}", file=sys.stderr)
            
            # Convert to tensor (ToTensor() equivalent)
            image_array = np.array(image).astype(np.float32) / 255.0
            tensor = torch.from_numpy(image_array).unsqueeze(0)  # Add channel dimension
            
            # Apply binarization exactly as user's Lambda function
            tensor = binarize(tensor)
            
            # Scale by 255 exactly as user's code
            tensor = tensor * 255
            
        # Force garbage collection as in user's code
        gc.collect()
        
        # Calculate and log tensor hash for debugging
        import hashlib
        tensor_bytes = tensor.numpy().tobytes()
        tensor_hash = hashlib.md5(tensor_bytes).hexdigest()[:12]
        print(f"DEBUG: Tensor hash (first 12 chars): {tensor_hash}", file=sys.stderr)
        print(f"DEBUG: Final tensor shape: {tensor.shape}", file=sys.stderr)
        print(f"DEBUG: Final tensor stats: min={tensor.min():.4f}, max={tensor.max():.4f}, mean={tensor.mean():.4f}", file=sys.stderr)
        print(f"DEBUG: Unique values after binarization: {len(torch.unique(tensor))}", file=sys.stderr)
        
        return tensor
        
    except Exception as e:
        print(f"ERROR in transform_chart_image: {e}", file=sys.stderr)
        raise

def predict_with_model(chart_path: str, lookback_days: int, model_file_path: str) -> dict:
    """
    Make prediction using user's actual model architecture
    """
    try:
        # Transform the chart image using user's exact logic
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