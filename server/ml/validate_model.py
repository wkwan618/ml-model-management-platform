#!/usr/bin/env python3
"""
Script to validate uploaded PyTorch model files and extract metadata.
Called by Node.js after model upload to verify the file is valid.
"""
import sys
import json
import torch
import os
from pathlib import Path

def extract_input_size(model):
    """Try to determine the expected input size from the model architecture"""
    try:
        # Common patterns for determining input size
        if hasattr(model, 'features') and len(model.features) > 0:
            first_layer = model.features[0]
            if hasattr(first_layer, 'in_channels'):
                channels = first_layer.in_channels
                # Try to infer spatial dimensions from common patterns
                # Most financial chart models use specific sizes
                common_sizes = {
                    1: ["96x180", "64x60", "32x15"],  # Grayscale
                    3: ["96x180", "64x60", "32x15"],  # RGB
                }
                if channels in common_sizes:
                    return common_sizes[channels][0]  # Return most common
                return f"{channels}ch"
        
        if hasattr(model, 'conv1'):
            first_layer = model.conv1
            if hasattr(first_layer, 'in_channels'):
                channels = first_layer.in_channels
                return f"{channels}ch"
        
        if hasattr(model, 'fc') and hasattr(model.fc, 'in_features'):
            return f"{model.fc.in_features}f"
        
        return None
    except Exception:
        return None

def validate_model(model_path):
    """Validate a PyTorch model file and extract metadata"""
    result = {
        "success": False,
        "error": None,
        "metadata": {}
    }
    
    try:
        # Check file exists
        if not os.path.exists(model_path):
            result["error"] = "Model file does not exist"
            return result
        
        # Check file extension
        path = Path(model_path)
        if path.suffix not in ['.pth', '.pt']:
            result["error"] = f"Invalid file extension: {path.suffix}. Must be .pth or .pt"
            return result
        
        # Get file size
        file_size = os.path.getsize(model_path)
        
        # Try to load the model
        try:
            model = torch.load(model_path, map_location='cpu', weights_only=False)
        except Exception as e:
            result["error"] = f"Failed to load model: {str(e)}"
            return result
        
        # Extract metadata
        metadata = {
            "file_size": file_size,
        }
        
        # Check if it's a full model or state dict (both are valid)
        is_state_dict = False
        if isinstance(model, dict):
            # It's a state dict - this is valid for inference
            is_state_dict = True
            metadata["model_type"] = "state_dict"
        elif isinstance(model, torch.nn.Module):
            # It's a full model
            metadata["model_type"] = "full_model"
            # Set to eval mode
            model.eval()
        else:
            # Neither state dict nor PyTorch model - invalid
            result["error"] = f"File does not contain a PyTorch model or state dict (found {type(model).__name__})"
            return result
        
        # Skip detailed validation for state_dict (can't introspect without architecture)
        if is_state_dict:
            # For state dict, we can't extract much info without the model architecture
            # Just mark as valid - inference code will handle loading into the right architecture
            result["success"] = True
            result["metadata"] = metadata
            return result
        
        # For full models, extract additional metadata
        # Count parameters
        if hasattr(model, 'parameters'):
            try:
                total_params = sum(p.numel() for p in model.parameters())
                trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
                metadata["total_parameters"] = total_params
                metadata["trainable_parameters"] = trainable_params
            except Exception:
                pass
        
        # Try to extract input size
        input_size = extract_input_size(model)
        if input_size:
            metadata["input_size"] = input_size
        
        # Try a dummy forward pass to verify model works
        try:
            # Try common input sizes for financial chart models
            test_sizes = [
                (1, 1, 96, 180),  # Grayscale 96x180
                (1, 3, 96, 180),  # RGB 96x180
                (1, 1, 64, 60),   # Grayscale 64x60
                (1, 3, 64, 60),   # RGB 64x60
            ]
            
            forward_pass_worked = False
            for size in test_sizes:
                try:
                    with torch.no_grad():
                        dummy_input = torch.randn(*size)
                        output = model(dummy_input)
                        forward_pass_worked = True
                        
                        # Extract output info
                        if isinstance(output, torch.Tensor):
                            metadata["output_shape"] = list(output.shape)
                        
                        # Store the working input size
                        if not metadata.get("input_size"):
                            if size[1] == 1:
                                metadata["input_size"] = f"{size[2]}x{size[3]}"
                            else:
                                metadata["input_size"] = f"{size[2]}x{size[3]}"
                        
                        break  # Found working size
                except Exception:
                    continue
            
            if not forward_pass_worked:
                # Model loads but can't run inference with standard sizes
                # Still mark as success since file is valid
                metadata["warning"] = "Could not verify inference with standard input sizes"
        except Exception as e:
            # Forward pass failed, but model file is technically valid
            metadata["warning"] = f"Could not verify inference: {str(e)}"
        
        result["success"] = True
        result["metadata"] = metadata
        return result
        
    except Exception as e:
        result["error"] = f"Unexpected error during validation: {str(e)}"
        return result

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(json.dumps({
            "success": False,
            "error": "Usage: validate_model.py <model_file_path>"
        }))
        sys.exit(1)
    
    model_path = sys.argv[1]
    result = validate_model(model_path)
    
    # Output result as JSON
    print(json.dumps(result, indent=2))
    
    # Exit with appropriate code
    sys.exit(0 if result["success"] else 1)
