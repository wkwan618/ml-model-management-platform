"""
Real ML prediction integration using user's EXACT transformOneImage logic
"""
import numpy as np
from PIL import Image
import os
import sys
import gc

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from models import Model, Model20d


def binarize(tensor, threshold=0.05):
    # Lazy import - only load when actually needed
    return (tensor > threshold).float()


def getImageTransform(lookbackDays):
    # Lazy import torch inside function to avoid crashes in worker processes
    from torchvision import transforms
    
    if lookbackDays not in [5, 20, 60]: 
        raise Exception(f"lookbackDays must be 5, 20, or 60, but got {lookbackDays}")
    resizer = (32, 15)
    if lookbackDays == 20:
        resizer = (64, 60)
    if lookbackDays == 60:
        resizer = (96, 180)
    imageTransform = transforms.Compose([
        transforms.Grayscale(num_output_channels=1),
        transforms.Resize(resizer),
        transforms.ToTensor(),
        transforms.Lambda(lambda x: binarize(x))
    ])
    return imageTransform


def transformOneImage(lookbackDays: int, fileName: str, chartsFolderPath: str, fileExtension: str = ".png"):
    # Lazy import torch
    import torch
    import time
    
    imageTransform = getImageTransform(lookbackDays)
    fileNameWithExtension = f"{fileName}{fileExtension}"
    if fileNameWithExtension.endswith(fileExtension) == False: 
        raise Exception(f"File {fileNameWithExtension} is not a {fileExtension} file")
    
    fullPath = os.path.join(chartsFolderPath, fileNameWithExtension)
    
    # Retry logic for I/O errors under heavy parallel load
    max_retries = 5
    retry_delay = 0.2  # Start with 200ms delay
    last_error = None
    
    for attempt in range(max_retries):
        try:
            with Image.open(fullPath) as image:
                vectorImage = imageTransform(image)
                vectorImage = vectorImage * 255
                return vectorImage
        except OSError as e:
            last_error = e
            if attempt < max_retries - 1:
                print(f"Image read attempt {attempt + 1} failed for {fileName}, retrying in {retry_delay}s: {e}", file=sys.stderr)
                time.sleep(retry_delay)
                retry_delay *= 2  # Exponential backoff
            else:
                print(f"Image read failed after {max_retries} attempts for {fileName}: {e}", file=sys.stderr)
                raise
        finally:
            gc.collect()  # Force garbage collection after processing
    
    raise last_error


def transform_chart_image(image_path: str, lookback_days: int):
    """
    Transform chart image using EXACT user's torchvision transformOneImage logic
    """
    # Lazy import torch
    import torch
    
    try:
        print(f"DEBUG: Original image path: {image_path}", file=sys.stderr)
        print(f"DEBUG: Lookback days: {lookback_days}", file=sys.stderr)

        # Use user's exact transformOneImage function
        # Extract directory and filename from path
        chartsFolderPath = os.path.dirname(image_path)
        fileName = os.path.basename(image_path)

        # Remove extension to get just the filename
        if fileName.endswith('.png'):
            fileName = fileName[:-4]
            fileExtension = '.png'
        else:
            # Handle other extensions
            name_parts = fileName.rsplit('.', 1)
            if len(name_parts) == 2:
                fileName = name_parts[0]
                fileExtension = '.' + name_parts[1]
            else:
                fileName = fileName
                fileExtension = ''

        # Call user's exact transformOneImage function
        tensor = transformOneImage(lookback_days, fileName, chartsFolderPath,
                                   fileExtension)

        # Debug information
        print(f"DEBUG: Final tensor shape: {tensor.shape}", file=sys.stderr)
        print(
            f"DEBUG: Final tensor stats: min={tensor.min():.4f}, max={tensor.max():.4f}, mean={tensor.mean():.4f}",
            file=sys.stderr)
        print(
            f"DEBUG: Unique values after binarization: {len(torch.unique(tensor))}",
            file=sys.stderr)

        return tensor

    except Exception as e:
        print(f"ERROR in transform_chart_image: {e}", file=sys.stderr)
        raise


