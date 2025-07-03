#!/usr/bin/env python3
"""
Step-by-step demonstration of chart image transformation
Shows exactly what happens to your chart image before it reaches the model
"""
import sys
import torch
import numpy as np
from PIL import Image
import os
sys.path.append('./server/ml')
from predictor import transformOneImage, binarize, pil_to_tensor

def demonstrate_transformation_steps():
    """Show every single step of the chart transformation process"""
    
    # Use your exact chart file
    chart_path = "./attached_assets/U_2025-02-13_2025-03-13_2025-03-13_1751532219332.png"
    lookback_days = 20
    
    print("=" * 80)
    print("CHART IMAGE TRANSFORMATION STEP-BY-STEP BREAKDOWN")
    print("=" * 80)
    print(f"Input: {chart_path}")
    print(f"Lookback Days: {lookback_days}")
    
    # Step 1: Open original image
    print("\n" + "=" * 50)
    print("STEP 1: LOAD ORIGINAL IMAGE")
    print("=" * 50)
    
    with Image.open(chart_path) as original_image:
        print(f"Original image mode: {original_image.mode}")
        print(f"Original image size: {original_image.size} (width x height)")
        print(f"Original image format: {original_image.format}")
        
        # Step 2: Convert to grayscale
        print("\n" + "=" * 50)
        print("STEP 2: CONVERT TO GRAYSCALE")
        print("=" * 50)
        
        grayscale_image = original_image.convert('L')
        print(f"After grayscale conversion:")
        print(f"  Mode: {grayscale_image.mode}")
        print(f"  Size: {grayscale_image.size}")
        print(f"  Channels: 1 (grayscale)")
        
        # Step 3: Resize to model input dimensions
        print("\n" + "=" * 50)
        print("STEP 3: RESIZE TO MODEL INPUT DIMENSIONS")
        print("=" * 50)
        
        # Determine resize dimensions based on lookback days
        if lookback_days == 5:
            resizer = (32, 15)
        elif lookback_days == 20:
            resizer = (64, 60)
        elif lookback_days == 60:
            resizer = (96, 180)
        
        print(f"Resize dimensions for {lookback_days}-day model: {resizer}")
        print(f"  Width: {resizer[0]} pixels")
        print(f"  Height: {resizer[1]} pixels")
        
        resized_image = grayscale_image.resize(resizer, Image.Resampling.LANCZOS)
        print(f"After resize:")
        print(f"  Size: {resized_image.size}")
        print(f"  Total pixels: {resized_image.size[0] * resized_image.size[1]}")
        
        # Step 4: Convert PIL image to tensor
        print("\n" + "=" * 50)
        print("STEP 4: CONVERT PIL IMAGE TO TENSOR")
        print("=" * 50)
        
        # Show the pil_to_tensor conversion process
        print("Converting PIL image to numpy array...")
        numpy_array = np.array(resized_image).astype(np.float32)
        print(f"  Numpy array shape: {numpy_array.shape}")
        print(f"  Numpy array dtype: {numpy_array.dtype}")
        print(f"  Numpy array range: [{numpy_array.min():.1f}, {numpy_array.max():.1f}]")
        
        print("Normalizing pixel values by dividing by 255...")
        normalized_array = numpy_array / 255.0
        print(f"  Normalized range: [{normalized_array.min():.6f}, {normalized_array.max():.6f}]")
        
        print("Adding channel dimension for grayscale...")
        channel_array = normalized_array[np.newaxis, :]
        print(f"  Array shape with channel: {channel_array.shape}")
        print(f"  Format: (channels, height, width)")
        
        print("Converting to PyTorch tensor...")
        tensor_image = torch.from_numpy(channel_array)
        print(f"  Tensor shape: {tensor_image.shape}")
        print(f"  Tensor dtype: {tensor_image.dtype}")
        print(f"  Tensor range: [{tensor_image.min():.6f}, {tensor_image.max():.6f}]")
        
        # Step 5: Apply binarization
        print("\n" + "=" * 50)
        print("STEP 5: APPLY BINARIZATION (THRESHOLD = 0.05)")
        print("=" * 50)
        
        print("Before binarization:")
        print(f"  Unique values sample: {torch.unique(tensor_image)[:10]}")
        print(f"  Number of unique values: {len(torch.unique(tensor_image))}")
        
        binary_tensor = binarize(tensor_image, threshold=0.05)
        print(f"After binarization (threshold = 0.05):")
        print(f"  Values > 0.05 become: 1.0")
        print(f"  Values <= 0.05 become: 0.0")
        print(f"  Unique values: {torch.unique(binary_tensor)}")
        print(f"  Number of unique values: {len(torch.unique(binary_tensor))}")
        
        # Count pixels
        total_pixels = binary_tensor.numel()
        white_pixels = torch.sum(binary_tensor == 1.0).item()
        black_pixels = torch.sum(binary_tensor == 0.0).item()
        print(f"  Total pixels: {total_pixels}")
        print(f"  White pixels (1.0): {white_pixels} ({white_pixels/total_pixels*100:.1f}%)")
        print(f"  Black pixels (0.0): {black_pixels} ({black_pixels/total_pixels*100:.1f}%)")
        
        # Step 6: Scale by 255
        print("\n" + "=" * 50)
        print("STEP 6: SCALE BY 255")
        print("=" * 50)
        
        final_tensor = binary_tensor * 255
        print("Multiplying binarized tensor by 255...")
        print(f"  White pixels: 1.0 * 255 = 255.0")
        print(f"  Black pixels: 0.0 * 255 = 0.0")
        print(f"  Final unique values: {torch.unique(final_tensor)}")
        print(f"  Final range: [{final_tensor.min():.1f}, {final_tensor.max():.1f}]")
        print(f"  Final tensor shape: {final_tensor.shape}")
        print(f"  Final tensor dtype: {final_tensor.dtype}")
        
        # Step 7: Add batch dimension for model input
        print("\n" + "=" * 50)
        print("STEP 7: ADD BATCH DIMENSION FOR MODEL INPUT")
        print("=" * 50)
        
        model_input = torch.from_numpy(final_tensor.numpy()).unsqueeze(0)
        print("Adding batch dimension...")
        print(f"  Before: {final_tensor.shape}")
        print(f"  After: {model_input.shape}")
        print(f"  Format: (batch_size, channels, height, width)")
        print(f"  Batch size: {model_input.shape[0]}")
        print(f"  Channels: {model_input.shape[1]}")
        print(f"  Height: {model_input.shape[2]}")
        print(f"  Width: {model_input.shape[3]}")
        
        # Summary
        print("\n" + "=" * 50)
        print("FINAL SUMMARY - TENSOR FED TO MODEL")
        print("=" * 50)
        
        print(f"Final tensor shape: {model_input.shape}")
        print(f"Final tensor dtype: {model_input.dtype}")
        print(f"Final tensor range: [{model_input.min():.1f}, {model_input.max():.1f}]")
        print(f"Final unique values: {torch.unique(model_input)}")
        print(f"Memory size: {model_input.numel() * 4} bytes ({model_input.numel() * 4 / 1024:.1f} KB)")
        
        # Show sample values
        print("\nSample tensor values (first 5x5 pixels):")
        sample = model_input[0, 0, :5, :5]
        for i in range(5):
            row = [f"{sample[i, j].item():6.1f}" for j in range(5)]
            print(f"  Row {i}: [{', '.join(row)}]")
        
        print("\n" + "=" * 50)
        print("TRANSFORMATION COMPLETE")
        print("=" * 50)
        print("This tensor is now ready to be fed into the Model20d neural network.")

if __name__ == "__main__":
    demonstrate_transformation_steps()