def load_model(model_file_path: str, lookback_days: int):
    """
    Load model from file and return the loaded model object
    """
    # Lazy import torch - only when actually loading a model
    import torch
    
    # Load appropriate model architecture
    if lookback_days == 5:
        model = Model()
    elif lookback_days == 20:
        model = Model20d()
    else:
        raise Exception(f"No model architecture defined for {lookback_days} days")

    # Load model weights with retry mechanism for parallel processing robustness
    if os.path.exists(model_file_path):
        import time
        max_retries = 3
        retry_delay = 0.1  # Start with 100ms delay
        
        for attempt in range(max_retries):
            try:
                checkpoint = torch.load(model_file_path,
                                        map_location=torch.device('cpu'),
                                        weights_only=False)

                # Handle different checkpoint formats
                if 'model_state_dict' in checkpoint:
                    model.load_state_dict(checkpoint['model_state_dict'])
                else:
                    model.load_state_dict(checkpoint)
                break  # Success!
                
            except Exception as e:
                if attempt < max_retries - 1:
                    # Retry with exponential backoff
                    print(f"Model load attempt {attempt + 1} failed, retrying in {retry_delay}s: {e}", file=sys.stderr)
                    time.sleep(retry_delay)
                    retry_delay *= 2  # Exponential backoff
                else:
                    # Final attempt failed
                    raise Exception(f"Failed to load model after {max_retries} attempts: {e}")
    else:
        raise Exception(f"Model file not found: {model_file_path}")

    model.eval()
    return model


def predict_with_loaded_model(chart_path: str, lookback_days: int, model) -> dict:
    """
    Make prediction using a preloaded model (avoids reload overhead)
    """
    # Lazy import torch
    import torch
    
    try:
        # Transform the chart image using user's exact logic
        input_tensor = transform_chart_image(chart_path, lookback_days)

        # Add batch dimension: (1, 1, height, width)
        input_tensor = torch.from_numpy(input_tensor.numpy()).unsqueeze(0)

        # Make prediction using preloaded model
        with torch.no_grad():
            print(
                f"DEBUG: Input tensor shape before model: {input_tensor.shape}",
                file=sys.stderr)
            print(
                f"DEBUG: Input tensor min/max before model: {input_tensor.min():.4f}/{input_tensor.max():.4f}",
                file=sys.stderr)

            outputs = model(input_tensor)
            print(f"DEBUG: Model outputs: {outputs}", file=sys.stderr)
            print(f"DEBUG: Model outputs shape: {outputs.shape}",
                  file=sys.stderr)

            # Apply softmax to get probabilities
            probabilities = torch.softmax(outputs, dim=1)
            print(f"DEBUG: Softmax probabilities: {probabilities}",
                  file=sys.stderr)

            # FIXED: Match user's exact probability ordering
            up_probability = probabilities[0][0].item()    # Index 0 = Up
            down_probability = probabilities[0][1].item()  # Index 1 = Down

            print(
                f"DEBUG: Final probabilities - Up: {up_probability:.6f}, Down: {down_probability:.6f}",
                file=sys.stderr)

            prediction = "Up" if up_probability > down_probability else "Down"
            confidence = max(up_probability, down_probability)

        return {
            "prediction": prediction,
            "up_probability": up_probability,
            "down_probability": down_probability,
            "confidence": confidence,
            "model_type": f"{lookback_days}day",
            "is_high_confidence":
            confidence >= 0.58  # User's threshold from guess_with_model
        }

    except Exception as e:
        raise Exception(f"Prediction failed: {str(e)}")


def predict_with_model(chart_path: str, lookback_days: int, model_file_path: str) -> dict:
    """
    Make prediction using user's actual model architecture (loads model fresh each time)
    """
    model = load_model(model_file_path, lookback_days)
    return predict_with_loaded_model(chart_path, lookback_days, model)


def get_main_model_path(lookback_days: int) -> str:
    """
    Get the path to the main model file for the given lookback period
    This should be updated to use the actual database lookup
    """
    # For now, return expected path - this will be integrated with database
    model_filename = f"main_model_{lookback_days}day.pth"
    return os.path.join("uploads", model_filename)
